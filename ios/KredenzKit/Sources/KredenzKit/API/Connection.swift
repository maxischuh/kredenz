import Foundation
import Observation

/// Whether Kredenz answers. A phone away from home still has internet, so only answers from the server count.
@MainActor @Observable public final class Connection {
    public enum Reach: Sendable { case checking, online, offline }
    public private(set) var reach = Reach.checking
    /// Rises whenever views should read again: after a lost connection returns or saved entries were sent.
    public private(set) var epoch = 0
    /// Visible data that came from this device, and when it was saved.
    public private(set) var copies: [String: Date] = [:]
    @ObservationIgnored private var lost = false
    @ObservationIgnored private var waiting: [UUID: () -> Void] = [:]

    public init() {}
    public var offline: Bool { reach == .offline }

    func reached() {
        guard reach != .online else { return }
        reach = .online
        if lost { lost = false; epoch += 1 }
    }
    public func unreachable() {
        lost = true
        guard reach != .offline else { return }
        reach = .offline
        waiting.values.forEach { $0() }
    }
    /// The phone is on a network again. Whether that leads to Kredenz is unknown until it answers.
    public func check() { if reach == .offline { reach = .checking } }
    public func readAgain() { epoch += 1 }
    func usedCopy(_ path: String, _ savedAt: Date?) { if copies[path] != savedAt { copies[path] = savedAt } }
    public func forgetCopies() { copies = [:] }
    public func oldestCopy(_ prefixes: [String]) -> Date? {
        copies.filter { path, _ in prefixes.contains { path.hasPrefix($0) } }.values.min()
    }
    /// Calls `action` once when the connection is lost.
    func whenLost(_ action: @escaping () -> Void) -> UUID { let id = UUID(); waiting[id] = action; return id }
    func forget(_ id: UUID) { waiting[id] = nil }
}
