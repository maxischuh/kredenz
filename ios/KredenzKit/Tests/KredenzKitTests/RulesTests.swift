import Foundation
import Testing
@testable import KredenzKit

@Suite struct RulesTests {
    @Test func ingredients() throws {
        let cases = try Fixtures.json("ingredient")
        for value in cases["split"] as! [[String]] {
            let line = try #require(Ingredient(value[0]), "\(value[0])")
            #expect([line.quantity(1, .de), line.rest] == [value[1], value[2]])
        }
        for line in cases["unchanged"] as! [String] { #expect(Ingredient(line) == nil, "\(line)") }
        for value in cases["scaled"] as! [[Any]] {
            let factor = Double(value[1] as! Int) / Double(value[2] as! Int)
            #expect(Ingredient(value[0] as! String)?.quantity(factor, Language(rawValue: value[3] as! String)!) == value[4] as? String)
        }
    }
    @Test func timesInSteps() throws {
        for value in try Fixtures.json("ingredient")["facts"] as! [[Any]] {
            let text = value[0] as! String, parts = StepFacts.split(text)
            #expect(parts.map(\.text).joined() == text)
            #expect(parts.filter(\.highlighted).map(\.text) == value[1] as! [String])
        }
        #expect(StepFacts.split("Bei 180 °C 25-30 Minuten, dann 1,5 Stunden, 90 Sekunden.").compactMap(\.seconds) == [1500, 5400, 90])
    }

    @Test func quickItems() {
        func read(_ text: String, _ language: Language = .de) -> [String]? { QuickItem(text, language).map { [$0.quantity, $0.unit, $0.label] } }
        #expect(read("  Hafermilch ") == ["1", "count", "Hafermilch"])
        #expect(read("2 kg Kartoffeln") == ["2", "kg", "Kartoffeln"])
        #expect(read("500g Mehl") == ["500", "g", "Mehl"])
        #expect(read("1,5 l Milch") == ["1.5", "l", "Milch"])
        #expect(read("1.5 l milk", .en) == ["1.5", "l", "milk"])
        #expect(read("3 Zitronen") == ["3", "count", "Zitronen"])
        #expect(read("2 x Butter") == ["2", "count", "Butter"])
        #expect(read("4 große Eier") == ["4", "count", "große Eier"])
        #expect(read("7up") == ["1", "count", "7up"])
        #expect(read("0 Eier") == ["1", "count", "0 Eier"])
        #expect(read("   ") == nil)
    }

    @Test func settling() throws {
        let cases = try Fixtures.json("settle"), base = cases["rejected"] as! [String: Any]
        for value in cases["cases"] as! [[String: Any]] {
            let ticks = try (value["ticks"] as! [[String: Any]]).map { changes in
                let row = base.merging(changes) { _, new in new }
                var tick = Tick(scope: "s", itemId: "a", expectedRevision: 1, checked: row["checked"] as! Bool)
                tick.status = .conflict
                tick.error = row["error"] as? String
                tick.serverRevision = row["server_revision"] as? Int
                tick.seen = try (row["seen"] as? [String: Any]).map { try Fixtures.decode($0) }
                return tick
            }
            let item = try (value["item"] as? [String: Any]).map { try Fixtures.item($0) }
            #expect(Settle.decide(ticks, item, stale: value["stale"] as! Bool).rawValue == value["decision"] as? String, "\(value["name"]!)")
        }
    }

    static func read(_ plan: Plan, _ slot: String) -> String {
        (0..<7).map { day in
            let titles = plan.meals.filter { $0.slot == slot && $0.localDate == Format.adding(day, to: plan.weekStart) }.map(\.title)
            return titles.isEmpty ? "-" : titles.joined(separator: "+")
        }.joined()
    }
    static func meals(_ value: [String: Any]) -> [Meal] {
        func dishes(_ key: String) -> [String] { ((value[key] as? String) ?? "").map(String.init) }
        let dinner = dishes("dinner"), lunch = dishes("lunch"), locked = value["locked"] as? [String] ?? []
        var meals: [Meal] = []
        for day in 0..<7 {
            for (slot, dishes) in [("dinner", dinner), ("lunch", lunch)] where day < dishes.count && dishes[day] != "-" { meals.append(Fixtures.meal(slot, day, dishes[day])) }
        }
        for (day, dish) in dishes("sides").enumerated() where dish != "-" { meals.append(Fixtures.meal("dinner", day, dish)) }
        return meals.map { var meal = $0; meal.locked = locked.contains(meal.id); return meal }
    }
    @Test func movingMeals() throws {
        let cases = try Fixtures.json("arrange")
        for value in cases["moves"] as! [[String: Any]] {
            let plan = Fixtures.plan(Self.meals(value))
            let moved = try #require(plan.meals.first { $0.id == value["move"] as? String })
            let changed = Arrange.moving(moved, to: Format.adding(value["to"] as! Int, to: plan.weekStart), in: plan.meals, weekStart: plan.weekStart)
            let after = Arrange.applied(PlanChange(meals: changed.map(\.body)), to: plan)
            #expect([Self.read(after, "dinner"), Self.read(after, "lunch")] == value["becomes"] as! [String], "\(value["name"]!)")
            if let count = value["changed"] as? Int { #expect(changed.count == count) }
        }
        let leftovers = cases["leftovers"] as! [String: Any], meals = Self.meals(leftovers)
        #expect((0..<7).map { Arrange.leftover(for: Format.adding($0, to: "2027-01-04"), in: meals)?.title ?? "-" }.joined() == leftovers["days"] as! String)
    }
    @Test func aChangeIsSentAgainOnlyWhileItsMealsLookTheSame() {
        let before = Fixtures.plan([Fixtures.meal("dinner", 0, "A"), Fixtures.meal("dinner", 3, "D"), Fixtures.meal("dinner", 5, "F")])
        let change = PlanChange(meals: Arrange.moving(before.meals[0], to: "2027-01-07", in: before.meals, weekStart: before.weekStart).map(\.body))
        #expect(Arrange.stillFits(change, before: before, fresh: Arrange.applied(PlanChange(locks: ["dinner-5-F": true]), to: before)))
        #expect(!Arrange.stillFits(change, before: before, fresh: Arrange.applied(PlanChange(locks: ["dinner-3-D": true]), to: before)))
        #expect(!Arrange.stillFits(change, before: before, fresh: Arrange.applied(PlanChange(removed: ["dinner-0-A"]), to: before)))
    }

    @Test func decimalsStayExact() {
        #expect(Decimals.combine("0.1", "0.2") == "0.3")
        #expect(Decimals.combine("2", "0.5", subtract: true) == "1.5")
        #expect(Decimals.combine("1.50", "1.5", subtract: true) == "0")
        #expect(Decimals.combine("1", "2", subtract: true) == "0")
        #expect(Decimals.suggested("2", available: "3") == "2")
        #expect(Decimals.suggested("4", available: "3") == "3")
    }
    @Test func thawedFoodKeepsItsRemainingTime() {
        let later = Cooking.resumedDeadline(useBy: "2027-01-06T12:00:00Z", frozenAt: "2027-01-05T12:00:00Z", thawedAt: Format.instant("2027-02-01T08:00:00Z")!)
        #expect(later == Format.instant("2027-02-02T08:00:00Z"))
    }

    @Test func heldEntriesHoldBackWhatBuildsOnThem() {
        func entry(_ id: String, _ touches: [String], conflict: Bool = false) -> Entry {
            var entry = Entry(scope: "s", operation: id, label: id, touches: touches, content: .outcome(plan: "p", event: "e", .init(clientOperationId: id, expectedRevision: 1, closed: true)))
            if conflict { entry.status = .conflict }
            return entry
        }
        let entries = [entry("a", ["x"], conflict: true), entry("b", ["x", "y"]), entry("c", ["y"]), entry("d", ["z"])]
        #expect(Entry.runnable(entries).map(\.operation) == ["d"])
    }
    @Test func votesCountAtOnce() {
        let round = Round(id: "r", revision: 1, weekStart: "2027-01-04", state: "open", membershipIds: [], eligible: true, status: "open", remaining: .init(least: 3, most: 5),
                          queue: ["a", "b"].map { .init(dishType: "main", recipe: Fixtures.card($0)) }, groups: [], ownChoices: [], progress: .init(complete: false, waitingFor: []), moreAvailable: false)
        func vote(_ recipe: String, _ choice: String?) -> Entry { Entry(scope: "s", label: recipe, content: .vote(round: "r", recipe: recipe, choice: choice, known: [""])) }
        let voted = Projection.round(round, [vote("a", "yes")])
        #expect(voted.queue.map(\.recipe.id) == ["b"])
        #expect(voted.ownChoices.map(\.choice) == ["yes"])
        #expect(voted.remaining == .init(least: 2, most: 4))
        #expect(Projection.round(round, [vote("a", "yes"), vote("a", nil)]).queue.map(\.recipe.id) == ["a", "b"])
    }
}
