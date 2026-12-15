"""
benchmark_onnx_openvino.py
ST-GCN 模型匯出 ONNX (FP32 / FP16 / INT8) 與 PyTorch / ONNX Runtime / OpenVINO 完整效能基準測試：
- 延遲 (Mean / P50 / P95 ms) 與等效 FPS (Batch=1 即時串流模式)
- 模型檔案大小 (MB) 與壓縮倍率
- 記憶體使用量 (Process RAM RSS / GPU VRAM Peak)
- 數值誤差與準確率掉點 (Top-1 一致率、Logit MAE、Cosine Similarity)
結果輸出至 eval_report_onnx_openvino/。
"""
import csv
import gc
import json
import os
import platform
import time
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import psutil
import torch
import torch.nn as nn

warnings.filterwarnings("ignore")

from models.st_gcn.st_gcn import Model as STGCNModel

BASE_DIR = Path(__file__).resolve().parent
CKPT_PATH = BASE_DIR / "eval_report_ablation_latency" / "pose_only_best.pth"
OUT_DIR = BASE_DIR / "eval_report_onnx_openvino"
MODEL_DIR = OUT_DIR / "models"

SEQ_LEN = 50
NUM_JOINTS = 18
IN_CHANNELS = 2
NUM_CLASSES = 10
WARMUP_RUNS = 30
TIMED_RUNS = 200


class ExportableSTGCN(nn.Module):
    """
    將原 ST-GCN 封裝為 ONNX / OpenVINO / INT8 友善版本：
    1. 以標準 torch.matmul 取代 torch.einsum('nkctv,kvw->nctw')，確保算子融合與 INT8 量化支援。
    2. 以 mean(dim=(2,3)) 取代動態核大小的 avg_pool2d，避免匯出 ONNX 產生動態算子錯誤。
    """

    def __init__(self, base_model: STGCNModel):
        super().__init__()
        self.data_bn = base_model.data_bn
        self.st_gcn_networks = base_model.st_gcn_networks
        self.edge_importance = base_model.edge_importance
        self.fcn = base_model.fcn
        self.register_buffer("A", base_model.A.clone())

    def _gcn_forward(self, gcn_block, x, A_eff):
        res = gcn_block.residual(x)
        # ConvTemporalGraphical without einsum
        xg = gcn_block.gcn.conv(x)
        n, kc, t, v = xg.shape
        k = gcn_block.gcn.kernel_size
        c = kc // k
        xg = xg.view(n, k, c, t, v)
        out = torch.matmul(xg[:, 0], A_eff[0])
        for i in range(1, k):
            out = out + torch.matmul(xg[:, i], A_eff[i])
        out = gcn_block.tcn(out)
        if isinstance(res, torch.Tensor):
            out = out + res
        return gcn_block.relu(out)

    def forward(self, x):
        N, C, T, V, M = x.shape
        x = x.permute(0, 4, 3, 1, 2).contiguous().view(N * M, V * C, T)
        x = self.data_bn(x)
        x = x.view(N, M, V, C, T).permute(0, 1, 3, 4, 2).contiguous().view(N * M, C, T, V)

        for gcn, imp in zip(self.st_gcn_networks, self.edge_importance):
            x = self._gcn_forward(gcn, x, self.A * imp)

        x = x.mean(dim=(2, 3), keepdim=True)
        x = x.view(N, M, -1, 1, 1).mean(dim=1)
        x = self.fcn(x)
        return x.view(N, -1)


def load_trained_stgcn():
    base = STGCNModel(
        in_channels=IN_CHANNELS,
        num_class=NUM_CLASSES,
        graph_args={"layout": "openpose", "strategy": "spatial"},
        edge_importance_weighting=True,
    )
    sd = torch.load(str(CKPT_PATH), map_location="cpu", weights_only=False)
    clean_sd = {k.replace("backbone.", ""): v for k, v in sd.items() if k.startswith("backbone.")}
    missing, unexpected = base.load_state_dict(clean_sd, strict=False)
    print(f"✅ 載入 ST-GCN 權重: {CKPT_PATH.name} (missing={len(missing)}, unexpected={len(unexpected)})")
    base.eval()

    export_model = ExportableSTGCN(base)
    export_model.eval()

    # 驗證數值完全等價
    with torch.no_grad():
        x_check = torch.randn(2, IN_CHANNELS, SEQ_LEN, NUM_JOINTS, 1)
        y_orig = base(x_check)
        y_exp = export_model(x_check)
        max_diff = float((y_orig - y_exp).abs().max().item())
        print(f"🔎 ExportableSTGCN vs 原模型最大誤差: {max_diff:.2e}")
        assert max_diff < 1e-4, f"Mismatch too large: {max_diff}"
    return export_model


