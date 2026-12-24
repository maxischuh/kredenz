import XCTest

/// Runs through `ios/Tools/flaky_proxy.py`, which can take the connection away.
final class OfflineTests: KredenzTestCase {
    @MainActor private func connection(_ on: Bool) async throws {
        _ = try await URLSession.shared.data(from: URL(string: "http://127.0.0.1:8003/" + (on ? "on" : "off"))!)
    }

    /// Items of an outdated list cannot be ticked, and other tests change the plan.
    @MainActor private func current(_ person: Person) async throws {
        guard let plan = try await person.confirmedPlan() else { return XCTFail("Run ios/Tools/demo_week.py first.") }
        let list = try await person.get("/plans/\(plan)/shopping")
        if list["stale"] as? Bool == true { _ = try await person.send("POST", "/plans/\(plan)/shopping/recalculate", ["expected_revision": list["plan_revision"]!, "expected_list_revision": list["revision"]!, "store_id": list["store_id"]!]) }
    }

    @MainActor func testShoppingSurvivesALostConnectionAndARestart() async throws {
        try await connection(true)
        let other = try await Person("demo")
        try await current(other)
        let name = "Kerzen \(Int.random(in: 1000...9999))"
        let arguments = ["-server", "http://127.0.0.1:8002", "-user", "demo"]
        let app = XCUIApplication()
        app.launchArguments = ["-reset"] + arguments
        app.launch()
        open(.shopping)
        let open = app.buttons.matching(NSPredicate(format: "identifier == 'item' AND isSelected == false"))
        _ = waitFor(open.firstMatch)
        app.swipeUp() // Messages above the list may push its first items under the add field.
        let row = try XCTUnwrap(open.allElementsBoundByIndex.first { (200...600).contains($0.frame.midY) }), label = row.label
        sleep(6) // The app copies everyday data after the first exchange.

        try await connection(false)
        app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@", label)).firstMatch.tap()
        _ = waitFor(app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@ AND isSelected == true", label)).firstMatch)
        let field = waitFor(app.textFields["quick-add"])
        field.tap(); field.typeText("3 " + name + "\n")
        _ = waitFor(app.buttons["status"])

        app.terminate()
        app.launchArguments = arguments
        app.launch()
        self.open(.shopping)
        let ticked = app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@ AND isSelected == true", label)).firstMatch
        _ = waitFor(app.buttons.matching(identifier: "item").firstMatch, 20)
        for _ in 0..<8 where !ticked.exists { app.swipeUp() }
        _ = waitFor(ticked)
        picture("offline-shopping")
        let before = try await other.items()
        XCTAssertFalse(before.contains { $0["label"] as? String == name })

        try await connection(true)
        app.swipeDown()
        var after = before
        for _ in 0..<20 {
            after = try await other.items()
            if after.contains(where: { $0["label"] as? String == name }) { break }
            try await Task.sleep(for: .seconds(1))
        }
        XCTAssertEqual(after.filter { $0["label"] as? String == name }.count, 1)
        XCTAssertEqual(after.first { $0["label"] as? String == name }?["required_qty"] as? String, "3")
        XCTAssertEqual(after.first { $0["label"] as? String == label }?["checked"] as? Bool, true)
        picture("online-shopping")
    }

    /// Somebody changes the amount while this phone, without a connection, ticks the same item.
    @MainActor func testAChangedAmountAsks() async throws {
        try await connection(true)
        let other = try await Person("demo"), name = "Servietten \(Int.random(in: 1000...9999))"
        let body: Person.Object = ["label": name, "quantity": "2", "unit": "count"]
        let item = try await other.send("POST", "/shopping-items/manual", body)
        let app = XCUIApplication()
        app.launchArguments = ["-reset", "-server", "http://127.0.0.1:8002", "-user", "demo"]
        app.launch()
        open(.shopping)
        let row = app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@", name)).firstMatch
        _ = waitFor(app.buttons.matching(identifier: "item").firstMatch)
        for _ in 0..<12 where !row.exists || !row.isHittable { app.swipeUp() }
        try await connection(false)
        row.tap()
        try await Task.sleep(for: .seconds(2))
        _ = try await other.send("PATCH", "/shopping-items/\(item["id"] as! String)/manual", body.merging(["quantity": "6", "expected_revision": item["revision"]!]) { $1 })
        try await connection(true)
        for _ in 0..<12 where !app.buttons["review"].exists { app.swipeDown(); try await Task.sleep(for: .seconds(1)) }
        waitFor(app.buttons["review"]).tap()
        sleep(1); picture("question")
        let checked = try await other.items().first { $0["label"] as? String == name }?["checked"] as? Bool
        XCTAssertEqual(checked, false, "Nothing is decided without the person")
        waitFor(app.buttons["keep-mine"]).tap()
        var after = false
        for _ in 0..<30 where !after { after = try await other.items().first { $0["label"] as? String == name }?["checked"] as? Bool == true; try await Task.sleep(for: .milliseconds(500)) }
        XCTAssert(after)
    }
}
