import Foundation
import Observation

/// The plan on the screen. Changes to a draft show at once and are saved one after the other.
@MainActor @Observable public final class PlanEditor {
    public struct Move: Hashable, Sendable { public var title: String, day: String; var back: PlanChange }

    /// What the server last returned.
    public private(set) var stored: Plan?
    private var unsaved: [PlanChange] = []
    public var error: (any Error)?
    /// The last move, as long as it can be taken back.
    public private(set) var lastMove: Move?
    private var id: String?
    private(set) var saving: Task<Void, Never>?
    /// Rises when a change was taken back because the server refused it.
    private var failures = 0

    public init() {}
    public var plan: Plan? { stored.map { unsaved.reduce($0) { Arrange.applied($1, to: $0) } } }

    /// Reads a plan. What is still being saved counts more than what this answer says.
    public func load(_ id: String?, from household: Household) async {
        if self.id != id { self.id = id; stored = nil; unsaved = []; lastMove = nil; error = nil }
        guard let id else { return }
        do {
            let value: Plan = try await household.api.get(household.root + "/plans/" + id)
            guard self.id == id, unsaved.isEmpty, value.revision >= stored?.revision ?? 0 else { return }
            if stored != value { stored = value }
        } catch is CancellationError {
        } catch {
            guard self.id == id else { return }
            if stored == nil || (error as? APIError)?.isPassing != true { self.error = error }
            household.noticed(error)
        }
    }
    /// Shows a plan the server just returned, which may be a new draft with another ID.
    public func accept(_ plan: Plan) { id = plan.id; stored = plan; unsaved = []; lastMove = nil; error = nil }

    public func move(_ meal: Meal, to day: String, in household: Household) {
        guard let plan, plan.state == "draft", !meal.locked, meal.localDate != day else { return }
        let moved = Arrange.moving(meal, to: day, in: plan.meals, weekStart: plan.weekStart)
        let back = moved.compactMap { new in plan.meals.first { $0.id == new.id }?.body }
        change(PlanChange(meals: moved.map(\.body)), in: household)
        lastMove = Move(title: meal.title, day: day, back: PlanChange(meals: back))
    }
    public func undoMove(in household: Household) { if let move = lastMove { change(move.back, in: household) } }
    public func forgetMove(_ move: Move) { if lastMove == move { lastMove = nil } }

    /// Changes a draft at once. Use `patch` for a confirmed plan, which becomes a new draft with other meals.
    public func change(_ change: PlanChange, in household: Household) {
        guard let id, stored != nil else { return }
        lastMove = nil; error = nil
        unsaved.append(change)
        let before = saving
        saving = Task {
            await before?.value
            // An earlier change failed and took the ones after it along.
            guard self.id == id, unsaved.first == change, let base = stored else { return }
            let path = household.root + "/plans/" + id
            do {
                let saved: Plan
                do { saved = try await household.api.send("PATCH", path, change.patch(revision: base.revision)) }
                catch let error as APIError where error.code == "STALE_REVISION" {
                    // Someone else saved something. That only matters if it touched the same meals.
                    let fresh: Plan = try await household.api.get(path, .init(live: true))
                    guard Arrange.stillFits(change, before: base, fresh: fresh) else { throw APIError(409, "PLAN_CHANGED") }
                    saved = try await household.api.send("PATCH", path, change.patch(revision: fresh.revision))
                }
                guard self.id == id else { return }
                stored = saved
                unsaved.removeFirst()
                if unsaved.isEmpty { household.changed() }
            } catch {
                let fresh: Plan? = try? await household.api.get(path, .init(live: true))
                guard self.id == id else { return }
                failures += 1
                stored = fresh ?? base; unsaved = []; lastMove = nil
                self.error = error
                household.noticed(error)
            }
        }
    }
    /// Waits until everything is saved. Nothing is built on a plan whose last change was just taken back.
    private func settled() async throws -> Plan {
        let before = failures
        await saving?.value
        guard failures == before, let stored else { throw CancellationError() }
        return stored
    }
    /// Saves a change and shows the plan the server answers with.
    public func patch(_ change: PlanChange, in household: Household) async throws {
        let plan = try await settled()
        accept(try await household.api.send("PATCH", household.root + "/plans/" + plan.id, change.patch(revision: plan.revision)))
        household.changed()
    }
    public func confirm(in household: Household) async throws {
        let plan = try await settled()
        accept(try await household.api.send("POST", household.root + "/plans/\(plan.id)/confirm", Schemas.PlanConfirm(expectedRevision: plan.revision)))
        household.changed()
        await household.refresh()
    }
}