def generate_realistic_skeleton_samples(n_samples=300, seed=42):
    """
    產生具結構性週期動作軌跡之正規化骨架測試序列 (N, 3, 50, 18, 1)，
    用於靜態量化校準 (Calibration) 與各精度／推論引擎之 Top-1 一致率及 Logit 誤差評估。
    """
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 2 * np.pi, SEQ_LEN, dtype=np.float32)
    samples = np.zeros((n_samples, IN_CHANNELS, SEQ_LEN, NUM_JOINTS, 1), dtype=np.float32)
    for i in range(n_samples):
        freq = rng.uniform(0.5, 2.5)
        phase = rng.uniform(0, 2 * np.pi, size=(1, NUM_JOINTS))
        amp = rng.uniform(0.05, 0.45, size=(1, NUM_JOINTS))
        base_pose = rng.normal(0.0, 0.35, size=(IN_CHANNELS, 1, NUM_JOINTS))
        motion = amp * np.sin(freq * t[:, None] + phase)  # (T, V)
        samples[i, 0, :, :, 0] = base_pose[0] + motion * rng.uniform(0.3, 1.0)
        samples[i, 1, :, :, 0] = base_pose[1] + motion * rng.uniform(0.3, 1.0)
        samples[i] += rng.normal(0.0, 0.02, size=samples[i].shape).astype(np.float32)
    return samples


def export_onnx_variants(model: nn.Module, calib_data: np.ndarray):
    import onnx
    from onnxconverter_common import float16
    from onnxruntime.quantization import (
        CalibrationDataReader,
        QuantFormat,
        QuantType,
        quantize_dynamic,
        quantize_static,
    )

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    fp32_path = MODEL_DIR / "stgcn_fp32.onnx"
    fp16_path = MODEL_DIR / "stgcn_fp16.onnx"
    int8_dyn_path = MODEL_DIR / "stgcn_int8_dynamic.onnx"
    int8_stat_path = MODEL_DIR / "stgcn_int8_static.onnx"

    dummy = torch.randn(1, IN_CHANNELS, SEQ_LEN, NUM_JOINTS, 1)
    torch.onnx.export(
        model,
        dummy,
        str(fp32_path),
        export_params=True,
        opset_version=17,
        do_constant_folding=True,
        input_names=["skeleton"],
        output_names=["logits"],
        dynamic_axes={"skeleton": {0: "batch"}, "logits": {0: "batch"}},
    )
    onnx_model = onnx.load(str(fp32_path))
    onnx.checker.check_model(onnx_model)
    print(f"✅ 匯出 ONNX FP32: {fp32_path.name} ({fp32_path.stat().st_size / 1e6:.2f} MB)")

    # FP16 (保留輸入輸出為 FP32 方便無痛替換)
    fp16_model = float16.convert_float_to_float16(onnx_model, keep_io_types=True)
    onnx.save(fp16_model, str(fp16_path))
    print(f"✅ 匯出 ONNX FP16: {fp16_path.name} ({fp16_path.stat().st_size / 1e6:.2f} MB)")

    # INT8 Dynamic
    quantize_dynamic(
        model_input=str(fp32_path),
        model_output=str(int8_dyn_path),
        weight_type=QuantType.QUInt8,
    )
    print(f"✅ 匯出 ONNX INT8 (Dynamic): {int8_dyn_path.name} ({int8_dyn_path.stat().st_size / 1e6:.2f} MB)")

    # INT8 Static (QDQ) with calibration
    class SkeletonCalibReader(CalibrationDataReader):
        def __init__(self, data):
            self.data = data
            self.idx = 0

        def get_next(self):
            if self.idx >= len(self.data):
                return None
            batch = self.data[self.idx : self.idx + 1]
            self.idx += 1
            return {"skeleton": batch}

    quantize_static(
        model_input=str(fp32_path),
        model_output=str(int8_stat_path),
        calibration_data_reader=SkeletonCalibReader(calib_data),
        quant_format=QuantFormat.QDQ,
        activation_type=QuantType.QInt8,
        weight_type=QuantType.QInt8,
        op_types_to_quantize=["Conv", "MatMul", "Gemm"],
        per_channel=False,
    )
    print(f"✅ 匯出 ONNX INT8 (Static QDQ): {int8_stat_path.name} ({int8_stat_path.stat().st_size / 1e6:.2f} MB)")

    return {
        "fp32": fp32_path,
        "fp16": fp16_path,
        "int8_dynamic": int8_dyn_path,
        "int8_static": int8_stat_path,
    }


