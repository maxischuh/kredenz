import KredenzKit
import SwiftUI

/// One step per page, large enough to read at arm's length. The screen stays on.
struct CookingView: View {
    var title: String, ingredients: [Schemas.LineGroup], instructions: [Schemas.LineGroup], factor: Double
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var step = 0
    @State private var showsIngredients = false
    @State private var done: Set<String> = []

    private var steps: [(group: String?, text: String)] { instructions.flatMap { group in group.lines.map { (group.title, $0) } } }

    var body: some View {
        let steps = steps
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                IconButton(.no, t("actions.close"), size: 18) { dismiss() }
                Text(title).font(.headline(20)).lineLimit(1).frame(maxWidth: .infinity)
                Color.clear.frame(width: 44, height: 44)
            }
            .padding(.horizontal, 10)
            ProgressView(value: Double(step + 1), total: Double(max(1, steps.count))).tint(.accentOrange).padding(.horizontal, .pagePadding).accessibilityHidden(true)
            TabView(selection: $step) {
                ForEach(Array(steps.enumerated()), id: \.offset) { index, step in
                    ScrollView {
                        VStack(alignment: .leading, spacing: 16) {
                            Text(t("ios.cook.step", ["number": .count(index + 1), "total": .count(steps.count)])).kicker()
                            if let group = step.group { Text(group).font(.section) }
                            StepText(step.text, title: title, size: 30).dynamicTypeSize(...DynamicTypeSize.accessibility2)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading).padding(.pagePadding).padding(.top, 14)
                    }
                    .scrollBounceBehavior(.basedOnSize).tag(index)
                }
            }
            .tabViewStyle(.page(indexDisplayMode: .never)).sensoryFeedback(.selection, trigger: step)
            TimerStrip().padding(.bottom, 8)
            HStack(spacing: 12) {
                Button { move(-1) } label: { IconView(.back, size: 22).frame(width: 56, height: 56).background(Color.soft, in: .circle) }
                    .foregroundStyle(Color.highlight).disabled(step == 0).opacity(step == 0 ? 0.35 : 1).accessibilityLabel(t("ios.cook.back"))
                Button(t("ios.cook.ingredients")) { showsIngredients = true }.buttonStyle(.quietWide)
                Button { if step + 1 < steps.count { move(1) } else { dismiss() } } label: { IconView(step + 1 < steps.count ? .next : .check, size: 22).frame(width: 56, height: 56).background(Color.action, in: .circle) }
                    .foregroundStyle(Color.ink).accessibilityLabel(t(step + 1 < steps.count ? "ios.cook.next" : "ios.cook.done"))
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 10)
        }
        .foregroundStyle(Color.ink).font(.interface()).background(Color.page)
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
        .sheet(isPresented: $showsIngredients) {
            SheetPage(t("library.ingredients")) { IngredientList(groups: ingredients, factor: factor, done: $done) }.presentationDetents([.medium, .large])
        }
    }
    private func move(_ by: Int) { withAnimation { step += by } }
}
