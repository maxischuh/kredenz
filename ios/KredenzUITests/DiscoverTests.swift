import XCTest

final class DiscoverTests: KredenzTestCase {
    /// Votes with buttons and swipes until the week is covered, takes one choice back, and fills the week.
    @MainActor func testAWeekFromTheFirstCardToThePlan() async throws {
        let person = try await Person("demo")
        let app = start(as: "demo")
        open(.discover)
        sleep(2); picture("discover-set")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Nächste Woche'")).firstMatch.tap()
        let begin = app.buttons["start-vote"]
        if begin.waitForExistence(timeout: 5) { picture("discover-start"); begin.tap() }
        let card = app.buttons["card"]
        guard card.waitForExistence(timeout: 10) else { throw XCTSkip("Next week is already decided. Restart the test server for a new one.") }
        sleep(1); picture("discover-card")
        let first = card.label
        card.swipeRight(velocity: .fast)
        _ = waitFor(app.buttons.matching(NSPredicate(format: "identifier == 'card' AND label != %@", first)).firstMatch)
        _ = waitFor(app.buttons["undo-vote"])
        let week = try await person.week(containing: first)
        XCTAssertEqual(week, "yes")
        app.buttons["undo-vote"].tap()
        _ = waitFor(app.buttons.matching(NSPredicate(format: "identifier == 'card' AND label == %@", first)).firstMatch)
        let from = card.coordinate(withNormalizedOffset: .init(dx: 0.5, dy: 0.4))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(.init(dx: -40, dy: 4)), withVelocity: 120, thenHoldForDuration: 0.4)
        XCTAssertEqual(card.label, first, "A short pull decides nothing")
        card.tap()
        sleep(2); picture("discover-details")
        app.buttons["vote-favorite"].firstMatch.tap()
        _ = waitFor(app.buttons.matching(NSPredicate(format: "identifier == 'card' AND label != %@", first)).firstMatch)
        for _ in 0..<40 where card.exists { app.buttons["vote-yes"].firstMatch.tap(); usleep(450_000) }
        sleep(1); picture("discover-done")
    }
}
extension Person {
    /// The own choice for the dish a card names.
    func week(containing card: String) async throws -> String? {
        for _ in 0..<10 {
            for round in try await all("/rounds") {
                let own = try await get("/rounds/" + (round["id"] as! String))["own_choices"] as! [Object]
                if let choice = own.first(where: { card.localizedCaseInsensitiveContains(($0["recipe"] as! Object)["title"] as! String) }) { return choice["choice"] as? String }
            }
            try await Task.sleep(for: .milliseconds(400))
        }
        return nil
    }
}
