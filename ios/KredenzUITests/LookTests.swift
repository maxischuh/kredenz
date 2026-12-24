import XCTest

/// Walks through the screens and takes pictures for a person to look at.
final class LookTests: KredenzTestCase {
    @MainActor func testLibrary() {
        let app = start(as: "demo")
        open(.library)
        let search = waitFor(app.searchFields.firstMatch)
        search.tap(); search.typeText("a")
        search.typeText(XCUIKeyboardKey.delete.rawValue + "zitron")
        let recipe = waitFor(app.buttons.matching(identifier: "recipe").firstMatch)
        sleep(1); picture("library-search")
        recipe.tap()
        let cook = waitFor(app.buttons["cook"])
        sleep(1); picture("recipe-top")
        app.swipeUp(); sleep(1); picture("recipe-middle")
        app.swipeUp(); sleep(1); picture("recipe-bottom")
        cook.tap(); sleep(1); picture("cooking-1")
        app.swipeLeft(); sleep(1); picture("cooking-2")
    }
}