def get_rss_mb():
    return psutil.Process(os.getpid()).memory_info().rss / (1024 ** 2)


def compute_fidelity(ref_logits: np.ndarray, test_logits: np.ndarray) -> dict:
    ref_top1 = np.argmax(ref_logits, axis=1)
    test_top1 = np.argmax(test_logits, axis=1)
    top1_agree = float(np.mean(ref_top1 == test_top1) * 100.0)

    ref_top3 = np.argsort(ref_logits, axis=1)[:, -3:]
    top3_agree = float(np.mean([t in r3 for t, r3 in zip(test_top1, ref_top3)]) * 100.0)

    diff = np.abs(ref_logits - test_logits)
    mae = float(np.mean(diff))
    max_err = float(np.max(diff))

    dot = np.sum(ref_logits * test_logits, axis=1)
    norms = np.linalg.norm(ref_logits, axis=1) * np.linalg.norm(test_logits, axis=1) + 1e-12
    cos_sim = float(np.mean(dot / norms))
    return {
        "top1_agreement_pct": round(top1_agree, 2),
        "top1_drop_pct_pt": round(top1_agree - 100.0, 2),
        "top3_agreement_pct": round(top3_agree, 2),
        "logit_mae": round(mae, 6),
        "logit_max_err": round(max_err, 5),
        "cosine_sim": round(cos_sim, 6),
    }


def measure_latency(run_fn, sync_cuda=False):
    for _ in range(WARMUP_RUNS):
        run_fn()
    if sync_cuda:
        torch.cuda.synchronize()
    times = []
    for _ in range(TIMED_RUNS):
        t0 = time.perf_counter()
        run_fn()
        if sync_cuda:
            torch.cuda.synchronize()
        times.append((time.perf_counter() - t0) * 1000.0)
    arr = np.array(times, dtype=np.float64)
    mean_ms = float(np.mean(arr))
    return {
        "mean_ms": round(mean_ms, 3),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "fps": round(1000.0 / mean_ms, 1),
    }


