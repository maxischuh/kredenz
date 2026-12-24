import KredenzKit
import SwiftUI

/// Ingredients and steps. Lines can be ticked off and quantities converted; nothing of that is saved.
struct RecipeContent: View {
    var ingredients: [Schemas.LineGroup], instructions: [Schemas.LineGroup], servings: Double?
    @Binding var portions: Double?
    var title: String
    @Environment(\.t) private var t
    @State private var done: Set<String> = []

    var body: some View {
        let target = portions ?? servings, factor = servings.flatMap { base in base > 0 ? target.map { $0 / base } : nil } ?? 1
        VStack(alignment: .leading, spacing: 20) {
            VStack(alignment: .leading, spacing: 12) {
                Hairline(color: .rule)
                HStack(alignment: .center) {
                    SectionTitle(t("library.ingredients"))
                    Spacer()
                    if let target, servings ?? 0 > 0 { PortionStepper(value: target) { portions = $0 } }
                }
                if factor != 1, let servings {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(t("recipe.converted", ["count": .number(servings)])).quiet()
                        Button(t("recipe.reset")) { portions = nil }.font(.interface(15, .semibold)).foregroundStyle(Color.highlight)
                    }
                }
                if ingredients.isEmpty { Text(t("library.noIngredients")).quiet() }
                IngredientList(groups: ingredients, factor: factor, done: $done)
            }
            VStack(alignment: .leading, spacing: 12) {
                Hairline(color: .rule)
                SectionTitle(t("library.instructions"))
                if instructions.isEmpty { Text(t("library.noInstructions")).quiet() }
                ForEach(Array(instructions.enumerated()), id: \.offset) { index, group in
                    if let title = group.title { Text(title).font(.interface(17, .semibold)).padding(.top, 6) }
                    ForEach(Array(group.lines.enumerated()), id: \.offset) { position, line in
                        step(position + 1, line, key: "s\(index)-\(position)")
                    }
                }
            }
        }
    }
    private func step(_ number: Int, _ line: String, key: String) -> some View {
        let checked = done.contains(key)
        return HStack(alignment: .firstTextBaseline, spacing: 14) {
            Text(String(number)).font(.headline(26)).foregroundStyle(Color.highlight).frame(minWidth: 22, alignment: .leading).accessibilityHidden(true)
            StepText(line, title: title).frame(maxWidth: .infinity, alignment: .leading)
            Button { done.formSymmetricDifference([key]) } label: { Tick(checked: checked).frame(width: 44, height: 44) }
                .buttonStyle(.plain).padding(.trailing, -9).alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + 7 }
                .accessibilityLabel(t("ios.cook.step", ["number": .count(number), "total": .count(instructions.reduce(0) { $0 + $1.lines.count })])).accessibilityAddTraits(checked ? .isSelected : [])
        }
        .opacity(checked ? 0.45 : 1).padding(.vertical, 5).sensoryFeedback(.selection, trigger: checked)
    }
}

/// The quantity stands out in its own column, the ingredient beside it.
struct IngredientList: View {
    var groups: [Schemas.LineGroup], factor: Double
    @Binding var done: Set<String>
    @Environment(\.t) private var t
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(groups.enumerated()), id: \.offset) { index, group in
                if let title = group.title { Text(title).font(.interface(17, .semibold)).padding(.top, 14).padding(.bottom, 6) }
                ForEach(Array(group.lines.enumerated()), id: \.offset) { position, line in
                    let key = "i\(index)-\(position)", checked = done.contains(key)
                    Button { done.formSymmetricDifference([key]) } label: { row(line, checked).contentShape(.rect) }
                        .buttonStyle(.plain).sensoryFeedback(.selection, trigger: checked).accessibilityAddTraits(checked ? .isSelected : [])
                    Hairline()
                }
            }
        }
    }
    private func row(_ line: String, _ checked: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            if let value = Ingredient(line) {
                Text(value.quantity(factor, t.language)).font(.interface(17, .semibold)).foregroundStyle(Color.highlight).frame(minWidth: 82, alignment: .leading)
                Text(value.rest).frame(maxWidth: .infinity, alignment: .leading)
            } else { Text(line).frame(maxWidth: .infinity, alignment: .leading) }
            Tick(checked: checked).alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + 6 }
        }
        .multilineTextAlignment(.leading).opacity(checked ? 0.45 : 1).padding(.vertical, 10)
    }
}

struct PortionStepper: View {
    var value: Double, change: (Double) -> Void
    @Environment(\.t) private var t
    var body: some View {
        HStack(spacing: 0) {
            IconButton(.minus, t("recipe.fewer"), size: 17) { change(max(1, value.rounded(.up) - 1)) }.disabled(value <= 1)
            Text(t("servings", ["count": .number(value)])).font(.interface(15, .semibold)).monospacedDigit().contentTransition(.numericText())
            IconButton(.plus, t("recipe.more"), size: 17) { change(value.rounded(.down) + 1) }.disabled(value >= 99)
        }
        .background(Color.soft, in: .capsule).sensoryFeedback(.selection, trigger: value)
        .accessibilityElement(children: .contain).accessibilityLabel(t("recipe.portions"))
    }
}

/// A step with times and temperatures in bold. Tapping a time starts a timer.
struct StepText: View {
    var text: String, title: String, size: CGFloat
    @Environment(Timers.self) private var timers
    @Environment(\.t) private var t
    init(_ text: String, title: String, size: CGFloat = 21) { self.text = text; self.title = title; self.size = size }
    var body: some View {
        Text(styled).font(.reading(size)).lineSpacing(size * 0.16)
            .environment(\.openURL, OpenURLAction { url in
                guard url.scheme == "timer", let seconds = url.host().flatMap(Int.init) else { return .systemAction }
                timers.start(seconds: seconds, label: title, text: t("ios.timer.ends", ["label": .text(title)]))
                return .handled
            })
    }
    private var styled: AttributedString {
        StepFacts.split(text).reduce(into: AttributedString()) { result, part in
            var piece = AttributedString(part.text)
            if part.highlighted { piece.font = .reading(size, bold: true) }
            if let seconds = part.seconds {
                piece.link = URL(string: "timer://\(seconds)")
                piece.foregroundColor = .highlight
                piece.underlineStyle = .single
            }
            result += piece
        }
    }
}
