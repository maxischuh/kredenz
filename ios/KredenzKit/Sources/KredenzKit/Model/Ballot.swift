import Foundation
import Observation

/// The vote of one week as this person sees it. A choice shows at once and is saved in the background.
@MainActor @Observable public final class Ballot {
    private let reader = Reader<Schemas.VotingWeek>()
    public private(set) var start = ""
    public var error: (any Error)?
    /// Choices on their way to the server.
    private var casting: [Entry] = []
    @ObservationIgnored private(set) var saving: Task<Void, Never>?

    public init() {}
    public var week: Schemas.VotingWeek? { reader.value }
    public var loadError: (any Error)? { reader.visibleError }
    public var isSaving: Bool { !casting.isEmpty }
    /// The round including everything this person said that the server has not counted yet.
    public func round(_ household: Household) -> Round? {
        reader.value?.round.map { Projection.round($0, household.entries(since: reader.stamp) + casting) }
    }

    public func load(_ start: String, from household: Household) async {
        self.start = start
        await reader.load("/rounds/week?week_start=" + start, from: household)
    }
    /// Takes over a round the server just returned.
    public func show(_ round: Round, stamp: Int) {
        guard var week = reader.value, week.weekStart == round.weekStart else { return }
        week.round = round
        reader.set(week, stamp: stamp)
    }
    /// Saves one own choice, or removes it with nil. Without a connection it waits on this device.
    public func vote(_ recipe: String, _ choice: String?, in household: Household) {
        guard let stored = reader.value?.round, let shown = round(household) else { return }
        let key = "vote:\(stored.id):\(recipe)"
        let label = (shown.queue.map(\.recipe) + shown.ownChoices.map(\.recipe)).first { $0.id == recipe }?.title ?? ""
        func entry(replacing earlier: [Entry]) -> Entry {
            // Every value this device knows about; anything else on the server is a newer choice from another one.
            var known = [Household.choice(in: stored, for: recipe) ?? ""]
            for case .vote(_, _, let choice, let before) in earlier.map(\.content) { known += before + [choice ?? ""] }
            return Entry(scope: household.scope, label: label, touches: [key], content: .vote(round: stored.id, recipe: recipe, choice: choice, known: Array(Set(known)).sorted()))
        }
        let mine = entry(replacing: [])
        casting.append(mine)
        error = nil
        let before = saving
        saving = Task {
            await before?.value
            do {
                let earlier = household.entries.filter { $0.touches.contains(key) }
                if earlier.isEmpty { try await household.record(mine) } else { try await household.save(entry(replacing: earlier), replacing: earlier.map(\.sequence)) }
                // Only the last of several quick choices needs the new cards.
                if casting.last == mine, !household.connection.offline {
                    let stamp = household.stamp
                    if let fresh: Round = try? await household.api.get(household.root + "/rounds/" + stored.id, .init(live: true)) { show(fresh, stamp: stamp) }
                }
            } catch {
                self.error = error
                household.noticed(error)
            }
            casting.removeAll { $0 == mine }
        }
    }
}
