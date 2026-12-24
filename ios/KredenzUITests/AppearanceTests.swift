import XCTest

/// The same screens in the dark, in English and with the largest text.
final class AppearanceTests: KredenzTestCase {
    @MainActor func testFirstStartAndSettings() {
        let app = XCUIApplication()
        app.launchArguments = ["-reset"]
        app.launch()
        let server = waitFor(app.textFields["server"])
        picture("start-server")
        server.tap(); server.typeText(Self.server + "\n")
        let user = app.buttons["demo"]
        _ = waitFor(app.buttons["arrange-de"])
        picture("start-users")
        while !user.isHittable { app.swipeUp() }
        user.tap()
        waitFor(app.buttons["settings"]).tap()
        sleep(1); picture("settings")
        app.buttons["English"].tap()
        _ = waitFor(app.staticTexts["Settings"])
        XCUIDevice.shared.appearance = .dark
        sleep(2); picture("settings-dark")
        app.buttons["Deutsch"].tap()
        _ = waitFor(app.staticTexts["Einstellungen"])
    }
    @MainActor private func walk(_ prefix: String) {
        for (tab, name) in [(Tab.discover, "discover"), (.week, "week"), (.shopping, "shopping"), (.library, "library")] {
            open(tab); sleep(3); picture(prefix + "-" + name)
        }
        app.buttons.matching(identifier: "recipe").firstMatch.tap()
        sleep(2); picture(prefix + "-recipe")
        waitFor(app.buttons["cook"]).tap(); sleep(2); picture(prefix + "-cooking")
    }
    @MainActor func testDark() { XCUIDevice.shared.appearance = .dark; start(as: "demo"); walk("dark") }
    @MainActor func testLargestText() { start(as: "demo", ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]); walk("large") }
    /// Every control has a name and is large enough to hit.
    @MainActor func testAccessibility() throws {
        let app = start(as: "demo")
        var found: [String] = []
        for tab in [Tab.discover, .week, .shopping, .library] {
            open(tab); sleep(3)
            try app.performAccessibilityAudit(for: [.sufficientElementDescription, .hitRegion, .trait]) { issue in
                // The progress line is only read out, not tapped.
                if issue.auditType == .hitRegion, issue.element?.identifier == "progress" { return true }
                found.append("\(tab): \(issue.compactDescription) \(issue.element?.description ?? "") \(issue.element?.frame ?? .zero)"); return true
            }
        }
        XCTAssertEqual(found, [])
    }
}
