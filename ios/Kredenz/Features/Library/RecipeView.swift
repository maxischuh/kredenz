import KredenzKit
import SwiftUI

/// A recipe opens like a feature: edge-to-edge picture, kicker, centered headline, standfirst, facts.
struct RecipeView: View {
    var id: String
    @Environment(Household.self) private var household
    @Environment(Timers.self) private var timers
    @Environment(\.t) private var t
    @State private var reader = Reader<RecipeDetail>()
    @State private var portions: Double?
    @State private var cooking = false
    @State private var editing: Editor?
    private enum Editor: String, Identifiable { case type, servings; var id: String { rawValue } }
    private struct Key: Hashable { var id: String, version: Int, epoch: Int }

    var body: some View {
        ScrollView {
            if let recipe = reader.value { content(recipe) }
            else if let error = reader.error { VStack(spacing: 16) { ErrorText(error); Button(t("actions.retry")) { household.changed() }.buttonStyle(.quiet) }.padding(.pagePadding).padding(.top, 120) }
            else { Loading(text: t("library.loadingDetail")).padding(.top, 160) }
        }
        .ignoresSafeArea(edges: .top).background(Color.page)
        .toolbar(.hidden, for: .tabBar)
        .safeAreaInset(edge: .bottom) { bottom }
        .toolbar { ToolbarItem(placement: .principal) { Text(verbatim: "").accessibilityHidden(true) } }
        .task(id: Key(id: id, version: household.version, epoch: household.connection.epoch)) { await reader.load("/recipes/" + id, from: household) }
        .fullScreenCover(isPresented: $cooking) { if let recipe = reader.value { CookingView(title: recipe.title, ingredients: recipe.ingredients, instructions: recipe.instructions, factor: factor(recipe)) } }
        .sheet(item: $editing) { editor in
            if let recipe = reader.value {
                switch editor {
                case .type: TypeEditor(recipe: recipe)
                case .servings: ServingsEditor(recipe: recipe)
                }
            }
        }
    }
    private func factor(_ recipe: RecipeDetail) -> Double {
        guard let base = recipe.servings.flatMap(Double.init), base > 0, let portions else { return 1 }
        return portions / base
    }
    @ViewBuilder private var bottom: some View {
        if let recipe = reader.value, !recipe.instructions.isEmpty || !timers.running.isEmpty {
            VStack(spacing: 8) {
                TimerStrip()
                if !recipe.instructions.isEmpty {
                    Button { cooking = true } label: { HStack(spacing: 9) { IconView(.bowl, size: 21); Text(t("ios.cook.start")) } }.buttonStyle(FloatingButton()).accessibilityIdentifier("cook")
                }
            }
            .padding(.bottom, 6)
        }
    }

    @ViewBuilder private func content(_ recipe: RecipeDetail) -> some View {
        VStack(alignment: .leading, spacing: 20) {
            if let photo = recipe.media.first {
                Photo(photo.url, pixels: Photo.large, label: t("library.photo", ["title": .text(recipe.title)])).containerRelativeFrame(.vertical) { height, _ in min(height * 0.56, 520) }
            } else { Color.clear.frame(height: 100) }
            VStack(alignment: .leading, spacing: 20) {
                VStack(spacing: 13) {
                    Tags(recipe: recipe, centered: true)
                    Text(recipe.title.uppercased()).font(.display(38)).lineSpacing(-2).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
                    if let text = recipe.description, !text.isEmpty { Text(text).quiet(19).multilineTextAlignment(.center) }
                }
                .frame(maxWidth: .infinity)
                KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition)
                WishButton(recipe: recipe)
                if let minutes = recipe.activeMin { Text(t("library.activeTime", ["time": .text(t.count("time.minutes", minutes))])).quiet().frame(maxWidth: .infinity) }
                notices(recipe)
                RecipeContent(ingredients: recipe.ingredients, instructions: recipe.instructions, servings: recipe.servings.flatMap(Double.init), portions: $portions, title: recipe.title)
                if let notes = recipe.notes, !notes.isEmpty { SectionTitle(t("library.notes")); Text(notes).font(.quiet(19)) }
                SectionTitle(t("recipe.nutrition"))
                NutritionSummary(value: recipe.nutrition)
                details(recipe)
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 30)
        }
    }
    @ViewBuilder private func notices(_ recipe: RecipeDetail) -> some View {
        if recipe.servings == nil { Notice(t("library.unknownServings")) }
        ForEach(Array(recipe.warnings.enumerated()), id: \.offset) { Notice(t("errors." + $1)) }
        if recipe.needsReview { Notice(t("library.overrideReview")) }
        if recipe.servingsEstimated == true { Notice(t("dish.servingsEstimated")) }
        if !recipe.questions.isEmpty { Notice { Text(t("dish.questions")); ForEach(recipe.questions, id: \.self) { Text("– " + $0) } } }
    }
    private func details(_ recipe: RecipeDetail) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Hairline(color: .rule)
            edit(t("dish.use"), value: (recipe.dishTypes.map { t("dish." + $0) } + (recipe.cuisine.map { [t("cuisine." + $0)] } ?? []) + (recipe.treat ? [t("dish.treat")] : [])).joined(separator: " · ")) { editing = .type }
            edit(t("library.servings"), value: recipe.servings.map(t.servings) ?? t("library.unknownServings")) { editing = .servings }
            VStack(alignment: .leading, spacing: 8) {
                Text(t("library.source")).font(.interface(17, .medium))
                if let title = recipe.sourceTitle { Text(t("library.sourceTitle", ["title": .text(title)])).quiet() }
                Text(t("library.sourceYield", ["yield": .text(recipe.sourceYield ?? t("values.unknown"))])).quiet()
                if let url = recipe.sourceUrl.flatMap(URL.init), ["http", "https"].contains(url.scheme) { Link(recipe.sourceLabel?.isEmpty == false ? recipe.sourceLabel! : url.host() ?? url.absoluteString, destination: url).font(.interface(16, .medium)).foregroundStyle(Color.highlight) }
                else { Text(recipe.sourceLabel ?? t("library.noSource")).quiet() }
                if let raw = recipe.nutritionRaw { Text(raw).quiet(16) }
            }
            .padding(.vertical, 14)
        }
    }
    private func edit(_ label: String, value: String, action: @escaping () -> Void) -> some View {
        VStack(spacing: 0) {
            Button(action: action) {
                HStack { VStack(alignment: .leading, spacing: 3) { Text(label).font(.interface(17, .medium)); Text(value).quiet() }; Spacer(); IconView(.next, size: 17).foregroundStyle(Color.highlight) }.padding(.vertical, 12)
            }
            .buttonStyle(.row).multilineTextAlignment(.leading)
            Hairline()
        }
    }
}
/// The one button that floats over a page, in the system's glass.
struct FloatingButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.interface(17, .semibold)).foregroundStyle(Color.ink).padding(.horizontal, 26).frame(minHeight: 52)
            .glassEffect(.regular.tint(Color.action.opacity(0.85)).interactive(), in: .capsule).opacity(configuration.isPressed ? 0.7 : 1)
    }
}

