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

final class ShoppingLookTests: KredenzTestCase {
    @MainActor func testShopping() {
        let app = start(as: "demo")
        open(.shopping)
        let recalculate = app.buttons["Einkauf neu berechnen"].firstMatch
        if recalculate.waitForExistence(timeout: 4) { picture("shopping-stale"); recalculate.tap() }
        let item = waitFor(app.buttons.matching(identifier: "item").firstMatch)
        sleep(1); picture("shopping")
        let from = app.coordinate(withNormalizedOffset: .init(dx: 0.5, dy: 0.7))
        for (step, distance) in [-330.0, -60, -60, -200].enumerated() {
            from.press(forDuration: 0.05, thenDragTo: from.withOffset(.init(dx: 0, dy: distance)), withVelocity: 300, thenHoldForDuration: 0.4)
            picture("shopping-scroll-\(step)")
        }
        for _ in 0..<3 { app.swipeDown() }
        item.tap(); sleep(1); picture("shopping-ticked")
        item.swipeLeft(); sleep(1); picture("shopping-swipe")
        app.swipeDown()
        let field = waitFor(app.textFields["quick-add"])
        field.tap(); sleep(1); field.typeText("2 kg Kartoffeln"); picture("shopping-typing")
        field.typeText("\n"); sleep(2); picture("shopping-added")
        app.buttons["Liste und Laden"].firstMatch.tap(); sleep(1); picture("shopping-options")
    }
}

final class WeekLookTests: KredenzTestCase {
    @MainActor func testWeek() async throws {
        let confirmed = try await Person("demo").confirmedPlan(), plan = try XCTUnwrap(confirmed, "Run ios/Tools/demo_week.py first.")
        let app = start(as: "demo", ["-plan", plan])
        open(.week)
        let meals = app.buttons.matching(identifier: "meal")
        _ = waitFor(meals.firstMatch)
        sleep(2); picture("week")
        app.swipeUp(); app.swipeUp(); sleep(1); picture("week-bottom")
        app.swipeDown(); app.swipeDown(); app.swipeDown()
        meals.element(boundBy: 0).tap() // Not cooked by CookingTests, which starts with the last meal.
        sleep(2); picture("meal")
        waitFor(app.buttons["record-cooked"]).tap()
        sleep(2); picture("cooked")
        app.swipeUp(); sleep(1); picture("cooked-bottom")
    }
}
