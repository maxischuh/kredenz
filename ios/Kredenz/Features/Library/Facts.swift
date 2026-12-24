import KredenzKit
import SwiftUI

/// Time, energy and protein density in equal columns, or only the known ones on one line when compact.
struct KeyFacts: View {
    var minutes: Int?
    var nutrition: Nutrition
    var compact = false
    var color = Color.ink
    var quietColor = Color.muted
    @Environment(\.t) private var t
    @Environment(\.dynamicTypeSize) private var size

    private var about: String { nutrition.estimated == true ? "≈ " : "" }
    private var score: String? { nutrition.proteinScoreDisplay.map { Format.exact($0, t.language) } ?? nutrition.proteinScore.map { t.number($0) } }
    private var band: String? { score != nil && nutrition.proteinTagsEnabled != false ? nutrition.proteinBand : nil }
    private var time: String? { minutes.map { t.count("time.short", $0) } }
    private var energy: String? { nutrition.kcal.map { about + Format.with(t.number($0, digits: 0), unit: "kcal") } }

    var body: some View {
        if compact {
            Flow(spacing: 7) {
                if let time { Text(time).accessibilityLabel(t("facts.time") + " " + time) }
                if let energy { Text((time == nil ? "" : "·  ") + energy).accessibilityLabel(t("nutrition.kcal") + " " + energy) }
                if let score { Text(t("nutrition.protein_g") + " " + about + score).modifier(Band(band: band)).accessibilityLabel(spoken) }
            }
            .font(.interface(14, .medium)).foregroundStyle(quietColor)
        } else {
            let layout = size.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 12)) : AnyLayout(HStackLayout(alignment: .top, spacing: 8))
            layout {
                fact(time, t("facts.time"))
                fact(energy, t("nutrition.kcal"))
                VStack(spacing: 3) {
                    Text(score.map { about + $0 } ?? "–").font(.interface(18, .semibold)).modifier(Band(band: band))
                    Text(t("facts.protein")).font(.quiet(17)).foregroundStyle(quietColor)
                }
                .frame(maxWidth: .infinity).accessibilityElement().accessibilityLabel(spoken)
            }
            .foregroundStyle(color)
        }
    }
    private var spoken: String { [t("facts.protein"), score ?? t("values.unknown"), band.map { t("nutrition.band." + $0) }].compactMap(\.self).joined(separator: " ") }
    private func fact(_ value: String?, _ label: String) -> some View {
        VStack(spacing: 3) { Text(value ?? "–").font(.interface(18, .semibold)); Text(label).font(.quiet(17)).foregroundStyle(quietColor) }
            .frame(maxWidth: .infinity).accessibilityElement().accessibilityLabel(label + " " + (value ?? t("values.unknown")))
    }
}
/// A score wears its band color as a capsule. The colors carry meaning and are the same in both appearances.
struct Band: ViewModifier {
    var band: String?
    func body(content: Content) -> some View {
        if let band {
            let (fill, text): (UInt32, UInt32) = switch band {
            case "very_high": (0x214638, 0xfef2f2)
            case "high": (0xe0efbd, 0x435b12)
            case "moderate": (0xffd08a, 0x5c3806)
            case "low": (0xfbcdc7, 0x8a1c1c)
            default: (0xfff4bf, 0x5e4d07)
            }
            content.padding(.horizontal, 9).padding(.vertical, 1).background(Color(hex: fill), in: .capsule).foregroundStyle(Color(hex: text))
        } else { content }
    }
}
extension Color {
    init(hex: UInt32) { self.init(red: Double(hex >> 16 & 0xff) / 255, green: Double(hex >> 8 & 0xff) / 255, blue: Double(hex & 0xff) / 255) }
}

/// Type, cuisine and the source's own words, in the style of a magazine's kicker.
struct Tags: View {
    var recipe: any RecipeFacts, centered = false
    @Environment(\.t) private var t
    var body: some View {
        let own = recipe.dishTypes.map { t("dish." + $0) } + (recipe.cuisine.map { [t("cuisine." + $0)] } ?? [])
        // The source may name the same type or cuisine again.
        let words = own + recipe.tags.filter { tag in !own.contains { $0.lowercased() == tag.lowercased() } } + (recipe.manualTags ?? []).map { t("nutrition.manual." + $0) }
        if !words.isEmpty { Text(words.joined(separator: " · ")).kicker().lineSpacing(3).multilineTextAlignment(centered ? .center : .leading) }
    }
}

struct NutritionSummary: View {
    var value: Nutrition
    @Environment(\.t) private var t
    var body: some View {
        if value.status == "unknown" { Text(t("nutrition.unknown")).quiet() }
        else {
            VStack(alignment: .leading, spacing: 10) {
                Text(t(value.basis?.hasSuffix("_intake") == true ? "nutrition.intake" : value.basis == "source_serving" ? "nutrition.sourceServing" : "nutrition.perServing")).kicker()
                VStack(spacing: 0) {
                    row("nutrition.kcal", value.kcal, "kcal"); row("nutrition.protein_g", value.proteinG, "g"); row("nutrition.fibre_g", value.fibreG, "g")
                    row("nutrition.carbs_g", value.carbsG, "g"); row("nutrition.fat_g", value.fatG, "g")
                }
                if let score = value.proteinScoreDisplay.map({ Format.exact($0, t.language) }) ?? value.proteinScore.map({ t.number($0) }) {
                    scored("nutrition.proteinScore", score, value.proteinTagsEnabled == false ? nil : value.proteinBand, "nutrition.band.")
                }
                if let score = value.fibreScoreDisplay.map({ Format.exact($0, t.language) }) ?? value.fibreScore.map({ t.number($0) }) {
                    scored("nutrition.fibreScore", score, value.fibreTagsEnabled == false ? nil : value.fibreBand, "nutrition.fibreBand.")
                }
                if value.proteinRoundingCrossesThreshold == true, let score = value.proteinScore { Notice(t("nutrition.roundingNote", ["score": .text(Format.exact(score, t.language))])) }
                if value.status == "needs_review" { Notice(t("nutrition.review")) }
                Text(t(value.estimated == true ? "nutrition.estimated" : value.source == "calculated" ? "nutrition.sourceCalculated" : value.source == "mixed" ? "nutrition.sourceMixed" : value.source == "planned_intake" ? "nutrition.sourcePlanned" : "nutrition.sourceMela")).quiet(16)
            }
        }
    }
    private func row(_ key: String, _ amount: String?, _ unit: String) -> some View {
        VStack(spacing: 0) {
            HStack { Text(t(key)); Spacer(); Text(amount.map { Format.with(t.number($0, digits: value.estimated == true ? 0 : 2), unit: unit) } ?? t("values.unknown")).font(.interface(17, .semibold)) }.padding(.vertical, 9)
            Hairline()
        }
        .accessibilityElement(children: .combine)
    }
    private func scored(_ key: String, _ score: String, _ band: String?, _ bands: String) -> some View {
        Text(t(key, ["score": .text(score)]) + (band.map { " · " + t(bands + $0) } ?? "")).font(.interface(15, .semibold)).modifier(Band(band: band))
    }
}
