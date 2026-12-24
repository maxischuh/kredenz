import Foundation

/// Exact arithmetic on the server's decimal strings.
public enum Decimals {
    static func value(_ text: String) -> Decimal { Decimal(string: text, locale: Locale(identifier: "en_US_POSIX")) ?? 0 }
    static func text(_ value: Decimal) -> String { NSDecimalNumber(decimal: value).description(withLocale: Locale(identifier: "en_US_POSIX")) }
    /// Adds or subtracts without rounding; a subtraction never goes below zero.
    public static func combine(_ first: String, _ second: String, subtract: Bool = false) -> String {
        text(max(0, subtract ? value(first) - value(second) : value(first) + value(second)))
    }
    public static func portions(_ meal: Meal) -> String { text(meal.diners.reduce(Decimal(0)) { $0 + value($1.portions ?? "1") }) }
    /// The planned servings, but never more than exist.
    public static func suggested(_ planned: String, available: String) -> String {
        value(planned) > 0 && value(planned) < value(available) ? planned : available
    }
}

public extension Schemas.FoodHistory {
    var isFrozen: Bool { frozenAt != nil && thawedAt == nil }
    /// Whether the person's own deadline has passed. Freezing pauses it.
    func isPast(_ now: Date) -> Bool { !isFrozen && useBy.flatMap(Format.instant).map { $0 <= now } ?? false }
}
public enum Cooking {
    public static func latest(_ first: String, _ second: String) -> String {
        (Format.instant(first) ?? .distantPast) >= (Format.instant(second) ?? .distantPast) ? first : second
    }
    /// The time left when the food was frozen runs on after thawing.
    public static func resumedDeadline(useBy: String, frozenAt: String, thawedAt: Date) -> Date? {
        guard let useBy = Format.instant(useBy), let frozen = Format.instant(frozenAt) else { return nil }
        return thawedAt.addingTimeInterval(useBy.timeIntervalSince(frozen))
    }
    /// The whole minute is what a time field shows, and it never lies in the future.
    public static func currentMinute(_ now: Date = .now) -> Date { Date(timeIntervalSince1970: (now.timeIntervalSince1970 / 60).rounded(.down) * 60) }
}
