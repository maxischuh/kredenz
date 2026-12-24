import Foundation

public enum Format {
    static let utc = TimeZone(identifier: "UTC")!
    static func rounded(_ language: Language) -> FloatingPointFormatStyle<Double> {
        FloatingPointFormatStyle<Double>(locale: language.locale).rounded(rule: .toNearestOrAwayFromZero)
    }
    public static func number(_ value: Double, _ language: Language, digits: Int = 2) -> String {
        value.formatted(rounded(language).precision(.fractionLength(0...digits)))
    }
    public static func number(_ value: String, _ language: Language, digits: Int = 2) -> String { number(Double(value) ?? 0, language, digits: digits) }
    /// A number, a non-breaking space, then the unit without a period.
    public static func with(_ value: String, unit: String) -> String { value + "\u{a0}" + unit }

    /// All digits of a canonical decimal.
    public static func exact(_ value: String, _ language: Language) -> String {
        guard let decimal = Decimal(string: value, locale: Locale(identifier: "en_US_POSIX")) else { return value }
        let digits = value.split(separator: ".").dropFirst().first?.count ?? 0
        return decimal.formatted(Decimal.FormatStyle(locale: language.locale).precision(.fractionLength(digits)))
    }
    /// An amount to buy or use. Scaling a recipe can leave an endless fraction; only the display is shortened.
    public static func amount(_ value: String, unit: String, _ language: Language) -> String {
        guard (value.split(separator: ".").dropFirst().first?.count ?? 0) >= 3 else { return exact(value, language) }
        let number = Double(value) ?? 0
        if unit == "g" || unit == "ml", abs(number) >= 10 { return Format.number(number, language, digits: 0) }
        let whole = value.drop { $0 == "-" }.prefix { $0 != "." }.count
        return number.formatted(rounded(language).precision(.significantDigits(1...max(3, whole))))
    }
    public static func amountText(_ value: String, unit: String, _ language: Language) -> String {
        with(amount(value, unit: unit, language), unit: unit == "count" ? Texts.text("shopping.unit.count", language) : unit)
    }

    // MARK: Entered numbers

    /// The canonical form of a typed number, or nil. Grouping is rejected, because it is ambiguous.
    public static func parse(_ text: String, _ language: Language) -> String? {
        let parts = text.trimmingCharacters(in: .whitespaces).split(separator: language == .de ? "," : ".", omittingEmptySubsequences: false)
        guard (1...2).contains(parts.count), parts.allSatisfy({ !$0.isEmpty && $0.allSatisfy { $0.isASCII && $0.isNumber } }) else { return nil }
        let whole = parts[0].drop { $0 == "0" }
        var fraction = parts.count == 2 ? parts[1] : ""
        while fraction.last == "0" { fraction.removeLast() }
        return (whole.isEmpty ? "0" : String(whole)) + (fraction.isEmpty ? "" : "." + fraction)
    }
    public static func input(_ value: String, _ language: Language) -> String { language == .de ? value.replacing(".", with: ",") : value }
    /// Within the server's limits: at most four fraction digits and fewer than ten billion.
    public static func validQuantity(_ value: String?, positive: Bool = false) -> Bool {
        guard let value, let number = Double(value), number < 1e10, !positive || number > 0 else { return false }
        return (value.split(separator: ".").dropFirst().first?.count ?? 0) <= 4
    }

    // MARK: Days. A day is text such as 2027-01-04 and never moves with a time zone.

    static func calendar(_ zone: TimeZone = utc) -> Calendar {
        var calendar = Calendar(identifier: .iso8601)
        calendar.timeZone = zone
        return calendar
    }
    public static func noon(_ day: String) -> Date { (try? Date(day + "T12:00:00Z", strategy: .iso8601)) ?? .distantPast }
    static func day(_ date: Date, in zone: TimeZone = utc) -> String {
        let parts = calendar(zone).dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
    }
    public static func adding(_ days: Int, to day: String) -> String { self.day(noon(day).addingTimeInterval(Double(days) * 86_400)) }
    public static func days(from: String, to: String) -> Int { Int((noon(to).timeIntervalSince(noon(from)) / 86_400).rounded()) }
    public static func week(_ monday: String) -> [String] { (0..<7).map { adding($0, to: monday) } }
    /// Monday is 0.
    public static func weekday(_ instant: Date, zone: String) -> Int {
        (calendar(TimeZone(identifier: zone) ?? .current).component(.weekday, from: instant) + 5) % 7
    }
    public static func today(_ instant: Date = .now, zone: String) -> String { day(instant, in: TimeZone(identifier: zone) ?? .current) }
    public static func monday(_ instant: Date = .now, zone: String) -> String { adding(-weekday(instant, zone: zone), to: today(instant, zone: zone)) }

    static func style(_ language: Language, _ zone: TimeZone = utc) -> Date.FormatStyle { Date.FormatStyle(locale: language.locale, timeZone: zone) }
    public static func date(_ day: String, _ language: Language) -> String {
        noon(day).formatted(style(language).day().month(.abbreviated).year())
    }
    public static func weekdayName(_ day: String, _ language: Language, wide: Bool = false) -> String {
        noon(day).formatted(style(language).weekday(wide ? .wide : .abbreviated)).trimmingCharacters(in: ["."])
    }
    /// The days of a week from its Monday, such as 4–10 Jan.
    public static func weekRange(_ monday: String, _ language: Language) -> String {
        let last = adding(6, to: monday)
        let end = noon(last).formatted(style(language).day().month(.abbreviated))
        if monday.prefix(7) == last.prefix(7) {
            return Int(monday.suffix(2))!.description + (language == .de ? "." : "") + "–" + end
        }
        return noon(monday).formatted(style(language).day().month(.abbreviated)) + " – " + end
    }

    // MARK: Moments. The server's text is kept as it is; only the display is converted.

    public static func instant(_ value: String) -> Date? {
        if let date = try? Date(value, strategy: .iso8601) { return date }
        return try? Date(value, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
    }
    public static func timestamp(_ value: Date, zone: String, _ language: Language) -> String {
        value.formatted(Date.FormatStyle(date: .abbreviated, time: .shortened, locale: language.locale, timeZone: TimeZone(identifier: zone) ?? .current))
    }
    public static func timestamp(_ value: String, zone: String, _ language: Language) -> String {
        instant(value).map { timestamp($0, zone: zone, language) } ?? value
    }
    public static func iso(_ date: Date) -> String { date.formatted(Date.ISO8601FormatStyle(includingFractionalSeconds: true)) }
}
