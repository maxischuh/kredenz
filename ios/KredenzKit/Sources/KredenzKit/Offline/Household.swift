import Foundation
import Observation

/// Shared data of one household for one user: the shopping list, waiting entries and the exchange with the server.
@MainActor @Observable public final class Household {
    /// What the connection line of the shopping list says.
    public enum Status: String, Sendable { case offline, connecting, online, syncing }

    public let id: String, userId: String, api: API
    public var root: String { "/households/" + id }
    public var scope: String { Store.scope(user: userId, household: id) }
    public internal(set) var timezone: String
    public var connection: Connection { api.connection }

    public internal(set) var status: Status = .connecting
    public internal(set) var error: (any Error)?
    /// Rises when a screen should read again because something was saved.
    public internal(set) var version = 0

    // Waiting on this device.
    public internal(set) var ticks: [Tick] = []
    public internal(set) var entries: [Entry] = []
    /// Entries the server confirmed, shown until the data they changed was read again.
    struct Sent { var entry: Entry, at: Int }
    var sent: [Sent] = []
    var clock = 0
    /// Server IDs of food that was cooked without a connection.
    @ObservationIgnored var foods: [String: String] = [:]

    // The shared list.
    public internal(set) var plans: [Schemas.PlanSummary]?
    public internal(set) var list: Shopping?
    public internal(set) var snapshot: Snapshot?
    /// The week whose list is shown, if somebody chose one.
    public internal(set) var chosenPlan: String?
    public internal(set) var listError: (any Error)?
    /// Answers to own changes, shown until the shared list has caught up.
    var answers: [String: ShoppingItem] = [:]
    var drafts: [String: Bool] = [:]

    /// The server does not know this user any more, or knows other households.
    @ObservationIgnored var identityChanged: (Bool) -> Void = { _ in }
    @ObservationIgnored var running = false
    @ObservationIgnored var busy = false
    @ObservationIgnored var rerun = false
    @ObservationIgnored var loop: Task<Void, Never>?
    @ObservationIgnored var listener: Task<Void, Never>?
    @ObservationIgnored var preparing: Task<Void, Never>?
    @ObservationIgnored var prepared = Date.distantPast
    @ObservationIgnored var writing: [String: Task<Void, Never>] = [:]
    @ObservationIgnored public var interval = 10.0
    @ObservationIgnored public var prepareAfter = 4.0

    public init(id: String, userId: String, timezone: String, api: API) {
        self.id = id; self.userId = userId; self.timezone = timezone; self.api = api
    }

    /// Entries to show on top of data whose reading began at `stamp`.
    public func entries(since stamp: Int) -> [Entry] { Entry.runnable(sent.filter { $0.at > stamp }.map(\.entry) + entries) }
    public var stamp: Int { clock }
    public var conflicts: [Entry] { entries.filter { $0.status == .conflict } }
    public func changed() { version += 1 }
    public func today() -> String { Format.today(zone: timezone) }

    func confirmed(_ entry: Entry) {
        clock += 1
        var entry = entry
        entry.status = .queued
        entry.food = foods[Entry.localFood(entry.ref)]
        sent.append(Sent(entry: entry, at: clock))
        if sent.count > 200 { sent.removeFirst(sent.count - 200) }
    }
    func loadQueue() async {
        do {
            let (ticks, entries) = try await (api.store.ticks(scope), api.store.entries(scope))
            if self.ticks != ticks { self.ticks = ticks }
            if self.entries != entries { self.entries = entries }
        } catch { self.error = APIError.storage }
    }

    // MARK: Recording

