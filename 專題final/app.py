# http://localhost:8000
# uvicorn app:app --host 0.0.0.0 --port 8000
# .\ngrok http 8000
import base64
import time
import cv2
import numpy as np
from fastapi import FastAPI, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from Mode_Selector import WebModeSelector
from AI_Agent_Strength_Training import StrengthTrainingAgent
from AI_Agent_crossatt_multimodal_merged import FitnessAIAgent
from hr_service import external_hr_store
from session_tracker import WorkoutSessionTracker

app = FastAPI(title="疲勞感知多模態 AI 健身教練 API")
app.add_middleware(CORSMiddleware, allow_origins=["*"])

# 全域訓練歷程與延遲追蹤器（支援 SQLite 歷史查詢）
global_tracker = WorkoutSessionTracker(db_path="workout_history.db")


def _cleanup_agent(agent):
    """安全釋放代理及其 BLE 背景執行緒"""
    if agent is None:
        return
    for attr in ("hr_sensor_ble", "ble_sensor", "hr_sensor"):
        sensor = getattr(agent, attr, None)
        if sensor is not None and hasattr(sensor, "_stop_event"):
            sensor._stop_event.set()


@app.get("/")
async def get_webpage():
    with open("index.html", "r", encoding="utf-8") as f:
        html_content = f.read()
    return HTMLResponse(content=html_content)


@app.get("/api/history")
async def get_workout_history(limit: int = 10):
    return JSONResponse(content={"history": global_tracker.get_history(limit=limit)})


@app.get("/api/telemetry")
async def get_latest_telemetry():
    return JSONResponse(content={"latency": global_tracker.latency.snapshot()})


@app.post("/api/hr")
async def push_external_hr(request: Request, hr: int = None, source: str = "AppleWatch", hrv: int = 0):
    """
    接收 Apple Watch / iOS 捷徑 / 第三方 Webhook 推播的即時心率。
    支援 JSON Body ({"hr": 128, "source": "AppleWatch"} 或 {"bpm": 128} / {"heart_rate": 128})
    或 Query Parameter (/api/hr?hr=128&source=AppleWatch)。
    """
    payload = {}
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}

    raw_hr = hr
    if raw_hr is None:
        for key in ("hr", "bpm", "heart_rate", "heartRate", "value"):
            if key in payload and payload[key] is not None:
                raw_hr = payload[key]
                break

    try:
        hr_val = int(round(float(raw_hr)))
    except (TypeError, ValueError):
        return JSONResponse(status_code=400, content={"ok": False, "error": "缺少有效心率欄位 (hr / bpm / heart_rate)"})

    if not (30 <= hr_val <= 240):
        return JSONResponse(status_code=400, content={"ok": False, "error": f"心率數值超出合理範圍 (30~240): {hr_val}"})

    src_val = str(payload.get("source") or source or "AppleWatch")
    hrv_val = int(round(float(payload.get("hrv") or hrv or 0)))
    external_hr_store.update(hr=hr_val, source=src_val, hrv=hrv_val)
    return JSONResponse(content={"ok": True, **external_hr_store.status()})


@app.get("/api/hr")
async def get_external_hr():
    return JSONResponse(content=external_hr_store.status())


def decode_image(b64_str):
    if ',' in b64_str:
        b64_str = b64_str.split(',')[1]
    img_data = base64.b64decode(b64_str)
    np_arr = np.frombuffer(img_data, np.uint8)
    return cv2.imdecode(np_arr, cv2.IMREAD_COLOR)


