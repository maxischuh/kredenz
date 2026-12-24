import XCTest

/// Another icon from the settings, seen on the Home Screen.
final class AppIconTests: KredenzTestCase {
    @MainActor func testChoosingAnotherIcon() throws {
        let app = openSettings()
        app.swipeUp(); sleep(1); picture("icons")
        XCUIDevice.shared.appearance = .dark
        sleep(1); picture("icons-dark")
        XCUIDevice.shared.appearance = .light
        try choose("IconPlum", in: app)
        XCUIDevice.shared.press(.home)
        sleep(2); picture("home")
        // iOS keeps the choice, also for a fresh start.
        let again = openSettings()
        XCTAssert(find("IconPlum", in: again).isSelected)
        try choose("AppIcon", in: again)
    }
    @MainActor private func openSettings() -> XCUIApplication {
        let app = start(as: "demo")
        waitFor(app.buttons["settings"]).tap()
        _ = waitFor(app.staticTexts["Einstellungen"])
        return app
    }
    @MainActor private func find(_ icon: String, in app: XCUIApplication) -> XCUIElement {
        // Below the first screen of the settings, so it exists only after scrolling.
        let button = app.buttons["icon-" + icon]
        for _ in 0..<5 where !(button.exists && button.isHittable) { app.swipeUp(velocity: .slow) }
        return waitFor(button)
    }
    @MainActor private func choose(_ icon: String, in app: XCUIApplication) throws {
        let button = find(icon, in: app)
        button.tap()
        // iOS confirms the change itself. The Simulator of iOS 26.2 cannot, and then refuses every further change until it restarts.
        let alert = XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch
        guard alert.waitForExistence(timeout: 5) else { throw XCTSkip("This Simulator cannot show the message about a new icon.") }
        alert.buttons.firstMatch.tap()
        XCTAssert(button.wait(for: \.isSelected, toEqual: true, timeout: 5))
    }
}
