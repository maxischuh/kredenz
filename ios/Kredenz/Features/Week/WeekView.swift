import KredenzKit
import SwiftUI

/// What the week reads besides the plan itself. Entries still waiting on this device already count, so the next one builds on them.
@Observable final class WeekData {
    let plans = Reader<[Schemas.PlanSummary]>(), members = Reader<[Member]>()
    private let storedBatches = Reader<[Batch]>(), storedFoods = Reader<[Food]>(), storedOutcomes = Reader<[Outcome]>()
    /// The recipes in the versions that were planned. One read covers the whole plan, also without a connection.
    let recipes = Reader<[RecipeDetail]>()
    var plan: String?

    func batches(_ household: Household) -> [Batch] { Projection.batches(storedBatches.value ?? [], household.entries(since: storedBatches.stamp)) }
    func foods(_ household: Household) -> [Food]? { storedFoods.value.map { Projection.foods($0, household.entries(since: storedFoods.stamp)) } }
    func outcomes(_ household: Household) -> [Outcome]? { storedOutcomes.value.map { Projection.outcomes($0, household.entries(since: storedOutcomes.stamp)) } }
    func recipe(_ version: String?) -> RecipeDetail? { version.flatMap { version in recipes.value?.first { $0.recipeVersionId == version } } }
    func name(_ membership: String?) -> String? { members.value?.first { $0.membershipId == membership }?.login }
    var error: (any Error)? { plans.visibleError ?? storedFoods.visibleError ?? storedOutcomes.visibleError }

    func load(from household: Household) async {
        async let plans: Void = plans.load("/plans", from: household)
        async let members: Void = members.load("/members", from: household)
        async let batches: Void = storedBatches.load("/productions", from: household)
        async let foods: Void = storedFoods.load("/cooking/finished-food", from: household)
        _ = await (plans, members, batches, foods)
        if let all = self.plans.value, !all.contains(where: { $0.id == plan }) { plan = all.first?.id }
    }
    func load(_ plan: Plan, from household: Household) async {
        async let recipes: Void = recipes.load("/plans/\(plan.id)/recipes", from: household)
        async let outcomes: Void = storedOutcomes.load(plan.state == "confirmed" ? "/plans/\(plan.id)/outcomes" : nil, from: household)
        _ = await (recipes, outcomes)
    }
}

struct WeekView: View {
    @Environment(Household.self) private var household
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    @State private var data = WeekData()
    @State private var editor = PlanEditor()
    @State private var work = Work()
    @State private var sheet: Sheet?
    @State private var path: [Page] = []
    /// The day a dragged meal would land on.
    @State private var target: String?
    @Namespace private var zoom

    enum Sheet: Identifiable {
        case new, edit(Meal?, day: String), leftover(Food, title: String)
        var id: String { switch self { case .new: "new"; case .edit(let meal, let day): meal?.id ?? day; case .leftover(let food, _): food.id } }
    }
    enum Page: Hashable { case meal(String), nutrition(String) }
    private struct Key: Hashable { var version: Int, epoch: Int, plan: String?, visible: Bool }
    private struct PlanKey: Hashable { var id: String?, state: String?, meals: Set<String?>, version: Int, epoch: Int }

    private var offline: Bool { household.connection.offline }

