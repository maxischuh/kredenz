import XCTest

/// Runs the app against `backend/tests/serve_e2e.py`, which holds only synthetic data.
class KredenzTestCase: XCTestCase {
    static let server = ProcessInfo.processInfo.environment["KREDENZ_SERVER"] ?? "http://127.0.0.1:8001"
    @MainActor var app: XCUIApplication { XCUIApplication() }

    // A failed test may leave the phone dark.
    @MainActor override func setUp() async throws {
        continueAfterFailure = false
        XCUIDevice.shared.appearance = .light
    }
    @MainActor override func tearDown() async throws { if testRun?.totalFailureCount ?? 0 > 0 { picture("failure-" + name.filter(\.isLetter)) } }

    /// Starts like a phone that already knows its server and user.
    @MainActor @discardableResult func start(as user: String, _ arguments: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-reset", "-server", Self.server, "-user", user] + arguments
        app.launch()
        XCTAssert(app.tabBars.buttons.firstMatch.waitForExistence(timeout: 20))
        return app
    }
    /// The tabs keep their order in both languages.
    enum Tab: Int { case discover, week, shopping, library }
    @MainActor func open(_ tab: Tab) { app.tabBars.buttons.element(boundBy: tab.rawValue).tap() }

    /// Attaches a picture of the screen, and writes it to a folder if one is given.
    @MainActor func picture(_ name: String) {
        let shot = XCUIScreen.main.screenshot(), attachment = XCTAttachment(screenshot: shot)
        attachment.name = name; attachment.lifetime = .keepAlways
        add(attachment)
        if let folder = ProcessInfo.processInfo.environment["KREDENZ_PICTURES"] { try? shot.pngRepresentation.write(to: URL(filePath: folder).appending(path: name + ".png")) }
    }
    @MainActor func waitFor(_ element: XCUIElement, _ seconds: Double = 10, file: StaticString = #filePath, line: UInt = #line) -> XCUIElement {
        XCTAssert(element.waitForExistence(timeout: seconds), "\(element) is missing", file: file, line: line)
        return element
    }
}