def encode_image(frame):
    _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    b64_str = base64.b64encode(buffer).decode('utf-8')
    return f"data:image/jpeg;base64,{b64_str}"


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("🟢 網頁端已連線！")

    agent = None
    current_mode_label = "未啟動"
    demo_state = {"sim_hr": None, "force_ble_drop": False}

    try:
        while True:
            data = await websocket.receive_json()

            # ==========================================
            # 1. 處理網頁指令 (switch_mode / stop / chat / demo_override)
            # ==========================================
            if "action" in data:
                action = data["action"]

                if action == "switch_mode":
                    _cleanup_agent(agent)
                    mode = data["mode"]
                    if mode == "auto":
                        print("🚀 啟動【智能決策引擎】...")
                        agent = WebModeSelector()
                        current_mode_label = "智能分流模式"
                    elif mode == "1":
                        print("🚀 啟動【手動重訓模式】...")
                        agent = StrengthTrainingAgent(cam_id=0)
                        current_mode_label = "重訓模式"
                    elif mode == "2":
                        print("🚀 啟動【手動居家模式】...")
                        agent = FitnessAIAgent(
                            weight_path="best_model 1.pth",
                            stgcn_path="models/gcn_weight.pth",
                            exemplar_path="exemplar_bank.pt",
                        )
                        current_mode_label = "居家模式"

                    if agent is not None and hasattr(agent, "set_demo_override"):
                        agent.set_demo_override(demo_state["sim_hr"], demo_state["force_ble_drop"])

                    global_tracker.start(mode=current_mode_label)
                    await websocket.send_json({"status": "ready", "mode": current_mode_label})

                elif action == "stop":
                    print("🛑 收到停止指令，正在結算訓練並釋放資源...")
                    summary = global_tracker.finalize_and_save(agent=agent)
                    _cleanup_agent(agent)
                    agent = None
                    demo_state = {"sim_hr": None, "force_ble_drop": False}
                    await websocket.send_json({
                        "status": "stopped",
                        "summary": summary,
                        "history": global_tracker.get_history(limit=8),
                    })

                elif action == "chat" and agent is not None:
                    user_msg = data.get("message", "")
                    print(f"👤 玩家語音說: {user_msg}")
                    if hasattr(agent, "chat_with_coach"):
                        reply = agent.chat_with_coach(user_msg)
                        await websocket.send_json({"advice": reply})

                elif action == "demo_override":
                    demo_state["sim_hr"] = data.get("sim_hr", None)
                    demo_state["force_ble_drop"] = bool(data.get("force_ble_drop", False))
                    if agent is not None and hasattr(agent, "set_demo_override"):
                        agent.set_demo_override(demo_state["sim_hr"], demo_state["force_ble_drop"])
                    await websocket.send_json({
                        "status": "demo_updated",
                        "demo": demo_state,
                    })

            # ==========================================
            # 2. 處理網頁影像串流 + 端到端延遲量測
            # ==========================================
            elif "image" in data and agent is not None:
                t0 = time.perf_counter()
                frame = decode_image(data["image"])
                t_decode = (time.perf_counter() - t0) * 1000.0

                t1 = time.perf_counter()
                if isinstance(agent, WebModeSelector):
                    # 傳入 None 讓 WebModeSelector 使用真實 BLE / rPPG（或 Demo 模擬心率）
                    processed_frame, decision = agent.process_frame(frame, current_hr=None)

                    if decision is not None:
                        print(f"🔄 偵測完畢！正在自動無縫切換至模式：{decision}...")
                        _cleanup_agent(agent)
                        if decision == "1":
                            agent = StrengthTrainingAgent(cam_id=0)
                            current_mode_label = "重訓模式 (智能分流)"
                        elif decision == "2":
                            agent = FitnessAIAgent(
                                weight_path="best_model 1.pth",
                                stgcn_path="models/gcn_weight.pth",
                                exemplar_path="exemplar_bank.pt",
                            )
                            current_mode_label = "居家模式 (智能分流)"
                        if hasattr(agent, "set_demo_override"):
                            agent.set_demo_override(demo_state["sim_hr"], demo_state["force_ble_drop"])

                    current_advice = "AI 正在掃描您的姿態與生理狀態..."
                else:
                    processed_frame = agent.process_frame(frame)
                    current_advice = getattr(agent, "gemini_advice", "")
                t_ai = (time.perf_counter() - t1) * 1000.0

                t2 = time.perf_counter()
                out_b64 = encode_image(processed_frame)
                t_encode = (time.perf_counter() - t2) * 1000.0
                t_total = (time.perf_counter() - t0) * 1000.0

                global_tracker.latency.record(t_decode, t_ai, t_encode, t_total)
                telemetry = global_tracker.update_from_agent(agent, mode_label=current_mode_label)

                await websocket.send_json({
                    "image": out_b64,
                    "advice": current_advice,
                    "telemetry": telemetry,
                })

    except Exception as e:
        print(f"🔴 連線中斷或發生異常: {e}")
        _cleanup_agent(agent)
