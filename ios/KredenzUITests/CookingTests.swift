import XCTest

final class CookingTests: KredenzTestCase {
    /// Cooks a dish of the confirmed week, eats from it, and finds both on the server once.
    @MainActor func testADishIsCookedAndEaten() async throws {
        let person = try await Person("demo"), confirmed = try await person.confirmedPlan(), id = try XCTUnwrap(confirmed, "Run ios/Tools/demo_week.py first.")
        let before = try await person.all("/cooking/finished-food")
        let cooked = Set(before.map { $0["production_id"] as? String }), plan = try await person.get("/plans/" + id)
        guard let meal = (plan["meals"] as! [Person.Object]).last(where: { !cooked.contains($0["production_id"] as? String) }) else { throw XCTSkip("Everything is cooked. Restart the test server.") }
        let title = meal["title"] as! String, production = meal["production_id"] as! String

        let app = start(as: "demo", ["-plan", id])
        open(.week)
        let row = app.buttons.matching(NSPredicate(format: "identifier == 'meal' AND label CONTAINS %@", title)).firstMatch
        _ = waitFor(app.buttons.matching(identifier: "meal").firstMatch)
        for _ in 0..<8 where !row.exists || row.frame.midY > 700 { app.swipeUp(velocity: .slow) }
        row.tap()
        waitFor(app.buttons["record-cooked"]).tap()
        waitFor(app.descendants(matching: .any)["Ohne Vorrat eintragen"].firstMatch).tap()
        let deadline = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Bitte auswählen' OR value CONTAINS 'Bitte auswählen'")).firstMatch
        for _ in 0..<4 where !deadline.isHittable { app.swipeUp() }
        deadline.tap()
        waitFor(app.buttons["Keine Frist nötig"].firstMatch).tap()
        let stored = app.descendants(matching: .any)["stored"].firstMatch
        for _ in 0..<3 where !stored.isHittable { app.swipeUp() }
        stored.tap()
        picture("cooked-filled")
        waitFor(app.buttons["save-cooked"]).tap()

        waitFor(app.buttons["record-eaten"]).tap()
        sleep(1); picture("eaten")
        waitFor(app.buttons["save-eaten"]).tap()
        var food: [Person.Object] = []
        for _ in 0..<15 {
            food = try await person.all("/cooking/finished-food").filter { $0["production_id"] as? String == production }
            if let first = food.first, first["quantity"] as? String != first["original_quantity"] as? String, first["revision"] as? Int ?? 0 > 1 { break }
            try await Task.sleep(for: .milliseconds(500))
        }
        sleep(1); picture("meal-eaten")
        XCTAssertEqual(food.count, 1)
        XCTAssertGreaterThan(food.first?["revision"] as? Int ?? 0, 1, "Eating changes the cooked food")
    }
}
