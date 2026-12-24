import Foundation
@testable import KredenzKit

/// Test data that the web app reads as well.
enum Fixtures {
    static let repository = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..").standardizedFileURL
    static func json(_ name: String) throws -> [String: Any] {
        try JSONSerialization.jsonObject(with: Data(contentsOf: repository.appending(path: "tests/fixtures/shared/\(name).json"))) as! [String: Any]
    }
    static func decode<T: Decodable>(_ value: Any, as type: T.Type = T.self) throws -> T {
        try JSONDecoder().decode(T.self, from: JSONSerialization.data(withJSONObject: value))
    }
    static var item: [String: Any] { try! json("settle")["item"] as! [String: Any] }
    static func item(_ changes: [String: Any] = [:]) throws -> ShoppingItem { try decode(item.merging(changes) { _, new in new }) }

    static func meal(_ slot: String, _ day: Int, _ dish: String, locked: Bool = false) -> Meal {
        let id = "\(slot)-\(day)-\(dish)"
        return Meal(eventId: "event-" + id, id: id, localDate: Format.adding(day, to: "2027-01-04"), slot: slot, productionId: dish,
                    recipeVersionId: "version-" + dish, title: dish, locked: locked, diners: [])
    }
    static func plan(_ meals: [Meal], state: String = "draft") -> Plan {
        Plan(id: "plan", revision: 1, inputRevision: 1, weekStart: "2027-01-04", state: state, totalServings: "0", dailyServings: .init(additionalProperties: [:]),
             meals: meals, productions: [], conflicts: [], demandDelta: .init(additionalProperties: [:]))
    }
    static func card(_ id: String) -> RecipeCard {
        RecipeCard(id: id, revision: 1, title: id, tags: [], dishTypes: ["main"], treat: false, typeOrigin: "user", nutrition: .init())
    }
}