/// What a recipe is used for. Saving turns a suggestion into a decision that imports never replace.
private struct TypeEditor: View {
    var recipe: RecipeDetail
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var types: [String]
    @State private var treat: Bool
    /// Nil until somebody chooses, so saving the type leaves a suggested cuisine a suggestion.
    @State private var cuisine: String?
    @State private var work = Work()
    init(recipe: RecipeDetail) { self.recipe = recipe; _types = State(initialValue: recipe.dishTypes); _treat = State(initialValue: recipe.treat) }
    var body: some View {
        SheetPage(t("dish.use")) {
            if recipe.typeOrigin != "user" { Text(t(recipe.typeOrigin == "agent" ? "dish.agentHint" : "dish.suggestedHint")).quiet() }
            VStack(spacing: 0) {
                ForEach(Choices.dishTypes, id: \.self) { type in
                    Toggle(t("dish." + type), isOn: Binding { types.contains(type) } set: { if $0 { types.append(type) } else { types.removeAll { $0 == type } } }).toggleStyle(TickToggle())
                }
            }
            ChoiceBox(label: t("cuisine.label"), value: Binding { cuisine ?? recipe.cuisine ?? "none" } set: { cuisine = $0 }, options: [("none", t("cuisine.none"))] + Choices.cuisines.map { ($0, t("cuisine." + $0)) })
            Toggle(t("dish.treatHint"), isOn: $treat).toggleStyle(TickToggle())
            ErrorText(work.error)
            Button(t("dish.save")) {
                work.run {
                    let _: Schemas.FactsView = try await household.api.send("PUT", household.root + "/recipes/\(recipe.id)/facts", Schemas.FactsBody(expectedRevision: recipe.factsRevision, dishTypes: types, treat: treat, cuisine: cuisine))
                } then: { household.changed(); dismiss() }
            }
            .buttonStyle(.mainWide).disabled(work.busy || types.isEmpty)
        }
    }
}
private struct ServingsEditor: View {
    var recipe: RecipeDetail
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var servings: String?
    @State private var work = Work()
    init(recipe: RecipeDetail) { self.recipe = recipe; _servings = State(initialValue: recipe.servings) }
    var body: some View {
        SheetPage(t("library.editYield")) {
            QuantityBox(label: t("library.servings"), value: $servings, positive: true)
            ErrorText(work.error)
            Button(t("library.saveServings")) {
                guard let servings else { return }
                work.run { let _: RecipeDetail = try await household.api.send("PATCH", household.root + "/recipes/" + recipe.id, Schemas.RecipePatch(expectedRevision: recipe.revision, overrides: .init(servings: servings))) }
                    then: { household.changed(); dismiss() }
            }
            .buttonStyle(.mainWide).disabled(work.busy || servings == nil)
        }
        .presentationDetents([.medium])
    }
}