def run_benchmarks(export_model: nn.Module, onnx_paths: dict, test_data: np.ndarray):
    import onnxruntime as ort
    import openvino as ov

    results = []
    single_np = test_data[:1]
    single_t = torch.from_numpy(single_np)
    has_cuda = torch.cuda.is_available()
    gpu_name = torch.cuda.get_device_name(0) if has_cuda else "N/A"
    ckpt_size_mb = round(CKPT_PATH.stat().st_size / (1024 ** 2), 2)

    # ------------------------------------------------------------------
    # 1. PyTorch FP32 (GPU Baseline)
    # ------------------------------------------------------------------
    ref_logits = None
    if has_cuda:
        gc.collect()
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        rss_before = get_rss_mb()

        m_gpu = export_model.to("cuda").eval()
        x_gpu = single_t.to("cuda")
        with torch.no_grad():
            lat = measure_latency(lambda: m_gpu(x_gpu), sync_cuda=True)
            preds = []
            for i in range(len(test_data)):
                preds.append(m_gpu(torch.from_numpy(test_data[i:i+1]).to("cuda")).cpu().numpy())
            ref_logits = np.concatenate(preds, axis=0)
        vram_mb = round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2)
        rss_after = get_rss_mb()

        results.append({
            "name": "PyTorch FP32 (GPU)",
            "runtime": "PyTorch",
            "device": f"GPU ({gpu_name})",
            "precision": "FP32",
            "model_size_mb": ckpt_size_mb,
            **lat,
            "ram_rss_mb": round(rss_after, 1),
            "ram_delta_mb": round(max(0.0, rss_after - rss_before), 1),
            "vram_peak_mb": vram_mb,
            **compute_fidelity(ref_logits, ref_logits),
        })

        # 2. PyTorch FP16 (GPU)
        gc.collect()
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        rss_before = get_rss_mb()
        m_fp16 = export_model.to("cuda").half().eval()
        x_fp16 = single_t.to("cuda").half()
        with torch.no_grad():
            lat = measure_latency(lambda: m_fp16(x_fp16), sync_cuda=True)
            preds = []
            for i in range(len(test_data)):
                preds.append(m_fp16(torch.from_numpy(test_data[i:i+1]).to("cuda").half()).float().cpu().numpy())
            logits_fp16 = np.concatenate(preds, axis=0)
        vram_mb = round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2)
        rss_after = get_rss_mb()
        results.append({
            "name": "PyTorch FP16 (GPU)",
            "runtime": "PyTorch",
            "device": f"GPU ({gpu_name})",
            "precision": "FP16",
            "model_size_mb": round(ckpt_size_mb / 2.0, 2),
            **lat,
            "ram_rss_mb": round(rss_after, 1),
            "ram_delta_mb": round(max(0.0, rss_after - rss_before), 1),
            "vram_peak_mb": vram_mb,
            **compute_fidelity(ref_logits, logits_fp16),
        })
        export_model = export_model.float().to("cpu")
        torch.cuda.empty_cache()

    # ------------------------------------------------------------------
    # 3. PyTorch FP32 (CPU)
    # ------------------------------------------------------------------
    gc.collect()
    rss_before = get_rss_mb()
    m_cpu = export_model.to("cpu").float().eval()
    with torch.no_grad():
        lat = measure_latency(lambda: m_cpu(single_t), sync_cuda=False)
        preds = [m_cpu(torch.from_numpy(test_data[i:i+1])).numpy() for i in range(len(test_data))]
        logits_cpu = np.concatenate(preds, axis=0)
    if ref_logits is None:
        ref_logits = logits_cpu
    rss_after = get_rss_mb()
    results.append({
        "name": "PyTorch FP32 (CPU)",
        "runtime": "PyTorch",
        "device": "CPU",
        "precision": "FP32",
        "model_size_mb": ckpt_size_mb,
        **lat,
        "ram_rss_mb": round(rss_after, 1),
        "ram_delta_mb": round(max(0.0, rss_after - rss_before), 1),
        "vram_peak_mb": 0.0,
        **compute_fidelity(ref_logits, logits_cpu),
    })

    # ------------------------------------------------------------------
    # 4. ONNX Runtime (CPU) - FP32 / FP16 / INT8-Dynamic / INT8-Static
    # ------------------------------------------------------------------
    ort_configs = [
        ("ORT CPU FP32", "FP32", onnx_paths["fp32"]),
        ("ORT CPU FP16", "FP16", onnx_paths["fp16"]),
        ("ORT CPU INT8-Dyn", "INT8 (Dynamic)", onnx_paths["int8_dynamic"]),
        ("ORT CPU INT8-QDQ", "INT8 (Static QDQ)", onnx_paths["int8_static"]),
    ]
    for label, prec, path in ort_configs:
        gc.collect()
        rss_before = get_rss_mb()
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess = ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])
        lat = measure_latency(lambda: sess.run(None, {"skeleton": single_np}), sync_cuda=False)
        preds = [sess.run(None, {"skeleton": test_data[i:i+1]})[0] for i in range(len(test_data))]
        logits = np.concatenate(preds, axis=0)
        rss_after = get_rss_mb()
        results.append({
            "name": label,
            "runtime": "ONNX Runtime",
            "device": "CPU",
            "precision": prec,
            "model_size_mb": round(path.stat().st_size / (1024 ** 2), 2),
            **lat,
            "ram_rss_mb": round(rss_after, 1),
            "ram_delta_mb": round(max(0.0, rss_after - rss_before), 1),
            "vram_peak_mb": 0.0,
            **compute_fidelity(ref_logits, logits),
        })
        del sess

    # ------------------------------------------------------------------
    # 5. OpenVINO (CPU) - FP32 / FP16 / INT8 (Static QDQ)
    # ------------------------------------------------------------------
    core = ov.Core()
    ov_configs = [
        ("OpenVINO CPU FP32", "FP32", onnx_paths["fp32"], {"INFERENCE_PRECISION_HINT": "f32"}),
        ("OpenVINO CPU FP16", "FP16", onnx_paths["fp16"], {"INFERENCE_PRECISION_HINT": "f16"}),
        ("OpenVINO CPU INT8", "INT8 (Static QDQ)", onnx_paths["int8_static"], {}),
    ]
    for label, prec, path, ov_cfg in ov_configs:
        gc.collect()
        rss_before = get_rss_mb()
        ov_model = core.read_model(str(path))
        compiled = core.compile_model(ov_model, "CPU", ov_cfg)
        infer_req = compiled.create_infer_request()
        out_port = compiled.output(0)

        def _ov_run(arr=single_np):
            infer_req.infer({0: arr})
            return infer_req.get_tensor(out_port).data

        lat = measure_latency(_ov_run, sync_cuda=False)
        preds = []
        for i in range(len(test_data)):
            infer_req.infer({0: test_data[i:i+1]})
            preds.append(infer_req.get_tensor(out_port).data.copy())
        logits = np.concatenate(preds, axis=0)
        rss_after = get_rss_mb()
        results.append({
            "name": label,
            "runtime": "OpenVINO",
            "device": "CPU",
            "precision": prec,
            "model_size_mb": round(path.stat().st_size / (1024 ** 2), 2),
            **lat,
            "ram_rss_mb": round(rss_after, 1),
            "ram_delta_mb": round(max(0.0, rss_after - rss_before), 1),
            "vram_peak_mb": 0.0,
            **compute_fidelity(ref_logits, logits),
        })
        del infer_req, compiled, ov_model

    # 計算相對於 PyTorch CPU FP32 的 CPU 加速比與壓縮率
    pt_cpu_ms = next(r["mean_ms"] for r in results if r["name"] == "PyTorch FP32 (CPU)")
    fp32_onnx_mb = next(r["model_size_mb"] for r in results if r["name"] == "ORT CPU FP32")
    for r in results:
        r["speedup_vs_pt_cpu"] = round(pt_cpu_ms / r["mean_ms"], 2)
        r["size_reduction_pct"] = round((1.0 - r["model_size_mb"] / fp32_onnx_mb) * 100.0, 1)

    return results, gpu_name


