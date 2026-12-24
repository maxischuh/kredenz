import Foundation

/// An item typed in one line, such as "2 kg potatoes". Without an amount it means one piece.
public struct QuickItem: Hashable, Sendable {
    public var label: String, quantity = "1", unit = "count"

    public init?(_ text: String, _ language: Language) {
        let text = text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        guard !text.isEmpty else { return nil }
        label = String(text.prefix(300))
        let pattern = /(?<number>[0-9]+(?:[.,][0-9]+)?) ?(?<unit>(?:kg|g|ml|l|x|×)(?= ))? (?<label>.+)/.ignoresCase()
        guard let match = text.wholeMatch(of: pattern), let number = Format.parse(String(match.number), language), Format.validQuantity(number, positive: true) else { return }
        quantity = number
        label = String(match.label.prefix(300))
        if let unit = match.unit?.lowercased(), Choices.units.contains(unit) { self.unit = unit }
    }
}
