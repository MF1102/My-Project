import json
import os
import sqlite3
import time
from collections import deque
from contextlib import closing
from datetime import datetime
import numpy as np

try:
    from google import genai
except ImportError:
    genai = None


class LatencyMonitor:
    """追蹤網頁端到端串流處理各階段耗時 (Decode / AI / Encode / Total) 與即時 FPS"""

    def __init__(self, max_samples=200):
        self.decode_ms = deque(maxlen=max_samples)
        self.ai_ms = deque(maxlen=max_samples)
        self.encode_ms = deque(maxlen=max_samples)
        self.total_ms = deque(maxlen=max_samples)
        self.frame_timestamps = deque(maxlen=60)

    def record(self, decode_ms: float, ai_ms: float, encode_ms: float, total_ms: float):
        self.decode_ms.append(float(decode_ms))
        self.ai_ms.append(float(ai_ms))
        self.encode_ms.append(float(encode_ms))
        self.total_ms.append(float(total_ms))
        self.frame_timestamps.append(time.time())

    def current_fps(self) -> float:
        if len(self.frame_timestamps) < 2:
            return 0.0
        dt = self.frame_timestamps[-1] - self.frame_timestamps[0]
        if dt <= 1e-6:
            return 0.0
        return round((len(self.frame_timestamps) - 1) / dt, 1)

    def snapshot(self) -> dict:
        if not self.total_ms:
            return {
                "fps": 0.0,
                "decode_ms": 0.0,
                "ai_ms": 0.0,
                "encode_ms": 0.0,
                "total_ms": 0.0,
                "p50_ms": 0.0,
                "p95_ms": 0.0,
                "samples": 0,
            }
        tot = np.array(self.total_ms, dtype=np.float64)
        return {
            "fps": self.current_fps(),
            "decode_ms": round(float(self.decode_ms[-1]), 2),
            "ai_ms": round(float(self.ai_ms[-1]), 2),
            "encode_ms": round(float(self.encode_ms[-1]), 2),
            "total_ms": round(float(self.total_ms[-1]), 2),
            "mean_ms": round(float(np.mean(tot)), 2),
            "p50_ms": round(float(np.percentile(tot, 50)), 2),
            "p95_ms": round(float(np.percentile(tot, 95)), 2),
            "samples": len(self.total_ms),
        }