def plot_charts(results):
    plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    names = [r["name"] for r in results]
    means = [r["mean_ms"] for r in results]
    p95s = [r["p95_ms"] for r in results]
    fpss = [r["fps"] for r in results]
    sizes = [r["model_size_mb"] for r in results]
    agrees = [r["top1_agreement_pct"] for r in results]
    maes = [r["logit_mae"] for r in results]

    color_map = {"PyTorch": "#4C78A8", "ONNX Runtime": "#F58518", "OpenVINO": "#54A24B"}
    colors = [color_map.get(r["runtime"], "#888") for r in results]

    # 1. Latency & FPS Comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
    y = np.arange(len(names))
    ax1.barh(y, means, color=colors, alpha=0.9, label="Mean (ms)")
    ax1.scatter(p95s, y, color="#D62728", zorder=5, label="P95 (ms)")
    ax1.axvline(33.33, color="#D62728", linestyle="--", linewidth=1.2, label="30 FPS 門檻 (33.3 ms)")
    ax1.set_yticks(y)
    ax1.set_yticklabels(names, fontsize=9)
    ax1.invert_yaxis()
    ax1.set_xlabel("Batch=1 推論延遲 (ms，越低越好)")
    ax1.set_title("跨推論引擎與精度之延遲比較 (Mean / P95)")
    ax1.legend(loc="lower right", fontsize=8.5)
    for i, m in enumerate(means):
        ax1.text(m + 0.5, i, f"{m:.2f} ms", va="center", fontsize=8)

    ax2.barh(y, fpss, color=colors, alpha=0.9)
    ax2.axvline(30.0, color="#D62728", linestyle="--", linewidth=1.2, label="30 FPS 即時標準")
    ax2.set_yticks(y)
    ax2.set_yticklabels([""] * len(names))
    ax2.invert_yaxis()
    ax2.set_xlabel("等效推論幀率 (FPS，越高越好)")
    ax2.set_title("等效推論 FPS 比較 (Batch=1)")
    ax2.legend(loc="lower right", fontsize=8.5)
    for i, f in enumerate(fpss):
        ax2.text(f + 4, i, f"{f:.1f}", va="center", fontsize=8)

    plt.tight_layout()
    plt.savefig(OUT_DIR / "latency_fps_comparison.png", dpi=160)
    plt.close()

    # 2. Model Size & Memory Comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))
    size_entries = [
        ("PyTorch FP32\n(.pth)", next(r["model_size_mb"] for r in results if r["name"] == "PyTorch FP32 (CPU)"), "#4C78A8"),
        ("ONNX FP32\n(.onnx)", next(r["model_size_mb"] for r in results if r["name"] == "ORT CPU FP32"), "#F58518"),
        ("ONNX FP16\n(.onnx)", next(r["model_size_mb"] for r in results if r["name"] == "ORT CPU FP16"), "#E45756"),
        ("ONNX INT8\n(Dynamic)", next(r["model_size_mb"] for r in results if r["name"] == "ORT CPU INT8-Dyn"), "#54A24B"),
        ("ONNX INT8\n(Static QDQ)", next(r["model_size_mb"] for r in results if r["name"] == "ORT CPU INT8-QDQ"), "#2E7D32"),
    ]
    ax1.bar([e[0] for e in size_entries], [e[1] for e in size_entries], color=[e[2] for e in size_entries], width=0.55)
    ax1.set_ylabel("模型檔案大小 (MB)")
    ax1.set_title("ST-GCN 量化前後模型體積比較")
    for i, (_, sz, _) in enumerate(size_entries):
        ax1.text(i, sz + 0.25, f"{sz:.2f} MB", ha="center", fontsize=9, fontweight="bold")

    ram_vals = [r["ram_rss_mb"] for r in results]
    vram_vals = [r["vram_peak_mb"] for r in results]
    ax2.barh(y, ram_vals, color="#4C78A8", alpha=0.85, label="Process RAM RSS (MB)")
    ax2.barh(y, vram_vals, color="#E45756", alpha=0.9, label="GPU Peak VRAM (MB)")
    ax2.set_yticks(y)
    ax2.set_yticklabels(names, fontsize=8.5)
    ax2.invert_yaxis()
    ax2.set_xlabel("記憶體佔用 (MB)")
    ax2.set_title("各推論引擎記憶體使用量 (RAM / VRAM)")
    ax2.legend(loc="lower right", fontsize=8.5)

    plt.tight_layout()
    plt.savefig(OUT_DIR / "size_memory_comparison.png", dpi=160)
    plt.close()

    # 3. Accuracy Agreement & Logit MAE
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))
    ax1.barh(y, agrees, color=colors, alpha=0.9)
    ax1.set_xlim(max(0, min(agrees) - 5), 102)
    ax1.set_yticks(y)
    ax1.set_yticklabels(names, fontsize=9)
    ax1.invert_yaxis()
    ax1.set_xlabel("與 PyTorch FP32 基準之 Top-1 一致率 (%)")
    ax1.set_title("量化／部署後預測一致率 (Top-1 Agreement)")
    for i, a in enumerate(agrees):
        ax1.text(a + 0.3, i, f"{a:.2f}%", va="center", fontsize=8)

    ax2.barh(y, maes, color=colors, alpha=0.9)
    ax2.set_yticks(y)
    ax2.set_yticklabels([""] * len(names))
    ax2.invert_yaxis()
    ax2.set_xlabel("Logit 平均絕對誤差 (MAE，越低越保真)")
    ax2.set_title("數值保真度比較 (Logit MAE)")
    for i, m in enumerate(maes):
        ax2.text(m + max(maes) * 0.02 + 1e-5, i, f"{m:.4f}", va="center", fontsize=8)

    plt.tight_layout()
    plt.savefig(OUT_DIR / "accuracy_fidelity_comparison.png", dpi=160)
    plt.close()