    var body: some View {
        let plan = editor.plan
        NavigationStack(path: $path) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    PageTitle(t("week.title")) { if data.plans.value?.isEmpty == false { IconButton(.plus, t("week.new")) { sheet = .new }.disabled(offline).padding(.trailing, -11) } }
                    if let error = editor.error ?? work.error ?? data.error { ErrorText(error).padding(.vertical, 12) }
                    if let plans = data.plans.value {
                        if plans.isEmpty { EmptyHint(t("week.empty"), hint: t("week.emptyHint")) { Button(t("week.new")) { sheet = .new }.buttonStyle(.main).disabled(offline) } }
                        else { planMenu(plans, plan) }
                    } else if data.error == nil { Loading(text: t("library.loading")) }
                    if let plan { content(plan) } else if data.plan != nil, editor.error == nil, data.plans.value != nil { Loading(text: t("library.loading")) }
                    if let foods = data.foods(household) { Leftovers(foods: foods, batches: data.batches(household)) { sheet = .leftover($0, title: $1) } }
                }
                .padding(.horizontal, .pagePadding).padding(.bottom, 30)
            }
            .background(Color.page).header(["/plans", "/productions"])
            .refreshable { await load() }
            .overlay(alignment: .bottom) { undoBar }
            .navigationDestination(for: Page.self) { page in
                switch page {
                case .meal(let id): MealPage(id: id, data: data, editor: editor, zoom: zoom) { sheet = .edit($0, day: $0.localDate) }
                case .nutrition(let plan): NutritionPage(plan: plan)
                }
            }
        }
        .task(id: Key(version: household.version, epoch: household.connection.epoch, plan: router.plan, visible: router.tab == .week)) { await load() }
        .task(id: PlanKey(id: plan?.id, state: plan?.state, meals: Set(plan?.meals.map(\.recipeVersionId) ?? []), version: household.version, epoch: household.connection.epoch)) {
            if let plan = editor.stored { await data.load(plan, from: household) }
        }
        .task(id: editor.lastMove) {
            guard let move = editor.lastMove else { return }
            try? await Task.sleep(for: .seconds(9))
            if !Task.isCancelled { withAnimation { editor.forgetMove(move) } }
        }
        .sheet(item: $sheet) { sheet in
            switch sheet {
            case .new: NewWeekSheet { data.plan = $0.id; editor.accept($0) }
            case .edit(let meal, let day): if let plan { MealEditor(plan: plan, meal: meal, day: day, members: data.members.value ?? [], batches: data.batches(household)) { try await save($0) } }
            case .leftover(let food, let title): LeftoverSheet(food: food, title: title)
            }
        }
        .sensoryFeedback(.selection, trigger: target)
    }

    private func load() async {
        guard router.tab == .week || data.plans.value == nil else { return }
        await data.load(from: household)
        // Another screen may have asked for its plan.
        if let wanted = router.plan { data.plan = wanted; router.plan = nil }
        await editor.load(data.plan, from: household)
    }
    private func save(_ body: MealBody) async throws {
        try await editor.patch(PlanChange(meals: [body]), in: household)
        data.plan = editor.stored?.id
    }

    // MARK: Above the days

    private func label(_ plan: Schemas.PlanSummary) -> String { t("week.planLabel", ["date": .text(t.date(plan.weekStart)), "state": .text(t("week." + plan.state))]) }
    private func planMenu(_ plans: [Schemas.PlanSummary], _ plan: Plan?) -> some View {
        Menu {
            Picker(t("week.choose"), selection: Binding { data.plan ?? "" } set: { data.plan = $0; Task { await editor.load(data.plan, from: household) } }) {
                ForEach(plans, id: \.id) { Text(label($0)).tag($0.id) }
            }
        } label: {
            HStack(spacing: 8) {
                Text(plans.first { $0.id == data.plan }.map(label) ?? "").font(.interface(17, .medium)).multilineTextAlignment(.leading)
                IconView(.down, size: 16).foregroundStyle(Color.highlight)
            }
            .frame(minHeight: 44).contentShape(.rect)
        }
        .accessibilityLabel(t("week.choose")).accessibilityValue(plans.first { $0.id == data.plan }.map(label) ?? "").accessibilityIdentifier("plan")
    }

    @ViewBuilder private func content(_ plan: Plan) -> some View {
        let full = Set(plan.meals.map(\.localDate)).count == 7
        Text(t("week.total", ["servings": .text(t.servings(plan.totalServings))]) + (full ? " · " + t("week.filled") : "")).quiet().padding(.bottom, 12)
        VStack(spacing: 10) {
            if let foods = data.foods(household) { LeftoverWarnings(foods: foods, batches: data.batches(household)) }
            if plan.state == "draft" {
                if plan.basedOnPlanId != nil { Notice(t("week.newDraftHint")) }
                if data.plan == plan.id, !router.gaps.isEmpty, router.gapsPlan == plan.id {
                    Notice {
                        Text(t("fill.gaps"))
                        ForEach(router.gaps, id: \.dishType) { Text("– " + t.count("fill.gap." + $0.dishType, $0.missing)) }
                        Button(t("fill.again")) { router.tab = .discover }.buttonStyle(.quiet)
                    }
                }
            }
        }
        days(plan)
        if plan.state != "superseded" {
            Button { sheet = .edit(nil, day: plan.weekStart) } label: { HStack(spacing: 9) { IconView(.plus, size: 18); Text(t("week.addMeal")) } }.buttonStyle(.quietWide).disabled(offline || work.busy).padding(.top, 22)
        }
        if !plan.conflicts.isEmpty {
            SectionTitle(t("week.conflicts")).padding(.top, 26).padding(.bottom, 10)
            VStack(spacing: 10) { ForEach(Array(plan.conflicts.enumerated()), id: \.offset) { Notice(t("errors." + $1.code)) } }
        }
        if plan.state == "draft" {
            VStack(alignment: .leading, spacing: 12) {
                Text(t("week.confirmHint")).quiet(16)
                Button(t("week.confirm")) { work.run { try await editor.confirm(in: household) } }
                    .buttonStyle(.mainWide).disabled(offline || work.busy || plan.conflicts.contains { $0.severity == "error" }).accessibilityIdentifier("confirm")
            }
            .padding(.top, 22)
        }
        SharedParts(plan: plan.id, revision: editor.stored?.revision ?? 0).padding(.top, 26)
        VStack(spacing: 0) {
            Hairline(color: .rule)
            Fold(t("week.production")) { ForEach(plan.productions, id: \.productionId) { ProductionText(production: $0, plan: plan, batch: batch($0.productionId)) } }
            NavigationLink(value: Page.nutrition(plan.id)) { more(t("nutrition.weekly"), .next) }.buttonStyle(.row).disabled(offline)
            Hairline()
            if plan.state != "superseded" { WebLink(title: t("variants.title"), fragment: "week").font(.interface(17, .medium)).padding(.vertical, 14); Hairline() }
        }
        .padding(.top, 26)
    }
    private func batch(_ id: String) -> Batch? { data.batches(household).first { $0.id == id } }
    private func more(_ title: String, _ icon: Icon) -> some View { HStack { Text(title).font(.interface(17, .medium)); Spacer(); IconView(icon, size: 17).foregroundStyle(Color.highlight) }.padding(.vertical, 14) }

    // MARK: Days

    private struct Row: Identifiable { var id: String, day: String, meal: Meal? = nil, first: Bool }
    /// One flat list, so a moved meal glides to its new day.
    private func rows(_ plan: Plan) -> [Row] {
        Format.week(plan.weekStart).flatMap { day in
            let meals = plan.meals.filter { $0.localDate == day }.sorted { Arrange.slotOrder($0.slot) < Arrange.slotOrder($1.slot) }
            return meals.isEmpty ? [Row(id: day, day: day, first: true)] : meals.map { Row(id: $0.id, day: day, meal: $0, first: $0.id == meals.first?.id) }
        }
    }
    private func days(_ plan: Plan) -> some View {
        VStack(spacing: 0) {
            ForEach(rows(plan)) { row in
                Group {
                    if let meal = row.meal { mealRow(meal, plan, first: row.first) }
                    else {
                        HStack(spacing: 14) {
                            DayLabel(day: row.day)
                            if plan.state == "superseded" { Text(t("week.noMeals")).quiet() }
                            else {
                                Button { sheet = .edit(nil, day: row.day) } label: { HStack(spacing: 9) { IconView(.plus, size: 17); Text(t("week.addMeal")) }.font(.interface(16, .medium)).foregroundStyle(Color.highlight).frame(maxWidth: .infinity, minHeight: 58, alignment: .leading).contentShape(.rect) }
                                    .buttonStyle(.plain).disabled(offline).accessibilityLabel(t("week.addOn", ["date": .text(t.date(row.day))]))
                            }
                        }
                        .padding(.vertical, 8)
                    }
                }
                .background { if target == row.day { Color.soft.padding(.horizontal, -.pagePadding) } }
                .overlay(alignment: .top) { Hairline(color: row.first ? .hairline : .clear) }
                .dropDestination(for: String.self) { ids, _ in drop(ids, on: row.day) } isTargeted: { inside in
                    if inside { target = row.day } else if target == row.day { target = nil }
                }
            }
            Hairline()
        }
        .padding(.top, 12)
    }
    private func drop(_ ids: [String], on day: String) -> Bool {
        target = nil
        guard !offline, let meal = editor.plan?.meals.first(where: { $0.id == ids.first }) else { return false }
        move(meal, to: day)
        return true
    }
    private func move(_ meal: Meal, to day: String) { withAnimation(.snappy) { editor.move(meal, to: day, in: household) } }

    @ViewBuilder private func mealRow(_ meal: Meal, _ plan: Plan, first: Bool) -> some View {
        let movable = plan.state == "draft" && !meal.locked && !offline
        let button = Button { path.append(.meal(meal.id)) } label: { MealRow(meal: meal, plan: plan, recipe: data.recipe(meal.recipeVersionId), outcome: outcome(meal, plan), first: first, zoom: zoom) }
            .buttonStyle(.row).accessibilityIdentifier("meal")
        if movable {
            button.draggable(meal.id) { Text(meal.title).font(.headline(20)).foregroundStyle(Color.ink).padding(14).background(Color.page, in: .rect(cornerRadius: .radius)) }
        } else { button }
    }
    private func outcome(_ meal: Meal, _ plan: Plan) -> Outcome? { plan.state == "confirmed" ? data.outcomes(household)?.first { $0.eventId == meal.eventId } : nil }

    /// Says what moved and takes it back, without pushing the days around.
    @ViewBuilder private var undoBar: some View {
        if let move = editor.lastMove {
            HStack(spacing: 12) {
                Text(t("week.moved", ["title": .text(move.title), "date": .text(t.date(move.day))])).font(.interface(15, .medium)).lineLimit(2).frame(maxWidth: .infinity, alignment: .leading)
                Button(t("actions.undo")) { withAnimation(.snappy) { editor.undoMove(in: household) } }.font(.interface(16, .semibold)).foregroundStyle(Color.highlight).frame(minHeight: 44).accessibilityIdentifier("undo-move")
            }
            .padding(.leading, 20).padding(.trailing, 18).padding(.vertical, 4).glassEffect(.regular, in: .capsule).padding(.horizontal, .pagePadding).padding(.bottom, 10)
            .transition(.move(edge: .bottom).combined(with: .opacity))
        }
    }
}

