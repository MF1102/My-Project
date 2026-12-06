// WatchHRSender.swift
// 極簡 watchOS SwiftUI 心率推播範例：
// 透過 HKWorkoutSession 讀取 Apple Watch 即時心率，每秒 POST 至 FastAPI 的 /api/hr 端點。
// 使用方式：在 Xcode 建立 watchOS App，開啟 HealthKit 權限，將 serverURL 改為你的 ngrok 或區網網址即可。

import SwiftUI
import HealthKit

final class WatchHeartRateManager: NSObject, ObservableObject, HKLiveWorkoutBuilderDelegate {
    @Published var currentBPM: Int = 0
    @Published var isRunning: Bool = false
    @Published var statusText: String = "待命中"

    // ⚠️ 替換成你的 ngrok 網址或同區網電腦 IP，例如 "https://xxxx.ngrok-free.app/api/hr"
    var serverURL = URL(string: "https://your-ngrok-domain.ngrok-free.app/api/hr")!

    private let healthStore = HKHealthStore()
    private var session: HKWorkoutSession?
    private var builder: HKLiveWorkoutBuilder?

    func requestPermissionAndStart() {
        let hrType = HKQuantityType.quantityType(forIdentifier: .heartRate)!
        let workoutType = HKObjectType.workoutType()
        healthStore.requestAuthorization(toShare: [workoutType], read: [hrType]) { success, error in
            DispatchQueue.main.async {
                if success {
                    self.startWorkout()
                } else {
                    self.statusText = "未授權 HealthKit"
                }
            }
        }
    }

    private func startWorkout() {
        let config = HKWorkoutConfiguration()
        config.activityType = .traditionalStrengthTraining
        config.locationType = .indoor

        do {
            session = try HKWorkoutSession(healthStore: healthStore, configuration: config)
            builder = session?.associatedWorkoutBuilder()
            builder?.dataSource = HKLiveWorkoutDataSource(healthStore: healthStore, workoutConfiguration: config)
            builder?.delegate = self

            session?.startActivity(with: Date())
            builder?.beginCollection(withStart: Date()) { _, _ in }
            isRunning = true
            statusText = "同步中"
        } catch {
            statusText = "啟動失敗: \(error.localizedDescription)"
        }
    }

    func stopWorkout() {
        session?.end()
        builder?.endCollection(withEnd: Date()) { _, _ in }
        isRunning = false
        statusText = "已停止"
    }

    // HealthKit 每次收到新心率時自動觸發
    func workoutBuilder(_ workoutBuilder: HKLiveWorkoutBuilder, didCollectDataOf collectedTypes: Set<HKSampleType>) {
        guard let hrType = HKQuantityType.quantityType(forIdentifier: .heartRate),
              collectedTypes.contains(hrType),
              let stats = workoutBuilder.statistics(for: hrType),
              let quantity = stats.mostRecentQuantity() else { return }

        let bpm = Int(quantity.doubleValue(for: HKUnit(from: "count/min")).rounded())
        DispatchQueue.main.async {
            self.currentBPM = bpm
        }
        pushHeartRate(bpm: bpm)
    }

    func workoutBuilderDidCollectEvent(_ workoutBuilder: HKLiveWorkoutBuilder) {}

    private func pushHeartRate(bpm: Int) {
        var req = URLRequest(url: serverURL)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body: [String: Any] = ["hr": bpm, "source": "AppleWatch"]
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        URLSession.shared.dataTask(with: req).resume()
    }
}

struct ContentView: View {
    @StateObject private var manager = WatchHeartRateManager()

    var body: some View {
        VStack(spacing: 8) {
            Text("AI 教練心率推播").font(.headline)
            Text("\(manager.currentBPM) BPM")
                .font(.system(size: 32, weight: .bold))
                .foregroundColor(.red)
            Text(manager.statusText).font(.footnote).foregroundColor(.secondary)
            Button(manager.isRunning ? "停止" : "開始同步") {
                manager.isRunning ? manager.stopWorkout() : manager.requestPermissionAndStart()
            }
            .buttonStyle(.borderedProminent)
            .tint(manager.isRunning ? .red : .green)
        }
    }
}