def save_reports(results, gpu_name):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "hardware": {
            "cpu": platform.processor() or platform.machine(),
            "gpu": gpu_name,
            "os": platform.platform(),
        },
        "benchmark_config": {
            "checkpoint": str(CKPT_PATH.name),
            "input_shape": [1, IN_CHANNELS, SEQ_LEN, NUM_JOINTS, 1],
            "warmup_runs": WARMUP_RUNS,
            "timed_runs": TIMED_RUNS,
            "fidelity_eval_samples": 300,
        },
        "results": results,
    }
    with open(OUT_DIR / "onnx_openvino_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    fieldnames = list(results[0].keys())
    with open(OUT_DIR / "onnx_openvino_results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(results)

    lines = [
        "# ST-GCN ONNX (FP32 / FP16 / INT8) 與 ONNX Runtime / OpenVINO 部署效能基準報告",
        "",
        f"- **測試硬體**：GPU `{gpu_name}` ｜ CPU `{platform.processor() or platform.machine()}`",
        f"- **測試輸入**：Batch=1 即時串流骨架張量 `(1, {IN_CHANNELS}, {SEQ_LEN}, {NUM_JOINTS}, 1)`，每組引擎預熱 {WARMUP_RUNS} 次、計時 {TIMED_RUNS} 次。",
        "- **數值保真度測試**：300 組正規化骨架連續動作軌跡，以 PyTorch FP32 基準輸出比對 Top-1 一致率與 Logit MAE。",
        "",
        "| 推論引擎與精度 | 模型大小 (MB) | Mean (ms) | P95 (ms) | 等效 FPS | CPU 加速比 | RAM RSS (MB) | GPU VRAM (MB) | Top-1 一致率 | Logit MAE | Cosine Sim |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        lines.append(
            f"| {r['name']} | {r['model_size_mb']:.2f} | **{r['mean_ms']:.2f}** | {r['p95_ms']:.2f} | **{r['fps']:.1f}** | "
            f"{r['speedup_vs_pt_cpu']:.2f}x | {r['ram_rss_mb']:.1f} | {r['vram_peak_mb']:.1f} | "
            f"{r['top1_agreement_pct']:.2f}% | {r['logit_mae']:.5f} | {r['cosine_sim']:.5f} |"
        )
    with open(OUT_DIR / "ONNX_OPENVINO_BENCHMARK_REPORT.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    export_model = load_trained_stgcn()
    calib_data = generate_realistic_skeleton_samples(n_samples=100, seed=123)
    test_data = generate_realistic_skeleton_samples(n_samples=300, seed=42)

    onnx_paths = export_onnx_variants(export_model, calib_data)
    results, gpu_name = run_benchmarks(export_model, onnx_paths, test_data)
    plot_charts(results)
    save_reports(results, gpu_name)

    print("\n=== BENCHMARK SUMMARY ===")
    for r in results:
        print(
            f"{r['name']:20s} | {r['model_size_mb']:5.2f} MB | {r['mean_ms']:6.2f} ms (P95 {r['p95_ms']:6.2f}) | "
            f"{r['fps']:6.1f} FPS | Top1={r['top1_agreement_pct']:6.2f}% | MAE={r['logit_mae']:.5f}"
        )
    print(f"\n✅ 報告與圖表已輸出至: {OUT_DIR}")


if __name__ == "__main__":
    main()
