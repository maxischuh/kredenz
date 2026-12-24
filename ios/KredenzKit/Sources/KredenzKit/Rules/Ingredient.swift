import Foundation

/// A source ingredient line split for display only. Nutrition and shopping use the reviewed mappings instead.
/// The same rules as `frontend/src/features/library/ingredient.ts`; both read `tests/fixtures/shared/ingredient.json`.
public struct Ingredient: Hashable, Sendable {
    public var prefix: String, values: [Double], amount: String, unit: String, rest: String

    private static let fractions: [Character: Double] = ["½": 1/2, "⅓": 1/3, "⅔": 2/3, "¼": 1/4, "¾": 3/4, "⅛": 1/8, "⅜": 3/8, "⅝": 5/8, "⅞": 7/8, "⅕": 1/5]
    private static let units = [
        "kg", "g", "mg", "ml", "cl", "dl", "l", "liter", "litre", "gramm", "el", "tl", "esslöffel", "teelöffel", #"msp\.?"#, "messerspitzen?", "prisen?", "bund", #"bd\.?"#,
        "stück", #"stk\.?"#, "dosen?", "glas", "gläser", "packung(?:en)?", #"pck\.?"#, #"pkg\.?"#, "päckchen", "becher", "tassen?", "zehen?", "scheiben?", "zweige?", "stangen?",
        "handvoll", "hände voll", "würfel", "beutel", "tüten?", "blatt", "blätter", "kopf", "köpfe", "cm", "tropfen", "spritzer", "schuss", "flaschen?", "knollen?", "stiele?", "kugeln?", "rollen?",
        #"tsp\.?"#, #"tbsp\.?"#, "teaspoons?", "tablespoons?", "cups?", #"oz\.?"#, "ounces?", #"lbs?\.?"#, "pounds?", "cans?", "jars?", "cloves?", "pinch(?:es)?", "bunch(?:es)?", "slices?",
        "sprigs?", "sticks?", "packages?", "handfuls?", "dash(?:es)?", "pieces?", "stalks?", "heads?", "quarts?", "pints?",
    ].joined(separator: "|")
    private static let pattern: NSRegularExpression = {
        let glyphs = String(fractions.keys)
        let number = #"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?(?:\s*[\#(glyphs)])?|[\#(glyphs)])"#
        return try! NSRegularExpression(pattern: #"^\s*((?:ca\.?|circa|etwa|about|approx\.?)\s+)?(\#(number))(?:(\s*(?:-|–|bis|to)\s*)(\#(number))(?![\d]))?(?:\s*(\#(units))(?=[\s,;(]|$)|(?=\s))\s*(.*)$"#, options: .caseInsensitive)
    }()

    private static func numeric(_ text: String, _ unit: String) -> Double? {
        if let glyph = text.first(where: { fractions[$0] != nil }) {
            let whole = text.filter { $0 != glyph }.trimmingCharacters(in: .whitespaces)
            return (whole.isEmpty ? 0 : numeric(whole, unit) ?? 0) + fractions[glyph]!
        }
        let parts = text.split(whereSeparator: \.isWhitespace)
        guard let last = parts.last else { return nil }
        if last.contains("/") {
            let pair = last.split(separator: "/").compactMap { Double($0) }
            guard pair.count == 2, pair[1] != 0 else { return nil }
            return (parts.count > 1 ? Double(parts[0]) ?? 0 : 0) + pair[0] / pair[1]
        }
        // "1.000 g" and "1,500 g" are thousands; "0,125 l" and "1.125 kg" are decimals.
        if last.wholeMatch(of: /[1-9]\d{0,2}[.,]\d{3}/) != nil, !["kg", "l", "liter", "litre"].contains(unit.lowercased()) {
            return Double(last.filter(\.isNumber))
        }
        return Double(last.replacing(",", with: "."))
    }

    /// Nil when the line does not start with a clear quantity; such lines are shown unchanged.
    public init?(_ line: String) {
        guard let match = Self.pattern.firstMatch(in: line, range: NSRange(line.startIndex..., in: line)) else { return nil }
        let part = (0...6).map { Range(match.range(at: $0), in: line).map { String(line[$0]) } ?? "" }
        guard !part[6].isEmpty || !part[5].isEmpty else { return nil }
        let numbers = [part[2], part[4]].filter { !$0.isEmpty }.map { Self.numeric($0, part[5]) }
        guard !numbers.contains(nil) else { return nil }
        prefix = part[1].trimmingCharacters(in: .whitespaces)
        values = numbers.compactMap(\.self)
        amount = part[2] + part[3] + part[4]
        unit = part[5]
        rest = part[6]
    }

    private static func scaled(_ value: Double, _ unit: String, _ language: Language) -> String {
        let unit = unit.lowercased()
        if ["g", "gramm", "mg", "ml"].contains(unit) { return Format.number(value, language, digits: value >= 10 ? 0 : 1) }
        if !["kg", "l", "liter", "litre", "cl", "dl", "cm"].contains(unit) {
            let whole = (value + 0.02).rounded(.down), part = value - whole
            if let glyph = "¼⅓½⅔¾".first(where: { abs(fractions[$0]! - part) < 0.02 }) {
                return whole > 0 ? Format.number(whole, language) + " \(glyph)" : String(glyph)
            }
        }
        return Format.number(value, language)
    }
    /// The highlighted quantity with its unit. At factor 1 it keeps the wording of the source.
    public func quantity(_ factor: Double, _ language: Language) -> String {
        let text = factor == 1 ? amount : values.map { Self.scaled($0 * factor, unit, language) }.joined(separator: "–")
        return [prefix, text, unit].filter { !$0.isEmpty }.joined(separator: " ")
    }
}

/// Times and temperatures inside a step.
public enum StepFacts {
    public struct Part: Hashable, Sendable {
        public var text: String, highlighted: Bool
        /// Seconds for a timer; of a range the shorter time, because that is when one should look.
        public var seconds: Int?
    }
    private static let pattern = try! NSRegularExpression(pattern: #"(\d+(?:[.,]\d+)?)(?:\s*(?:-|–|bis|to)\s*\d+(?:[.,]\d+)?)?\s*(sekunden?|sek\.|minuten?|min\.|min\b|stunden?|std\.|seconds?|minutes?|mins?\b|hours?|°\s?[CF]?|grad)(?![\p{L}])"#, options: .caseInsensitive)

    public static func split(_ text: String) -> [Part] {
        var parts: [Part] = [], position = text.startIndex
        for match in pattern.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
            guard let range = Range(match.range, in: text), let number = Range(match.range(at: 1), in: text), let word = Range(match.range(at: 2), in: text) else { continue }
            if position < range.lowerBound { parts.append(Part(text: String(text[position..<range.lowerBound]), highlighted: false)) }
            let unit = text[word].lowercased(), value = Double(text[number].replacing(",", with: ".")) ?? 0
            let factor: Double? = unit.hasPrefix("sek") || unit.hasPrefix("sec") ? 1 : unit.hasPrefix("min") ? 60 : unit.hasPrefix("st") || unit.hasPrefix("h") ? 3600 : nil
            parts.append(Part(text: String(text[range]), highlighted: true, seconds: factor.map { Int($0 * value) }.flatMap { $0 > 0 ? $0 : nil }))
            position = range.upperBound
        }
        if position < text.endIndex { parts.append(Part(text: String(text[position...]), highlighted: false)) }
        return parts
    }
}
