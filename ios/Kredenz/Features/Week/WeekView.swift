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
    @State private var drag: MealDrag?
    @State private var layout = WeekLayout()
    @State private var scroll = ScrollPosition(edge: .top)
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
            .scrollPosition($scroll)
            .onScrollGeometryChange(for: [CGFloat].self) { Self.scrolling($0) } action: { layout.scrolled = $1[0]; layout.longest = $1[1] }
            .onGeometryChange(for: [CGFloat].self) { Self.visible($0) } action: { layout.viewport = $0[0]...max($0[0], $0[1]) }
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
        .modifier(DragFeedback(drag: drag))
        // At the edges the page moves along with the meal.
        .task(id: drag.map { !$0.landing }) {
            while drag?.landing == false, (try? await Task.sleep(for: .milliseconds(16))) != nil { scrollAlong() }
        }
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
    private func days(_ saved: Plan) -> some View {
        let plan = drag?.preview(saved) ?? saved, rows = rows(plan)
        return VStack(spacing: 0) {
            ForEach(rows) { row in
                Group {
                    if let meal = row.meal { mealRow(meal, plan) }
                    else if plan.state == "superseded" { Text(t("week.noMeals")).quiet().frame(maxWidth: .infinity, minHeight: 58, alignment: .leading).padding(.vertical, 8).padding(.leading, .dayColumn) }
                    else {
                        Button { sheet = .edit(nil, day: row.day) } label: { HStack(spacing: 9) { IconView(.plus, size: 17); Text(t("week.addMeal")) }.font(.interface(16, .medium)).foregroundStyle(Color.highlight).frame(maxWidth: .infinity, minHeight: 58, alignment: .leading).padding(.vertical, 8).padding(.leading, .dayColumn).contentShape(.rect) }
                            .buttonStyle(.plain).disabled(offline).accessibilityLabel(t("week.addOn", ["date": .text(t.date(row.day))])).transition(.opacity)
                    }
                }
                .anchorPreference(key: RowPlaces.self, value: .bounds) { [row.id: $0] }
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .named("days")) } action: { layout.rows[row.id] = $0 }
            }
            Hairline()
        }
        .overlayPreferenceValue(RowPlaces.self) { DayMarks(rows: rows.map { ($0.id, $0.day, $0.first) }, places: $0, target: drag?.landing == false ? drag?.day : nil) }
        .overlay(alignment: .topLeading) {
            if let drag { LiftedMeal(drag: drag) { MealRow(meal: drag.meal, plan: saved, recipe: data.recipe(drag.meal.recipeVersionId), outcome: nil) } }
        }
        .coordinateSpace(.named("days"))
        .onGeometryChange(for: CGFloat.self) { $0.frame(in: .global).minY } action: { layout.top = $0 }
        .gesture(LiftGesture(began: { lift($0, saved) }, moved: { layout.finger = $0; follow() }, ended: { letGo(cancelled: $0) }))
        .padding(.top, 12)
        // The card in the hand passes over everything below the days.
        .zIndex(1)
    }
    private func mealRow(_ meal: Meal, _ plan: Plan) -> some View {
        let lifted = drag?.meal.id == meal.id
        return Button { if drag == nil, layout.dropped.timeIntervalSinceNow < -0.4 { path.append(.meal(meal.id)) } } label: {
            MealRow(meal: meal, plan: plan, recipe: data.recipe(meal.recipeVersionId), outcome: outcome(meal, plan), zoom: zoom)
                .opacity(lifted ? 0 : 1)
                // The gap the meal will fall into.
                .background { if lifted, drag?.landing == false { RoundedRectangle(cornerRadius: .radius).fill(Color.soft).padding(.vertical, 5) } }
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .named("days")) } action: { place in
                    layout.cards[meal.id] = place
                    if lifted, drag?.landing == true { withAnimation(.spring(duration: 0.34, bounce: 0.22)) { drag?.corner = place.origin } }
                }
                .padding(.leading, .dayColumn)
                .accessibilityElement(children: .combine).accessibilityLabel(Text(t.weekday(meal.localDate, wide: true) + ", " + t.date(meal.localDate) + ", " + MealRow.spoken(meal, plan, outcome(meal, plan), t)))
        }
        .buttonStyle(RowButton(marks: !lifted)).accessibilityIdentifier("meal")
    }

    // MARK: Moving a meal

    private func lift(_ finger: CGPoint, _ plan: Plan) -> Bool {
        let y = finger.y - layout.top
        guard plan.state == "draft", !offline, drag == nil, let row = rows(plan).first(where: { $0.meal != nil && layout.rows[$0.id].map { ($0.minY...$0.maxY).contains(y) } == true }),
              let meal = row.meal, !meal.locked, let card = layout.cards[meal.id] else { return false }
        let bands = Format.week(plan.weekStart).map { day in (day: day, end: rows(plan).filter { $0.day == day }.compactMap { layout.rows[$0.id]?.maxY }.max() ?? 0) }
        layout.finger = finger
        drag = MealDrag(meal: meal, day: meal.localDate, corner: card.origin, size: card.size, grip: CGSize(width: finger.x - card.minX, height: y - card.minY), bands: bands)
        editor.lastMove.map(editor.forgetMove)
        return true
    }
    private func follow() {
        guard var next = drag, !next.landing else { return }
        let y = layout.finger.y - layout.top
        next.corner = CGPoint(x: layout.finger.x - next.grip.width, y: y - next.grip.height)
        // The middle of the card decides, as on the Home Screen, not the point where it is held.
        let middle = next.corner.y + next.size.height / 2
        let day = (next.bands.first { middle < $0.end } ?? next.bands.last)?.day ?? next.day
        let corner = next.corner
        drag?.corner = corner
        if day != next.day { withAnimation(.spring(duration: 0.38, bounce: 0.18)) { drag?.day = day } }
    }
    private func letGo(cancelled: Bool) {
        guard let held = drag, !held.landing else { return }
        layout.dropped = .now
        let day = cancelled ? held.meal.localDate : held.day
        // The preview ends in the same moment as the move is stored; one after the other would show the trade twice.
        withAnimation(.spring(duration: 0.38, bounce: 0.18)) {
            drag?.saved = day != held.meal.localDate
            drag?.day = day
            if day != held.meal.localDate { editor.move(held.meal, to: day, in: household) }
        }
        // One moment later the gap has its final place, also when the meal returns to its old day.
        Task {
            await Task.yield()
            withAnimation(.spring(duration: 0.34, bounce: 0.22)) {
                if let gap = layout.cards[held.meal.id] { drag?.corner = gap.origin }
                drag?.landing = true
            } completion: { drag = nil }
        }
    }
    nonisolated private static func scrolling(_ page: ScrollGeometry) -> [CGFloat] {
        let insets = page.contentInsets.top + page.contentInsets.bottom
        return [page.contentOffset.y + page.contentInsets.top, page.contentSize.height + insets - page.containerSize.height]
    }
    nonisolated private static func visible(_ page: GeometryProxy) -> [CGFloat] {
        let frame = page.frame(in: .global)
        return [frame.minY + page.safeAreaInsets.top, frame.maxY - page.safeAreaInsets.bottom]
    }
    private func scrollAlong() {
        let edge: CGFloat = 90, up = layout.viewport.lowerBound + edge - layout.finger.y, down = layout.finger.y - (layout.viewport.upperBound - edge)
        let speed = up > 0 ? -min(up, edge) / 8 : down > 0 ? min(down, edge) / 8 : 0
        let next = min(max(0, layout.scrolled + speed), max(0, layout.longest))
        // Only as far as there are days to reach.
        let last = layout.top + (drag?.bands.last?.end ?? 0)
        guard speed > 0 ? last > layout.viewport.upperBound - edge / 2 : layout.top < layout.viewport.lowerBound + edge / 2 else { return }
        guard speed != 0, next != layout.scrolled else { return }
        scroll.scrollTo(y: next)
        follow()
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
extension CGFloat { static let dayColumn: CGFloat = 52 }
private struct MealRow: View {
    var meal: Meal, plan: Plan, recipe: RecipeDetail?, outcome: Outcome?, zoom: Namespace.ID? = nil
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.t) private var t
    var body: some View {
        HStack(spacing: 14) {
            // With very large text the words need the room.
            if !size.isAccessibilitySize { Photo(recipe?.thumbnailUrl).frame(width: 66, height: 66).clipShape(.rect(cornerRadius: .radiusSmall)).modifier(ZoomSource(id: meal.id, zoom: zoom)) }
            VStack(alignment: .leading, spacing: 3) {
                Text(meal.title).font(.headline(20)).tracking(-0.2).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                Text(Self.subtitle(meal, plan, t)).quiet(16).multilineTextAlignment(.leading)
                if meal.locked { HStack(spacing: 5) { IconView(.lock, size: 13); Text(t("week.locked")) }.font(.interface(14, .medium)).foregroundStyle(Color.muted) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let outcome, outcome.closed || Double(outcome.consumedQuantity) ?? 0 > 0 { IconView(.check, size: 17).foregroundStyle(Color.highlight).accessibilityLabel(t("cooking.eaten", ["servings": .text(t.servings(outcome.consumedQuantity))])) }
            else { IconView(.next, size: 16).foregroundStyle(Color.highlight).accessibilityHidden(true) }
        }
        .padding(.vertical, 11)
    }
    static func spoken(_ meal: Meal, _ plan: Plan, _ outcome: Outcome?, _ t: Translator) -> String {
        let eaten = outcome.flatMap { $0.closed || Double($0.consumedQuantity) ?? 0 > 0 ? t("cooking.eaten", ["servings": .text(t.servings($0.consumedQuantity))]) : nil }
        return [meal.title, subtitle(meal, plan, t), meal.locked ? t("week.locked") : nil, eaten].compactMap(\.self).joined(separator: ", ")
    }
    private static func subtitle(_ meal: Meal, _ plan: Plan, _ t: Translator) -> String {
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
