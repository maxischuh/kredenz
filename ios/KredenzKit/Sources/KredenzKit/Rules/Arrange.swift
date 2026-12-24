import Foundation

/// Moving meals within a week. The same rules as `frontend/src/features/week/arrange.ts`.
public struct PlanChange: Hashable, Sendable {
    public var meals: [MealBody] = [], locks: [String: Bool] = [:], removed: [String] = []
    public init(meals: [MealBody] = [], locks: [String: Bool] = [:], removed: [String] = []) { self.meals = meals; self.locks = locks; self.removed = removed }
    public func patch(revision: Int) -> Schemas.PlanPatch {
        .init(expectedRevision: revision, meals: meals.isEmpty ? nil : meals, removedMealIds: removed.isEmpty ? nil : removed,
              locks: locks.isEmpty ? nil : .init(additionalProperties: locks))
    }
}

public extension Meal {
    var body: MealBody {
        .init(id: id, localDate: localDate, slot: slot, productionId: productionId, recipeVersionId: recipeVersionId, manualTitle: manualTitle, locked: locked,
              diners: diners.map { .init(membershipId: $0.membershipId, guestKey: $0.guestKey, portions: $0.portions) })
    }
}

public enum Arrange {
    /// Meals in the order they are eaten; custom slots follow.
    public static func slotOrder(_ slot: String) -> Int { Choices.slots.firstIndex(of: slot) ?? Choices.slots.count }

    /// The dinner a lunch is left over from: the same dish cooked one or two evenings before.
    public static func source(of lunch: Meal, in meals: [Meal]) -> Meal? {
        guard lunch.slot == "lunch" else { return nil }
        return meals.filter { $0.slot == "dinner" && $0.productionId == lunch.productionId && (1...2).contains(Format.days(from: $0.localDate, to: lunch.localDate)) }
            .max { $0.localDate < $1.localDate }
    }
    /// The dish whose leftovers suit a lunch on this day: from the evening before, otherwise from the one before that.
    public static func leftover(for day: String, in meals: [Meal]) -> Meal? {
        for back in 1...2 {
            let evening = meals.filter { $0.slot == "dinner" && Format.days(from: $0.localDate, to: day) == back }
            if !evening.isEmpty { return evening.first { isMain($0, meals) } ?? evening[0] }
        }
        return nil
    }
    /// Side dishes share an evening with the dish that leaves lunch, or stand after it.
    static func isMain(_ meal: Meal, _ meals: [Meal]) -> Bool {
        let together = meals.filter { $0.localDate == meal.localDate && $0.slot == meal.slot }
        let leaves = together.filter { other in meals.contains { $0.slot == "lunch" && $0.productionId == other.productionId } }
        return leaves.isEmpty ? together.first?.id == meal.id : leaves.contains { $0.id == meal.id }
    }
    /// The meal that makes room when another one moves to this day.
    public static func partner(of moved: Meal, on day: String, in meals: [Meal]) -> Meal? {
        day == moved.localDate ? nil : meals.first { $0.localDate == day && $0.slot == moved.slot && !$0.locked && isMain($0, meals) == isMain(moved, meals) }
    }

    /// Moves a meal to another day. A meal of the same kind there takes its old place. Lunches made
    /// from a moved dinner keep their day and people and get the dish that is now cooked before them.
    public static func moving(_ moved: Meal, to day: String, in meals: [Meal], weekStart: String) -> [Meal] {
        var order: [String] = [], changed: [String: Meal] = [:]
        func set(_ meal: Meal, _ edit: (inout Meal) -> Void) {
            var copy = meal
            edit(&copy)
            if changed.updateValue(copy, forKey: meal.id) == nil { order.append(meal.id) }
        }
        func serve(_ lunch: Meal, _ dish: Meal) {
            set(lunch) { $0.productionId = dish.productionId; $0.recipeVersionId = dish.recipeVersionId; $0.manualTitle = dish.manualTitle; $0.title = dish.title }
        }
        let partner = partner(of: moved, on: day, in: meals)
        set(moved) { $0.localDate = day }
        if let partner { set(partner) { $0.localDate = moved.localDate } }
        if moved.slot == "dinner" {
            for lunch in meals where lunch.slot == "lunch" && !lunch.locked {
                guard let source = source(of: lunch, in: meals), source.id == moved.id || source.id == partner?.id else { continue }
                if let other = source.id == moved.id ? partner : moved { serve(lunch, other); continue }
                // The old evening is empty now, so the leftovers go with the dish where there is room.
                let next = Format.adding(Format.days(from: moved.localDate, to: lunch.localDate), to: day)
                let now = meals.map { changed[$0.id] ?? $0 }
                if Format.days(from: weekStart, to: next) < 7, !now.contains(where: { $0.slot == "lunch" && $0.localDate == next && $0.id != lunch.id }) {
                    set(lunch) { $0.localDate = next }
                } else if let earlier = leftover(for: lunch.localDate, in: now) { serve(lunch, earlier) }
            }
        }
        return order.compactMap { changed[$0] }
    }

    /// The plan as it will look once the server has saved a change.
    public static func applied(_ change: PlanChange, to plan: Plan) -> Plan {
        var result = plan
        result.meals = plan.meals.filter { !change.removed.contains($0.id) }.map { meal in
            var meal = meal
            meal.locked = change.locks[meal.id] ?? meal.locked
            guard let body = change.meals.first(where: { $0.id == meal.id }) else { return meal }
            meal.title = plan.meals.first { $0.productionId == body.productionId }?.title ?? meal.title
            meal.localDate = body.localDate
            meal.productionId = body.productionId ?? meal.productionId
            meal.recipeVersionId = body.recipeVersionId
            meal.manualTitle = body.manualTitle
            return meal
        }
        return result
    }
    /// Whether a change still means the same after someone else saved: its own meals look as they did.
    public static func stillFits(_ change: PlanChange, before: Plan, fresh: Plan) -> Bool {
        fresh.state == before.state && (change.meals.compactMap(\.id) + change.locks.keys + change.removed).allSatisfy { id in
            func look(_ plan: Plan) -> Meal? { plan.meals.first { $0.id == id }.map { var meal = $0; meal.eventId = ""; return meal } }
            return look(fresh) != nil && look(fresh) == look(before)
        }
    }
}
