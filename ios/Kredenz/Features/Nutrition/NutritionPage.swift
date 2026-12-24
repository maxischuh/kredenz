import KredenzKit
import SwiftUI

/// What the plan holds for the current user. Only they can see it.
struct NutritionPage: View {
    var plan: String
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var week = Reader<Schemas.PersonalWeekNutrition>()
    @State private var goals = false
    private static let metrics = ["kcal", "protein_g", "fibre_g", "carbs_g", "fat_g"]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text(t("nutrition.weekly")).font(.headline(34)).tracking(-0.6).accessibilityAddTraits(.isHeader)
                ErrorText(week.visibleError)
                if let week = week.value { content(week) } else if week.error == nil { Loading(text: t("nutrition.loading")) }
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 30)
        }
        .background(Color.page).header()
        .task(id: household.version) { await week.load("/plans/\(plan)/nutrition/me", from: household) }
        .sheet(isPresented: $goals) { if let targets = week.value?.targets { TargetSheet(targets: targets) } }
    }
    @ViewBuilder private func content(_ week: Schemas.PersonalWeekNutrition) -> some View {
        Text(t("nutrition.weekCoverage", ["planned": .text(t.count("nutrition.dayCount", week.plannedDays)), "complete": .text(t.count("nutrition.dayCount", week.completeDays))])).quiet()
        NutritionSummary(value: week.totals)
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Self.metrics, id: \.self) { metric in
                VStack(alignment: .leading, spacing: 2) {
                    if let coverage = week.coverage.additionalProperties[metric] { Text(covered(metric, coverage)).quiet(16) }
                    if Self.value(week.totals, metric) == nil, let known = week.knownTotals.additionalProperties[metric] ?? nil { Text(t("nutrition.knownPartial", ["value": .text(Format.with(t.number(known), unit: metric == "kcal" ? "kcal" : "g"))])) }
                    if let progress = (week.targetProgress.additionalProperties[metric] ?? nil).flatMap(Double.init) {
                        Text(t("nutrition.targetProgress", ["metric": .text(t("nutrition." + metric)), "percent": .text(progress.formatted(.percent.precision(.fractionLength(0)).locale(t.language.locale)))])).font(.interface(16, .medium))
                        ProgressView(value: min(1, max(0, progress))).tint(.accentOrange).accessibilityHidden(true)
                    }
                }
            }
        }
        Button(t("nutrition.targets")) { goals = true }.buttonStyle(.quietWide).disabled(household.connection.offline)
        VStack(spacing: 0) {
            Hairline(color: .rule)
            ForEach(week.days, id: \.localDate) { day in
                Fold(t.weekday(day.localDate, wide: true) + " · " + t(day.status == "empty" ? "nutrition.emptyDay" : day.status == "complete" ? "nutrition.completeDay" : "nutrition.partialDay")) {
                    if day.status != "empty" {
                        NutritionSummary(value: day.totals)
                        ForEach(day.meals, id: \.mealId) { meal in
                            VStack(alignment: .leading, spacing: 3) {
                                Text(meal.title).font(.headline(19)); Text(t.servings(meal.portions)).quiet(16)
                                ForEach(meal.warnings, id: \.self) { Notice(t("errors." + $0)) }
                            }
                        }
                    }
                }
            }
        }
    }
    private func covered(_ metric: String, _ coverage: Schemas.IntakeCoverage) -> String {
        t("nutrition.mealCoverage", ["metric": .text(t("nutrition." + metric)), "known": .count(coverage.knownMeals), "total": .text(t.count("nutrition.mealCount", coverage.totalMeals))])
    }
    private static func value(_ totals: Nutrition, _ metric: String) -> String? {
        switch metric { case "kcal": totals.kcal; case "protein_g": totals.proteinG; case "fibre_g": totals.fibreG; case "carbs_g": totals.carbsG; default: totals.fatG }
    }
}
private struct TargetSheet: View {
    var targets: Schemas.TargetView
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var kcal = ""
    @State private var protein = ""
    @State private var fibre = ""
    @State private var share = false
    @State private var ready = false
    @State private var work = Work()
    var body: some View {
        SheetPage(t("nutrition.targets")) {
            Text(t("nutrition.targetHint")).quiet()
            field("nutrition.kcal", "kcal", $kcal); field("nutrition.protein_g", "g", $protein); field("nutrition.fibre_g", "g", $fibre)
            Toggle(t("nutrition.shareTargets"), isOn: $share).toggleStyle(TickToggle())
            Text(t("nutrition.shareTargetsHint")).quiet(16)
            ErrorText(work.error)
            Button(t("nutrition.saveTargets")) { work.run(save) { household.changed(); dismiss() } }.buttonStyle(.mainWide).disabled(work.busy)
        }
        .onAppear {
            guard !ready else { return }
            ready = true; share = targets.shareWithPlanner ?? false
            kcal = shown(targets.kcal); protein = shown(targets.proteinG); fibre = shown(targets.fibreG)
        }
    }
    private func shown(_ value: String?) -> String { value.map { Format.input($0, t.language) } ?? "" }
    private func field(_ name: String, _ unit: String, _ text: Binding<String>) -> some View { Labeled(t(name) + " (\(unit))") { TextField("", text: text).keyboardType(.decimalPad).modifier(FieldBox()) } }
    /// An empty field means no goal, anything unreadable is an error.
    private func read(_ text: String) throws -> String? {
        if text.allSatisfy(\.isWhitespace) { return nil }
        guard let value = Format.parse(text, t.language), Format.validQuantity(value, positive: true) else { throw APIError(422, "INVALID_NUTRIENT") }
        return value
    }
    private func save() async throws {
        try await household.api.send("PATCH", household.root + "/nutrition-targets/me", Schemas.TargetPatch(expectedRevision: targets.revision, kcal: read(kcal), proteinG: read(protein), fibreG: read(fibre), shareWithPlanner: share))
    }
}
