import KredenzKit
import SwiftUI

/// Texts and formats in the chosen language. `t("week.recipe")` reads like in the web app.
struct Translator: Equatable {
    var language: Language, zone = "Europe/Berlin"
    func callAsFunction(_ key: String, _ values: TextValues = [:]) -> String { Texts.text(key, values, language) }
    func error(_ error: any Error) -> String { Texts.error(error, language) }
    func count(_ key: String, _ value: Int) -> String { self(key, ["count": .count(value)]) }
    func servings(_ value: String) -> String { self("servings", ["count": .count(value)]) }
    func number(_ value: String, digits: Int = 2) -> String { Format.number(value, language, digits: digits) }
    func amount(_ value: String, _ unit: String) -> String { Format.amountText(value, unit: unit, language) }
    func date(_ day: String) -> String { Format.date(day, language) }
    func weekday(_ day: String, wide: Bool = false) -> String { Format.weekdayName(day, language, wide: wide) }
    func timestamp(_ value: String) -> String { Format.timestamp(value, zone: zone, language) }
    func timestamp(_ value: Date) -> String { Format.timestamp(value, zone: zone, language) }
    func unit(_ unit: String) -> String { unit == "count" ? self("nutrition.unit.count") : unit }
    /// "Breakfast", or the household's own word.
    func slot(_ slot: String) -> String { Choices.slots.contains(slot) ? self("week.slot." + slot) : slot }
}
extension EnvironmentValues { @Entry var t = Translator(language: .en) }