class WorkoutSessionTracker:
    """
    單次訓練歷程追蹤與 SQLite 歷史紀錄管理：
    - 統計心率四區間分布、最高／平均心率、疲勞過載警示 (≥150 BPM 或急升 ≥1.5 BPM/s)
    - 統計動作次數、平均分數、左右代償不對稱次數
    - 結束訓練時生成 AI 教練總評並持久化至 workout_history.db
    """

    def __init__(self, db_path="workout_history.db"):
        self.db_path = db_path
        self._init_db()
        self.reset()

    def _init_db(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workout_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL,
                    total_reps INTEGER NOT NULL,
                    avg_score REAL NOT NULL,
                    calories REAL NOT NULL,
                    peak_hr INTEGER NOT NULL,
                    avg_hr REAL NOT NULL,
                    fatigue_alerts INTEGER NOT NULL,
                    asymmetry_alerts INTEGER NOT NULL,
                    summary_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def reset(self, mode="unknown"):
        self.active = False
        self.mode = mode
        self.started_at = None
        self.start_ts = None
        self.hr_samples = []          # [(ts, bpm), ...]
        self.hr_zones = {
            "warmup_lt_110": 0,
            "fatburn_110_130": 0,
            "aerobic_130_150": 0,
            "high_intensity_ge_150": 0,
        }
        self.fatigue_alerts = 0
        self.last_fatigue_ts = 0.0
        self.scores = []
        self.last_seen_reps = 0
        self.asymmetry_alerts = 0
        self.last_asymmetry_ts = 0.0
        self.latency = LatencyMonitor()

    def start(self, mode: str):
        self.reset(mode=mode)
        self.active = True
        self.start_ts = time.time()
        self.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def update_from_agent(self, agent, mode_label: str = None) -> dict:
        """每幀更新一次生理、疲勞狀態與分數統計，回傳即時 telemetry dict"""
        if not self.active:
            self.start(mode_label or "unknown")
        if mode_label:
            self.mode = mode_label

        now = time.time()
        hr = int(getattr(agent, "real_heart_rate", 0) or 0)
        hr_source = getattr(agent, "current_hr_source", None)
        if not hr_source:
            ble_ok = bool(getattr(agent, "ble_connected", False))
            hr_source = "BLE" if ble_ok else ("rPPG" if hr > 0 else "None")

        fatigue_flag = False
        hr_slope = 0.0
        if hr > 0:
            if self.hr_samples:
                prev_ts, prev_hr = self.hr_samples[-1]
                dt = now - prev_ts
                if dt >= 0.5:
                    hr_slope = (hr - prev_hr) / dt
            self.hr_samples.append((now, hr))

            if hr < 110:
                self.hr_zones["warmup_lt_110"] += 1
            elif hr < 130:
                self.hr_zones["fatburn_110_130"] += 1
            elif hr < 150:
                self.hr_zones["aerobic_130_150"] += 1
            else:
                self.hr_zones["high_intensity_ge_150"] += 1

            # 疲勞過載或心率急升偵測 (與消融報告標準一致: ≥150 BPM 或 ≥1.5 BPM/s)
            if hr >= 150 or hr_slope >= 1.5:
                fatigue_flag = True
                if now - self.last_fatigue_ts > 5.0:
                    self.fatigue_alerts += 1
                    self.last_fatigue_ts = now

        # 擷取分數與動作次數
        if hasattr(agent, "rep_counts") and isinstance(agent.rep_counts, dict) and agent.rep_counts:
            total_reps = int(sum(agent.rep_counts.values()))
        else:
            total_reps = int(getattr(agent, "total_reps", 0) or 0)

        score = getattr(agent, "last_score", None)
        if score is None:
            score = getattr(agent, "score", 0)
        score = int(score or 0)
        if total_reps > self.last_seen_reps and score > 0:
            self.scores.append(score)
            self.last_seen_reps = total_reps

        # 左右不對稱代償計數
        asymmetry_deg = float(getattr(agent, "last_asymmetry_deg", 0.0) or 0.0)
        if asymmetry_deg > 15.0 and (now - self.last_asymmetry_ts > 3.0):
            self.asymmetry_alerts += 1
            self.last_asymmetry_ts = now

        return {
            "mode": self.mode,
            "hr": hr,
            "hr_source": hr_source,
            "hr_slope": round(hr_slope, 2),
            "fatigue_alert": fatigue_flag,
            "total_reps": total_reps,
            "asymmetry_deg": round(asymmetry_deg, 1),
            "latency": self.latency.snapshot(),
        }

    def _generate_coach_summary(self, summary: dict) -> str:
        api_key = os.getenv("GEMINI_API_KEY")
        if genai and api_key:
            try:
                client = genai.Client(api_key=api_key)
                prompt = (
                    f"你是一位專業且溫暖的 AI 健身教練。使用者剛完成一段 {summary['duration_sec']} 秒的"
                    f"「{summary['mode']}」訓練：總次數 {summary['total_reps']} 次、平均動作分數 {summary['avg_score']} 分、"
                    f"平均心率 {summary['avg_hr']} BPM、最高心率 {summary['peak_hr']} BPM、"
                    f"高強度疲勞警示 {summary['fatigue_alerts']} 次、左右不對稱代償 {summary['asymmetry_alerts']} 次。"
                    "請用繁體中文在 60 字內給予具體肯定與下次訓練建議。"
                )
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                if resp and getattr(resp, "text", None):
                    return resp.text.strip()
            except Exception as e:
                print(f"⚠️ Gemini 總結生成失敗，改用規則式總評: {e}")

        # 規則式備援總評
        parts = [f"本次完成 {summary['total_reps']} 次訓練（平均 {summary['avg_score']} 分）。"]
        if summary["fatigue_alerts"] > 0:
            parts.append(f"期間觸發 {summary['fatigue_alerts']} 次高心率疲勞預警，建議拉長組間休息與補水。")
        elif summary["peak_hr"] > 0:
            parts.append(f"心率維持在安全區間（最高 {summary['peak_hr']} BPM），節奏控制良好！")
        if summary["asymmetry_alerts"] > 0:
            parts.append(f"偵測到 {summary['asymmetry_alerts']} 次左右受力不均，下次可減輕重量專注雙側對稱。")
        return "".join(parts)

    def finalize_and_save(self, agent=None) -> dict:
        """結束本次訓練、產出完整摘要並寫入 SQLite"""
        if not self.active:
            return None

        ended_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        duration_sec = max(1, int(time.time() - (self.start_ts or time.time())))

        per_exercise = {}
        total_reps = self.last_seen_reps
        calories = 0.0
        if agent is not None:
            if hasattr(agent, "rep_counts") and isinstance(agent.rep_counts, dict) and agent.rep_counts:
                per_exercise = {k: int(v) for k, v in agent.rep_counts.items() if v > 0}
                total_reps = int(sum(agent.rep_counts.values()))
            else:
                total_reps = int(getattr(agent, "total_reps", total_reps) or 0)
            calories = round(float(getattr(agent, "total_cal", 0.0) or 0.0), 1)

        hrs = [bpm for _, bpm in self.hr_samples if bpm > 0]
        peak_hr = int(max(hrs)) if hrs else 0
        avg_hr = round(float(np.mean(hrs)), 1) if hrs else 0.0
        avg_score = round(float(np.mean(self.scores)), 1) if self.scores else (
            int(getattr(agent, "last_score", getattr(agent, "score", 0)) or 0) if agent else 0
        )

        total_zone_frames = sum(self.hr_zones.values())
        hr_zone_pct = {
            k: round((v / total_zone_frames) * 100.0, 1) if total_zone_frames > 0 else 0.0
            for k, v in self.hr_zones.items()
        }

        summary = {
            "started_at": self.started_at,
            "ended_at": ended_at,
            "mode": self.mode,
            "duration_sec": duration_sec,
            "total_reps": total_reps,
            "per_exercise": per_exercise,
            "avg_score": avg_score,
            "calories": calories,
            "peak_hr": peak_hr,
            "avg_hr": avg_hr,
            "hr_zone_pct": hr_zone_pct,
            "fatigue_alerts": self.fatigue_alerts,
            "asymmetry_alerts": self.asymmetry_alerts,
            "latency": self.latency.snapshot(),
        }
        summary["coach_summary"] = self._generate_coach_summary(summary)

        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                conn.execute(
                    """
                    INSERT INTO workout_sessions (
                        started_at, ended_at, mode, duration_sec, total_reps,
                        avg_score, calories, peak_hr, avg_hr,
                        fatigue_alerts, asymmetry_alerts, summary_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        summary["started_at"],
                        summary["ended_at"],
                        summary["mode"],
                        summary["duration_sec"],
                        summary["total_reps"],
                        summary["avg_score"],
                        summary["calories"],
                        summary["peak_hr"],
                        summary["avg_hr"],
                        summary["fatigue_alerts"],
                        summary["asymmetry_alerts"],
                        json.dumps(summary, ensure_ascii=False),
                    ),
                )
                conn.commit()
        except Exception as e:
            print(f"⚠️ 寫入 SQLite 訓練紀錄失敗: {e}")

        self.active = False
        return summary

    def get_history(self, limit=10) -> list:
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                rows = conn.execute(
                    """
                    SELECT id, started_at, mode, duration_sec, total_reps,
                           avg_score, calories, peak_hr, avg_hr,
                           fatigue_alerts, asymmetry_alerts
                    FROM workout_sessions
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [
                {
                    "id": r[0],
                    "started_at": r[1],
                    "mode": r[2],
                    "duration_sec": r[3],
                    "total_reps": r[4],
                    "avg_score": r[5],
                    "calories": r[6],
                    "peak_hr": r[7],
                    "avg_hr": r[8],
                    "fatigue_alerts": r[9],
                    "asymmetry_alerts": r[10],
                }
                for r in rows
            ]
        except Exception:
            return []
