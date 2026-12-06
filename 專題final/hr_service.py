import asyncio
import threading
import time
from bleak import BleakClient, BleakScanner

HR_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"
HR_UUID = "00002a37-0000-1000-8000-00805f9b34fb"
BLE_NAME_KEYWORDS = ("heartcast", "heart", "hr", "echo", "polar", "garmin", "coospo", "wahoo", "magene")


class HeartRateService:
    def __init__(self, address=None):
        self.target_addr = address
        self.data = {"hr": 0, "hrv": 0, "rr_intervals": []}
        self.connected = False
        self.device_name = ""
        self._stop_event = threading.Event()
        
        # 啟動背景執行緒 (Background Worker)
        threading.Thread(target=self._run_loop, daemon=True).start()

    def get_data(self):
        return self.data

    def _parse_data(self, sender, data):
        """解析 BLE 標準心率封包 (含 HRV)"""
        flag = data[0]
        offset = 1
        
        # 1. 解析 BPM (8-bit or 16-bit)
        if flag & 0x01:
            hr = int.from_bytes(data[offset:offset+2], "little")
            offset += 2
        else:
            hr = data[offset]
            offset += 1
            
        # 2. 解析 RR-Interval (HRV) - 期刊關鍵數據
        rr_ms = 0
        if (flag >> 4) & 0x01: # 檢查 RR-Interval Bit
            # 可能有多個 RR 值，取最後一個
            while offset + 2 <= len(data):
                val = int.from_bytes(data[offset:offset+2], "little")
                rr_ms = int(val / 1024.0 * 1000) # 轉換單位為 ms
                offset += 2
        
        self.data["hr"] = hr
        if rr_ms > 0:
            self.data["hrv"] = rr_ms # 這裡簡單用 RR 代表 HRV，進階可算 SDNN
            self.data["rr_intervals"].append(rr_ms)
            if len(self.data["rr_intervals"]) > 50: self.data["rr_intervals"].pop(0)
            
        # print(f"❤️ HR: {hr} | RR: {rr_ms}ms")

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        async def discover_hr_device():
            """優先依標準心率服務 UUID (0x180D) 掃描（支援 HeartCast / Echo / 各廠心率帶），再比對裝置名稱"""
            print("[HR] 正在掃描 BLE 心率裝置（支援 HeartCast / 0x180D 心率廣播）...")
            found = await BleakScanner.discover(timeout=3.0, return_adv=True)
            name_fallback = None
            for _, (dev, adv) in found.items():
                uuids = [u.lower() for u in (getattr(adv, "service_uuids", None) or [])]
                name = (dev.name or getattr(adv, "local_name", None) or "").strip()
                name_l = name.lower()

                # 1. 最高優先：明確廣播標準 Heart Rate Service (0x180D) — HeartCast 在 iPhone 上必帶此 UUID
                if any(HR_SERVICE_UUID in u or u == "180d" for u in uuids):
                    print(f"[HR] 找到標準心率服務 (0x180D)：{name or 'Unnamed'} ({dev.address})")
                    return dev.address, (name or "HeartCast/BLE")

                # 2. 次優先：名稱符合常見心率裝置／轉發 App 關鍵字
                if name_fallback is None and any(k in name_l for k in BLE_NAME_KEYWORDS):
                    name_fallback = (dev.address, name)

            if name_fallback:
                print(f"[HR] 找到心率裝置（名稱比對）：{name_fallback[1]} ({name_fallback[0]})")
                return name_fallback
            return None, ""

        async def main():
            tried_fixed_addr = False
            while not self._stop_event.is_set():
                addr = self.target_addr if (self.target_addr and not tried_fixed_addr) else None
                dev_name = "BLE"

                if not addr:
                    addr, dev_name = await discover_hr_device()
                
                if not addr:
                    tried_fixed_addr = False
                    await asyncio.sleep(3)
                    continue

                # 自動重連邏輯 (Auto-Reconnect)
                try:
                    print(f"[HR] 正在連線至 {dev_name} ({addr})...")
                    async with BleakClient(addr, timeout=10.0) as client:
                        self.connected = True
                        self.device_name = dev_name
                        print(f"[HR] ✅ 已連線至 {dev_name} ({addr})！")
                        await client.start_notify(HR_UUID, self._parse_data)
                        
                        while client.is_connected and not self._stop_event.is_set():
                            await asyncio.sleep(1)
                            
                except Exception as e:
                    print(f"[HR] 連線中斷或失敗 ({addr}): {e}")
                    self.connected = False
                    # 若原本指定固定胸帶 MAC 連不到，下輪自動改為掃描 HeartCast / 0x180D 裝置
                    if self.target_addr and addr == self.target_addr:
                        tried_fixed_addr = True
                        print("[HR] 固定位址未回應，改為自動掃描附近 HeartCast / BLE 心率裝置...")
                    await asyncio.sleep(2)
                    
        loop.run_until_complete(main())


class ExternalHRStore:
    """
    接收外部 HTTP / Webhook 推播的即時心率（例如 Apple Watch watchOS App、iOS 捷徑或第三方心率轉發 App）。
    超過 max_age_sec 秒未收到新數值時自動視為逾時，讓系統無縫降級回 BLE 或 rPPG。
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._hr = 0
        self._hrv = 0
        self._source = "AppleWatch"
        self._updated_at = 0.0

    def update(self, hr: int, source: str = "AppleWatch", hrv: int = 0):
        with self._lock:
            self._hr = int(hr)
            self._hrv = int(hrv or 0)
            self._source = str(source or "AppleWatch")
            self._updated_at = time.time()

    def get_fresh(self, max_age_sec: float = 10.0):
        with self._lock:
            if self._hr > 0 and (time.time() - self._updated_at) <= max_age_sec:
                return self._hr, self._source
            return 0, None

    def status(self, max_age_sec: float = 10.0) -> dict:
        with self._lock:
            age = round(time.time() - self._updated_at, 2) if self._updated_at > 0 else None
            active = bool(self._hr > 0 and age is not None and age <= max_age_sec)
            return {
                "active": active,
                "hr": self._hr if active else 0,
                "hrv": self._hrv if active else 0,
                "source": self._source,
                "age_sec": age,
            }


# 全域單例，供 FastAPI (/api/hr) 與各 AI 代理共享
external_hr_store = ExternalHRStore()