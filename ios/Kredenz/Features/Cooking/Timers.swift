import KredenzKit
import SwiftUI
import UserNotifications

/// Kitchen timers. They continue while the phone is locked, because iOS announces their end.
@Observable final class Timers {
    struct Running: Identifiable { let id = UUID(); var label: String, start: Date, end: Date }
    static let shared = Timers()
    private(set) var running: [Running] = []
    /// Rises when a timer ends while the app is open.
    private(set) var ended = 0
    private let presenter = Presenter()

    func start(seconds: Int, label: String, text: String) {
        let timer = Running(label: label, start: .now, end: .now.addingTimeInterval(Double(seconds)))
        withAnimation { running.append(timer) }
        Task {
            let center = UNUserNotificationCenter.current()
            center.delegate = presenter
            if (try? await center.requestAuthorization(options: [.alert, .sound])) == true, running.contains(where: { $0.id == timer.id }) {
                let content = UNMutableNotificationContent()
                content.title = label; content.body = text; content.sound = .default; content.interruptionLevel = .timeSensitive
                try? await center.add(UNNotificationRequest(identifier: timer.id.uuidString, content: content, trigger: UNTimeIntervalNotificationTrigger(timeInterval: max(1, timer.end.timeIntervalSinceNow), repeats: false)))
            }
        }
        Task {
            try? await Task.sleep(until: .now + .seconds(seconds), clock: .continuous)
            if running.contains(where: { $0.id == timer.id }) { ended += 1 }
        }
    }
    func stop(_ timer: Running) {
        withAnimation { running.removeAll { $0.id == timer.id } }
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [timer.id.uuidString])
    }
    /// Shows the end of a timer also while the app is in front.
    private final class Presenter: NSObject, UNUserNotificationCenterDelegate {
        nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions { [.banner, .sound] }
    }
}

/// The running timers above the main button of a screen.
struct TimerStrip: View {
    @Environment(Timers.self) private var timers
    @Environment(\.t) private var t
    var body: some View {
        VStack(spacing: 8) {
            ForEach(timers.running) { timer in
                TimelineView(.periodic(from: timer.start, by: 1)) { context in
                    let over = context.date >= timer.end
                    HStack(spacing: 12) {
                        IconView(.clock, size: 20).foregroundStyle(over ? Color.onAccent : .highlight)
                        if over { Text(t("ios.timer.done")).font(.interface(17, .semibold)) }
                        else { Text(timerInterval: timer.start...timer.end, countsDown: true).font(.interface(19, .semibold)).monospacedDigit() }
                        Text(timer.label).font(.quiet(16)).lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                        Button { timers.stop(timer) } label: { IconView(over ? .check : .no, size: 17).frame(width: 40, height: 40).contentShape(.circle) }.buttonStyle(.plain).accessibilityLabel(t("ios.timer.stop"))
                    }
                    .foregroundStyle(over ? Color.onAccent : .ink).padding(.leading, 16).padding(.trailing, 6).frame(minHeight: 50)
                    .background(over ? Color.accentOrange : .clear, in: .capsule).glassEffect(.regular, in: .capsule)
                }
            }
        }
        .padding(.horizontal, .pagePadding).sensoryFeedback(.success, trigger: timers.ended)
    }
}