struct DayLabel: View {
    var day: String
    @Environment(\.t) private var t
    var body: some View {
        VStack(spacing: -2) {
            Text(t.weekday(day)).font(.interface(14, .medium)).foregroundStyle(Color.highlight)
            Text(String(Int(day.suffix(2)) ?? 0)).font(.headline(28))
        }
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge).fixedSize().frame(minWidth: 38).accessibilityElement().accessibilityLabel(t.weekday(day, wide: true) + ", " + t.date(day))
    }
}
private struct MealRow: View {
    var meal: Meal, plan: Plan, recipe: RecipeDetail?, outcome: Outcome?, first: Bool, zoom: Namespace.ID
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.t) private var t
    var body: some View {
        HStack(spacing: 14) {
            // Named once per day; VoiceOver hears it with every meal.
            DayLabel(day: meal.localDate).opacity(first ? 1 : 0)
            // With very large text the words need the room.
            if !size.isAccessibilitySize { Photo(recipe?.thumbnailUrl).frame(width: 66, height: 66).clipShape(.rect(cornerRadius: .radiusSmall)).matchedTransitionSource(id: meal.id, in: zoom) }
            VStack(alignment: .leading, spacing: 3) {
                Text(meal.title).font(.headline(20)).tracking(-0.2).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                Text(subtitle).quiet(16).multilineTextAlignment(.leading)
                if meal.locked { HStack(spacing: 5) { IconView(.lock, size: 13); Text(t("week.locked")) }.font(.interface(14, .medium)).foregroundStyle(Color.muted) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let outcome, outcome.closed || Double(outcome.consumedQuantity) ?? 0 > 0 { IconView(.check, size: 17).foregroundStyle(Color.highlight).accessibilityLabel(t("cooking.eaten", ["servings": .text(t.servings(outcome.consumedQuantity))])) }
            else { IconView(.next, size: 16).foregroundStyle(Color.highlight).accessibilityHidden(true) }
        }
        .padding(.vertical, 11).accessibilityElement(children: .combine)
    }
    private var subtitle: String {
        [t.slot(meal.slot), Arrange.source(of: meal, in: plan.meals).map { t("week.leftoversOf", ["day": .text(t.weekday($0.localDate))]) }, t.servings(Decimals.portions(meal))].compactMap(\.self).joined(separator: " · ")
    }
}
/// Everything that can be done with a planned meal, for the row's menu and the meal's own page.
struct MealActions: View {
    var meal: Meal, plan: Plan, editor: PlanEditor, edit: () -> Void, removed: () -> Void = {}
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    var body: some View {
        if plan.state != "superseded" {
            Group {
                if plan.state == "draft", !meal.locked {
                    Menu(t("week.move", ["title": .text(meal.title)])) {
                        ForEach(Format.week(plan.weekStart), id: \.self) { day in
                            Button { withAnimation(.snappy) { editor.move(meal, to: day, in: household) } } label: {
                                Text(t.weekday(day, wide: true))
                                if let partner = Arrange.partner(of: meal, on: day, in: plan.meals) { Text(t("week.trades", ["title": .text(partner.title)])) }
                            }
                            .disabled(day == meal.localDate)
                        }
                    }
                }
                Button(t("week.editMeal"), action: edit)
                Button(t(meal.locked ? "week.unlock" : "week.lock", ["title": .text(meal.title)])) { change(PlanChange(locks: [meal.id: !meal.locked])) }
                Button(t("week.removeMeal", ["title": .text(meal.title)]), role: .destructive) { change(PlanChange(removed: [meal.id])); removed() }.disabled(meal.locked)
            }
            .disabled(household.connection.offline)
        }
    }
    private func change(_ change: PlanChange) {
        if plan.state == "draft" { withAnimation(.snappy) { editor.change(change, in: household) } }
        else { Task { do { try await editor.patch(change, in: household) } catch is CancellationError {} catch { editor.error = error } } }
    }
}

/// A line that opens in place.
struct Fold<Content: View>: View {
    var title: String
    @ViewBuilder var content: Content
    @State private var open = false
    init(_ title: String, @ViewBuilder content: () -> Content) { self.title = title; self.content = content() }
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button { withAnimation(.snappy) { open.toggle() } } label: { HStack { Text(title).font(.interface(17, .medium)); Spacer(); IconView(.down, size: 17).foregroundStyle(Color.highlight).rotationEffect(.degrees(open ? 180 : 0)) }.padding(.vertical, 14) }
                .buttonStyle(.row).multilineTextAlignment(.leading)
            if open { VStack(alignment: .leading, spacing: 16) { content }.frame(maxWidth: .infinity, alignment: .leading).padding(.bottom, 16) }
            Hairline()
        }
    }
}
private struct ProductionText: View {
    var production: Schemas.ProductionView, plan: Plan, batch: Batch?
    @Environment(\.t) private var t
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(plan.meals.first { $0.productionId == production.productionId }?.title ?? batch?.title ?? t("values.unknown")).font(.headline(19))
            Text(t(plan.state == "draft" ? "week.productionQuantity" : "week.acceptedProductionQuantity", ["servings": .text(t.servings(production.servings))]))
            if plan.state != "draft", let batch, batch.yieldPortions != production.servings { Text(t("week.liveProductionQuantity", ["servings": .text(t.servings(batch.yieldPortions))])) }
            Text(scale).quiet(16)
            Text(t("week.delta", ["amount": .text(t.servings(production.demandDelta))])).quiet(16)
            Text(t("week.status", ["status": .text(production.matchStatus == "manual" ? t("week.manuallyChosen") : t("discover.status." + production.matchStatus))])).quiet(16)
        }
    }
    private var scale: String {
        guard let factor = production.scaleFactor, let base = production.baseServings else { return t("week.scaleUnknown") }
        return t("week.scale", ["factor": .text(t.number(factor, digits: 4)), "base": .text(t.servings(base))])
    }
}
/// Preparation that appears in several dishes of the week and only needs to be done once.
private struct SharedParts: View {
    var plan: String, revision: Int
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var parts = Reader<[Schemas.SharedPart]>()
    private struct Key: Hashable { var plan: String, revision: Int }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let parts = parts.value, !parts.isEmpty {
                SectionTitle(t.count("parts.title", parts.count))
                Text(t("parts.hint")).quiet()
                ForEach(parts, id: \.name) { part in VStack(alignment: .leading, spacing: 2) { Text(part.name).font(.interface(17, .semibold)); Text(part.titles.joined(separator: " · ")).quiet(16) } }
            }
        }
        .task(id: Key(plan: plan, revision: revision)) { if !household.connection.offline { await parts.load("/plans/\(plan)/shared-parts", from: household) } }
    }
}

