import XCTest

/// Runs through `ios/Tools/flaky_proxy.py`, which can take the connection away.
final class OfflineTests: KredenzTestCase {
    @MainActor private func connection(_ on: Bool) async throws {
        _ = try await URLSession.shared.data(from: URL(string: "http://127.0.0.1:8003/" + (on ? "on" : "off"))!)
    }

    @MainActor func testShoppingSurvivesALostConnectionAndARestart() async throws {
        try await connection(true)
        let other = try await Person("demo")
        let name = "Kerzen \(Int.random(in: 1000...9999))"
        let arguments = ["-server", "http://127.0.0.1:8002", "-user", "demo"]
        let app = XCUIApplication()
        app.launchArguments = ["-reset"] + arguments
        app.launch()
        open(.shopping)
        let open = app.buttons.matching(NSPredicate(format: "identifier == 'item' AND isSelected == false"))
        let label = waitFor(open.firstMatch).label
        sleep(6) // The app copies everyday data after the first exchange.

        try await connection(false)
        app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@", label)).firstMatch.tap()
        let field = waitFor(app.textFields["quick-add"])
        field.tap(); field.typeText("3 " + name + "\n")
        _ = waitFor(app.buttons["status"])

        app.terminate()
        app.launchArguments = arguments
        app.launch()
        self.open(.shopping)
        let ticked = app.buttons.matching(NSPredicate(format: "identifier == 'item' AND label == %@ AND isSelected == true", label)).firstMatch
        _ = waitFor(ticked, 20)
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
}
