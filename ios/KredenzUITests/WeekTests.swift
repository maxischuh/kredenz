import XCTest

final class WeekTests: KredenzTestCase {
    private static let plan = "/plans"
    /// A draft for a far week of its own, so runs never meet each other's plans.
    @MainActor private func draft(_ person: Person) async throws -> Person.Object {
        let monday = Date(timeIntervalSince1970: 345_600 + 604_800 * Double(3_000 + Int(Date.now.timeIntervalSince1970) % 400_000 / 10))
        let week = monday.formatted(.iso8601.year().month().day())
        let me = try await person.all("/members"), diners = me.map { ["membership_id": $0["membership_id"]!, "portions": "1"] }
        func day(_ offset: Int) -> String { monday.addingTimeInterval(86_400 * Double(offset)).formatted(.iso8601.year().month().day()) }
        let meals: [Person.Object] = [("Suppe", 0), ("Auflauf", 2), ("Curry", 3)].map { title, offset in
            ["local_date": day(offset), "slot": "dinner", "production_key": title, "manual_title": title, "locked": false, "diners": diners]
        }
        return try await person.send("POST", Self.plan, ["week_start": week, "meals": meals])
    }
    private func days(_ plan: Person.Object) -> [String: String] {
        Dictionary(uniqueKeysWithValues: (plan["meals"] as! [Person.Object]).map { ($0["title"] as! String, $0["local_date"] as! String) })
    }

    @MainActor func testMealsMoveByDraggingAndTradePlaces() async throws {
        let person = try await Person("demo"), plan = try await draft(person), id = plan["id"] as! String, before = days(plan)
        let app = start(as: "demo", ["-plan", id])
        open(.week)
        func row(_ title: String) -> XCUIElement { app.buttons.matching(NSPredicate(format: "identifier == 'meal' AND label CONTAINS %@", title)).firstMatch }
        _ = waitFor(row("Curry"))
        sleep(1); picture("week-draft")
        row("Curry").press(forDuration: 0.7, thenDragTo: row("Suppe"), withVelocity: 260, thenHoldForDuration: 0.6)
        _ = waitFor(app.buttons["undo-move"])
        picture("week-moved")
        var after = before
        for _ in 0..<10 { after = days(try await person.get(Self.plan + "/" + id)); if after != before { break }; try await Task.sleep(for: .milliseconds(500)) }
        XCTAssertEqual(after["Curry"], before["Suppe"])
        XCTAssertEqual(after["Suppe"], before["Curry"], "The meal of that evening takes the old place")
        app.buttons["undo-move"].tap()
        for _ in 0..<10 { after = days(try await person.get(Self.plan + "/" + id)); if after == before { break }; try await Task.sleep(for: .milliseconds(500)) }
        XCTAssertEqual(after, before)

        // Holding without moving changes nothing, and neither opens the meal; a tap does.
        row("Auflauf").press(forDuration: 0.8)
        sleep(1)
        XCTAssert(app.buttons["Neue Woche planen"].exists)
        let resting = days(try await person.get(Self.plan + "/" + id))
        XCTAssertEqual(resting, before)
        row("Auflauf").tap()
        XCTAssert(app.buttons["Neue Woche planen"].waitForNonExistence(timeout: 5))
        app.navigationBars.buttons.firstMatch.tap()
        _ = waitFor(row("Auflauf"))

        // Add a meal from the library.
        app.swipeUp()
        waitFor(app.buttons["Mahlzeit hinzufügen"].firstMatch).tap()
        waitFor(app.buttons["choose-recipe"]).tap()
        waitFor(app.buttons["pick"].firstMatch, 15).tap()
        sleep(1); picture("meal-editor")
        app.swipeUp()
        let save = waitFor(app.buttons["save-meal"])
        for _ in 0..<20 where !save.isEnabled { try await Task.sleep(for: .milliseconds(300)) }
        save.tap()
        for _ in 0..<16 { after = days(try await person.get(Self.plan + "/" + id)); if after.count == 4 { break }; try await Task.sleep(for: .milliseconds(500)) }
        XCTAssertEqual(after.count, 4)
    }
}