/// Starts an empty week, optionally tied to a vote.
private struct NewWeekSheet: View {
    var created: (Plan) -> Void
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var week = ""
    @State private var round = ""
    @State private var rounds = Reader<[Schemas.RoundSummary]>()
    @State private var work = Work()
    var body: some View {
        let monday = Format.monday(zone: household.timezone)
        SheetPage(t("week.new")) {
            ChoiceBox(label: t("week.beginning"), value: Binding { week.isEmpty ? monday : week } set: { week = $0; round = "" }, options: (-1...6).map { Format.adding($0 * 7, to: monday) }.map { ($0, Format.weekRange($0, t.language)) })
            ChoiceBox(label: t("week.round"), value: $round, options: [("", t("week.manual"))] + (rounds.value ?? []).filter { $0.weekStart == (week.isEmpty ? monday : week) }.map { ($0.id, t("discover.round", ["date": .text(t.date($0.weekStart))]) + " · " + t("discover." + $0.state)) })
            ErrorText(work.error)
            Button(t("week.create")) {
                work.run {
                    let plan: Plan = try await household.api.send("POST", household.root + "/plans", Schemas.PlanCreate(weekStart: week.isEmpty ? monday : week, meals: [], roundId: round.isEmpty ? nil : round))
                    created(plan)
                    household.changed()
                } then: { dismiss() }
            }
            .buttonStyle(.mainWide).disabled(work.busy)
        }
        .task { await rounds.load("/rounds", from: household) }
        .presentationDetents([.medium])
    }
}
