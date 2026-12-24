import Foundation

public enum Language: String, CaseIterable, Sendable, Codable {
    case de, en
    public var locale: Locale { Locale(identifier: self == .de ? "de_DE" : "en_GB") }
}

/// A value for a placeholder. Numbers are written the way the language does.
public enum TextValue: Sendable, Hashable, ExpressibleByStringLiteral, ExpressibleByIntegerLiteral, ExpressibleByStringInterpolation {
    case text(String), number(Double)
    public init(stringLiteral value: String) { self = .text(value) }
    public init(integerLiteral value: Int) { self = .number(Double(value)) }
    public static func count(_ value: String) -> TextValue { .number(Double(value) ?? 0) }
    public static func count(_ value: Int) -> TextValue { .number(Double(value)) }
}
public typealias TextValues = [String: TextValue]

/// The dictionaries of the web app plus the few texts only this app needs (`ios.*.json`).
public enum Texts {
    public static let catalogs: [Language: [String: String]] = Dictionary(uniqueKeysWithValues: Language.allCases.map { language in
        (language, read(language.rawValue).merging(read("ios." + language.rawValue)) { _, own in own })
    })
    static func read(_ name: String) -> [String: String] {
        guard let url = Bundle.module.url(forResource: name, withExtension: "json"),
              let data = try? Data(contentsOf: url), let values = try? JSONDecoder().decode([String: String].self, from: data) else { return [:] }
        return values
    }
    public static func knows(_ key: String) -> Bool { catalogs[.en]![key] != nil }

    public static func text(_ key: String, _ values: TextValues = [:], _ language: Language) -> String {
        let own = catalogs[language]!, fallback = catalogs[.en]!, unknown = own["errors.unknown"] ?? key
        var actual = key
        if case .number(let count)? = values["count"], fallback[key + "_one"] != nil {
            actual += (count * 10_000).rounded() == 10_000 ? "_one" : "_other"
        }
        let template = own[actual] ?? fallback[actual] ?? unknown
        var result = "", rest = template[...]
        while let start = rest.range(of: "{{"), let end = rest.range(of: "}}", range: start.upperBound..<rest.endIndex) {
            result += rest[..<start.lowerBound]
            switch values[String(rest[start.upperBound..<end.lowerBound])] {
            case .text(let value)?: result += value
            case .number(let value)?: result += Format.number(value, language, digits: 4)
            case nil: result += unknown
            }
            rest = rest[end.upperBound...]
        }
        return result + rest
    }
    public static func error(_ error: any Error, _ language: Language) -> String {
        guard let error = error as? APIError else { return text("errors.unknown", language) }
        return text("errors." + error.code, error.values, language)
    }
    static func text(_ key: String, _ language: Language) -> String { text(key, [:], language) }
}
