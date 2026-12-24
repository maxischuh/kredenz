import KredenzKit
import SwiftUI

/// One planned meal: who eats it, what has happened so far, and its recipe in the planned amount.
struct MealPage: View {
    var id: String, data: WeekData, editor: PlanEditor, zoom: Namespace.ID, edit: (Meal) -> Void
    @Environment(Household.self) private var household
    @Environment(Timers.self) private var timers
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var portions: Double?
    @State private var cooking = false

    var body: some View {
        let meal = editor.plan?.meals.first { $0.id == id }
        ScrollView { if let meal, let plan = editor.plan { content(meal, plan) } }
            .ignoresSafeArea(edges: .top).background(Color.page).toolbar(.hidden, for: .tabBar)
            .safeAreaInset(edge: .bottom) { bottom(data.recipe(meal?.recipeVersionId)) }
            .toolbar {
                if let meal, let plan = editor.plan, plan.state != "superseded" {
                    ToolbarItem(placement: .topBarTrailing) {
                        Menu { MealActions(meal: meal, plan: plan, editor: editor, edit: { edit(meal) }, removed: { dismiss() }) } label: { IconView(.sliders, size: 20) }.accessibilityLabel(t("week.editMeal")).accessibilityIdentifier("meal-menu")
                    }
                }
            }
            .navigationTransition(.zoom(sourceID: id, in: zoom))
            // Changing a confirmed plan makes a new draft with other meals.
            .onChange(of: meal == nil) { if meal == nil { dismiss() } }
            .fullScreenCover(isPresented: $cooking) {
                if let meal, let recipe = data.recipe(meal.recipeVersionId) { CookingView(title: recipe.title, ingredients: recipe.ingredients, instructions: recipe.instructions, factor: factor(recipe, meal)) }
            }
    }
    private func planned(_ meal: Meal) -> Double? { editor.plan?.productions.first { $0.productionId == meal.productionId }.flatMap { Double($0.servings) } }
    private func factor(_ recipe: RecipeDetail, _ meal: Meal) -> Double {
        guard let base = recipe.servings.flatMap(Double.init), base > 0, let target = portions ?? planned(meal), target > 0 else { return 1 }
        return target / base
    }
    @ViewBuilder private func bottom(_ recipe: RecipeDetail?) -> some View {
        if recipe?.instructions.isEmpty == false || !timers.running.isEmpty {
            VStack(spacing: 8) {
                TimerStrip()
                if recipe?.instructions.isEmpty == false { Button { cooking = true } label: { HStack(spacing: 9) { IconView(.bowl, size: 21); Text(t("ios.cook.start")) } }.buttonStyle(FloatingButton()).accessibilityIdentifier("cook") }
            }
            .padding(.bottom, 6)
        }
    }
    private func content(_ meal: Meal, _ plan: Plan) -> some View {
        let recipe = data.recipe(meal.recipeVersionId)
        return VStack(alignment: .leading, spacing: 20) {
            if let url = recipe?.media.first?.url ?? recipe?.thumbnailUrl { Photo(url, pixels: Photo.large, label: t("library.photo", ["title": .text(meal.title)])).containerRelativeFrame(.vertical) { height, _ in min(height * 0.42, 400) } }
            else { Color.clear.frame(height: 100) }
            VStack(alignment: .leading, spacing: 20) {
                VStack(spacing: 13) {
                    Text([t.weekday(meal.localDate, wide: true), t.slot(meal.slot), t.servings(Decimals.portions(meal))].joined(separator: " · ")).kicker().multilineTextAlignment(.center)
                    Text(meal.title.uppercased()).font(.display(34)).lineSpacing(-2).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
                    if meal.locked { HStack(spacing: 6) { IconView(.lock, size: 15); Text(t("week.locked")) }.quiet() }
                }
                .frame(maxWidth: .infinity)
                if let error = editor.error { ErrorText(error) }
                diners(meal)
                if plan.state == "confirmed", let foods = data.foods(household), let outcome = data.outcomes(household)?.first(where: { $0.eventId == meal.eventId }) {
                    MealLog(plan: plan.id, meal: meal, batch: data.batches(household).first { $0.id == meal.productionId }, foods: foods, outcome: outcome)
                }
                if let recipe {
                    KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition)
                    RecipeContent(ingredients: recipe.ingredients, instructions: recipe.instructions, servings: recipe.servings.flatMap(Double.init), portions: Binding { portions ?? planned(meal) } set: { portions = $0 ?? recipe.servings.flatMap(Double.init) }, title: recipe.title)
                    if let notes = recipe.notes, !notes.isEmpty { SectionTitle(t("library.notes")); Text(notes).font(.quiet(19)) }
                } else if meal.recipeVersionId != nil {
                    if let error = data.recipes.visibleError { ErrorText(error) } else if data.recipes.loading { Loading(text: t("library.loadingDetail")) }
                }
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 30)
        }
    }
    private func diners(_ meal: Meal) -> some View {
        Flow(spacing: 14) {
            ForEach(Array(meal.diners.enumerated()), id: \.offset) { _, diner in
                HStack(spacing: 8) {
                    if let member = data.members.value?.first(where: { $0.membershipId == diner.membershipId }) { Avatar(member: member, household: household.id, size: 30) }
                    VStack(alignment: .leading, spacing: 0) {
                        Text(diner.membershipId == nil ? diner.guestKey ?? "" : data.name(diner.membershipId) ?? t("week.formerMember")).font(.interface(15, .semibold))
                        Text(t.servings(diner.portions ?? "1")).quiet(15)
                    }
                }
                .accessibilityElement(children: .combine)
            }
        }
    }
}