    /// Records an entry directly while connected, so its problems appear where it was entered.
    /// Without a certain answer it is saved here and sent later under the same operation ID.
    public func record(_ entry: Entry) async throws {
        var entry = entry
        if case .eaten(let plan, let event, var body) = entry.content, let food = foods[body.foodId] {
            entry.touches = entry.touches.map { $0 == "food:" + body.foodId ? "food:" + food : $0 }
            body.foodId = food
            entry.content = .eaten(plan: plan, event: event, body)
        }
        let waiting = try await api.store.entries(scope)
        if !connection.offline, waiting.isEmpty {
            entry.attempted = true
            do {
                let request = entry.request
                let result = try await api.raw(request.method, root + request.path, body: request.body.map { try JSONEncoder().encode($0) }, .init(wait: Self.sendWait))
                remember(entry, result)
                confirmed(entry)
                return
            } catch let error as APIError where error.status == 0 { /* Uncertain: keep it and send it again. */ }
        }
        try await save(entry)
    }
    /// Keeps an entry on this device and tries to send it.
    public func save(_ entry: Entry, replacing superseded: [Int] = []) async throws {
        try await api.store.add(entry, replacing: superseded)
        await loadQueue()
        connect()
    }
    func remember(_ entry: Entry, _ result: Data?) {
        guard case .cooked = entry.content, let result, let food = (try? JSONDecoder().decode(Schemas.BatchView.self, from: result))?.foodId else { return }
        foods[Entry.localFood(entry.ref)] = food
    }
    public func discard(_ entry: Entry) async throws {
        try await api.store.discard(entry)
        await loadQueue()
        connect()
    }
    public func tickWaiting(_ entry: Entry, checked: Bool) async throws {
        try await api.store.change(entry.sequence) { if case .manualItem(let body, _) = $0.content { $0.content = .manualItem(body, checked: checked) } }
        await loadQueue()
    }
    /// Applies a conflicting entry again, based on the current shared state.
    public func keepMine(_ entry: Entry) async throws {
        try await save(rebased(entry), replacing: [entry.sequence])
    }

    // MARK: Sending

    static let sendWait = 15.0
    static func choice(in round: Round, for recipe: String) -> String? { round.ownChoices.first { $0.recipe.id == recipe }?.choice }

    func send(_ entry: Entry) async throws -> Data? {
        let live = API.Options(wait: Self.sendWait, live: true)
        if case .vote(let round, let recipe, let choice, let known) = entry.content {
            // Votes have no operation history. Only this person can change them, so a value this
            // device never saw means a newer choice was made on another one.
            let current = Self.choice(in: try await api.get(root + "/rounds/" + round, live), for: recipe)
            if current == choice { return nil }
            if !known.contains(current ?? "") { throw APIError(409, "VOTE_CHANGED") }
        }
        let request = entry.request
        return try await api.raw(request.method, root + request.path, body: request.body.map { try JSONEncoder().encode($0) }, .init(wait: Self.sendWait))
    }

    func rebased(_ entry: Entry) async throws -> Entry {
        let live = API.Options(wait: Self.sendWait, live: true), root = root
        func found<T>(_ value: T?) throws -> T { if let value { value } else { throw APIError(404, "NOT_FOUND") } }
        func outcome(_ plan: String, _ event: String) async throws -> Int {
            let all: [Outcome] = try await api.get(root + "/plans/\(plan)/outcomes", live)
            return try found(all.first { $0.eventId == event }).revision
        }
        var fresh = entry
        fresh.operation = newID(); fresh.attempted = false; fresh.status = .queued; fresh.error = nil; fresh.reasons = []
        switch entry.content {
        case .manualItem: break
        case .vote(let round, let recipe, let choice, _):
            fresh.content = .vote(round: round, recipe: recipe, choice: choice, known: [Self.choice(in: try await api.get(root + "/rounds/" + round, live), for: recipe) ?? ""])
        case .cooked(let plan, var body):
            let batches: [Batch] = try await api.get(root + "/productions", live), lots: [Lot] = try await api.get(root + "/lots", live)
            body.expectedRevision = try found(batches.first { $0.id == body.productionId }).revision
            body.inputs = try body.inputs.map { input in
                var input = input
                input.expectedRevision = try found(lots.first { $0.id == input.lotId }).revision
                return input
            }
            fresh.content = .cooked(plan: plan, body)
        case .outcome(let plan, let event, var body):
            body.expectedRevision = try await outcome(plan, event)
            fresh.content = .outcome(plan: plan, event: event, body)
        case .eaten(let plan, let event, var body):
            body.expectedOutcomeRevision = try await outcome(plan, event)
            if !Entry.isLocal(body.foodId) {
                let foods: [Food] = try await api.get(root + "/cooking/finished-food", live)
                body.expectedRevision = try found(foods.first { $0.id == body.foodId }).revision
            }
            fresh.content = .eaten(plan: plan, event: event, body)
        }
        return fresh
    }
}

/// An unchanged form keeps its operation ID, so saving again after a lost response never records it twice.
@MainActor public final class OperationID {
    private var content: AnyHashable?, id = ""
    public init() {}
    public func callAsFunction(_ content: some Hashable) -> String {
        if self.content != AnyHashable(content) { self.content = AnyHashable(content); id = newID() }
        return id
    }
}
