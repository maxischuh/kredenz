import KredenzKit
import SwiftUI

/// Adds or changes a planned meal: when, what and for whom.
struct MealEditor: View {
    var plan: Plan, meal: Meal?, members: [Member], batches: [Batch], save: (MealBody) async throws -> Void
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t

    private enum Source: Hashable { case recipe, existing, manual }
    private struct Diner: Identifiable { let id = UUID(); var membership: String?, guest = "", portions: String? = "1" }
    @State private var day: String
    @State private var slot: String
    @State private var custom: String
    @State private var source: Source
    @State private var recipe: RecipeCard?
    @State private var version: String?
    @State private var batch: String
    @State private var manual: String
    @State private var locked: Bool
    @State private var diners: [Diner]
    /// Lunch starts with what an earlier dinner leaves, until someone picks something else.
    @State private var chosen: Bool
    @State private var picking = false
    @State private var key = "meal-" + newID()
    @State private var work = Work()

    init(plan: Plan, meal: Meal?, day: String, members: [Member], batches: [Batch], save: @escaping (MealBody) async throws -> Void) {
        self.plan = plan; self.meal = meal; self.members = members; self.batches = batches; self.save = save
        let known = meal.map { Choices.slots.contains($0.slot) } ?? true
        _day = State(initialValue: meal?.localDate ?? day)
        _slot = State(initialValue: known ? meal?.slot ?? "dinner" : "custom")
        _custom = State(initialValue: known ? "" : meal?.slot ?? "")
        _source = State(initialValue: meal == nil ? .recipe : .existing)
        _batch = State(initialValue: meal?.productionId ?? "")
        _manual = State(initialValue: meal?.manualTitle ?? "")
        _locked = State(initialValue: meal?.locked ?? false)
        _chosen = State(initialValue: meal != nil)
        _diners = State(initialValue: meal?.diners.map { Diner(membership: $0.membershipId, guest: $0.guestKey ?? "", portions: $0.portions ?? "1") } ?? [])
    }

    var body: some View {
        SheetPage(t(meal == nil ? "week.addMeal" : "week.editMeal")) {
            if plan.state == "confirmed" { Notice(t("week.newDraftHint")) }
            ChoiceBox(label: t("week.date"), value: $day, options: Format.week(plan.weekStart).map { ($0, t.weekday($0, wide: true) + ", " + t.date($0)) })
            ChoiceBox(label: t("week.slot"), value: $slot, options: Choices.slots.map { ($0, t.slot($0)) } + [("custom", t("week.customSlot"))])
            if slot == "custom" { TextBox(label: t("week.customSlotLabel"), text: $custom, limit: 80) }
            ChoiceBox(label: t("week.source"), value: Binding { source } set: { source = $0; chosen = true }, options: [(.recipe, t("week.sourceRecipe")), (.existing, t("week.sourceExisting")), (.manual, t("week.sourceManual"))])
            switch source {
            case .recipe: recipeField
            case .existing: ChoiceBox(label: t("week.chooseBatch"), value: $batch, options: (batches.contains { $0.id == batch } ? [] : [("", t("week.chooseBatch"))]) + batches.map { ($0.id, name($0)) })
            case .manual: TextBox(label: t("week.manualTitle"), text: $manual)
            }
            SectionTitle(t("week.diners")).padding(.top, 6)
            VStack(spacing: 4) { ForEach(members) { member in memberRow(member) }; ForEach($diners) { $diner in if diner.membership == nil || !members.contains(where: { $0.membershipId == diner.membership }) { guestRow($diner) } } }
            Button { diners.append(Diner()) } label: { HStack(spacing: 8) { IconView(.plus, size: 17); Text(t("week.addGuest")) } }.buttonStyle(.quiet)
            if diners.isEmpty { Text(t("week.noDiners")).quiet() }
            Toggle(t("week.lockEditor"), isOn: $locked).toggleStyle(TickToggle())
            ErrorText(work.error)
            Button(t("week.saveMeal")) { work.run(submit) { dismiss() } }.buttonStyle(.mainWide).disabled(work.busy || !complete).accessibilityIdentifier("save-meal")
        }
        .onAppear { if meal == nil, diners.isEmpty, let own = members.first(where: { $0.userId == household.userId }) { diners = [Diner(membership: own.membershipId)] } }
        .onChange(of: [slot, day], initial: true) { suggest() }
        .task(id: recipe?.id) {
            version = nil
            guard let recipe else { return }
            do { let detail: RecipeDetail = try await household.api.get(household.root + "/recipes/" + recipe.id); version = detail.recipeVersionId }
            catch is CancellationError {} catch { work.error = error }
        }
        .sheet(isPresented: $picking) { RecipePicker(title: t("week.chooseRecipe")) { recipe = $0; chosen = true; picking = false } }
    }
    private func suggest() {
        guard !chosen else { return }
        let known = slot == "lunch" ? Arrange.leftover(for: day, in: plan.meals).flatMap { meal in batches.first { $0.id == meal.productionId } } : nil
        source = known == nil ? .recipe : .existing
        batch = known?.id ?? ""
    }
    private func name(_ batch: Batch) -> String {
        var values: TextValues = ["date": .text(t.date(batch.firstConsumption)), "title": .text(batch.title), "servings": .text(t.servings(batch.yieldPortions))]
        if let left = batch.remainingPortions { values["left"] = .text(t.servings(left)); return t("week.batchOptionLeft", values) }
        return t("week.batchOption", values)
    }
    private var recipeField: some View {
        Labeled(t("week.chooseRecipe")) {
            Button { picking = true } label: {
                HStack(spacing: 12) {
                    if let recipe { Photo(recipe.thumbnailUrl).frame(width: 44, height: 44).clipShape(.rect(cornerRadius: 8)); Text(recipe.title).font(.headline(19)).multilineTextAlignment(.leading) }
                    else { Text(t("week.chooseRecipe")).foregroundStyle(Color.muted) }
                    Spacer()
                    IconView(.search, size: 18).foregroundStyle(Color.highlight)
                }
                .padding(.vertical, 6).modifier(FieldBox())
            }
            .buttonStyle(.plain).accessibilityValue(recipe?.title ?? "").accessibilityIdentifier("choose-recipe")
        }
    }
    private func memberRow(_ member: Member) -> some View {
        let index = diners.firstIndex { $0.membership == member.membershipId }
        return HStack(spacing: 12) {
            Toggle(isOn: Binding { index != nil } set: { on in if on { diners.append(Diner(membership: member.membershipId)) } else { diners.removeAll { $0.membership == member.membershipId } } }) {
                HStack(spacing: 10) { Avatar(member: member, household: household.id, size: 30); Text(member.login) }.accessibilityElement().accessibilityLabel(t("week.includeMember", ["login": .text(member.login)]))
            }
            .toggleStyle(TickToggle())
            if let index { PortionBox(name: member.login, value: $diners[index].portions) }
        }
    }
    private func guestRow(_ diner: Binding<Diner>) -> some View {
        HStack(spacing: 10) {
            if diner.wrappedValue.membership != nil { Text(t("week.formerMember")).frame(maxWidth: .infinity, alignment: .leading) }
            else { TextField(t("week.guestName"), text: diner.guest).modifier(FieldBox()).onChange(of: diner.wrappedValue.guest) { _, new in if new.count > 100 { diner.wrappedValue.guest = String(new.prefix(100)) } } }
            PortionBox(name: diner.wrappedValue.guest.isEmpty ? t("week.guestName") : diner.wrappedValue.guest, value: diner.portions)
            IconButton(.no, t("week.removeGuest"), size: 15) { let id = diner.wrappedValue.id; diners.removeAll { $0.id == id } }
        }
    }
    private var complete: Bool {
        guard !diners.contains(where: { $0.portions == nil || ($0.membership == nil && $0.guest.allSatisfy(\.isWhitespace)) }), slot != "custom" || !custom.allSatisfy(\.isWhitespace) else { return false }
        return switch source { case .recipe: version != nil; case .existing: batches.contains { $0.id == batch }; case .manual: !manual.allSatisfy(\.isWhitespace) }
    }
    private func submit() async throws {
        let existing = source == .existing ? batches.first { $0.id == batch } : nil
        try await save(MealBody(id: meal?.id, localDate: day, slot: slot == "custom" ? custom.trimmingCharacters(in: .whitespaces) : slot,
            productionKey: existing == nil ? key : nil, productionId: existing?.id,
            recipeVersionId: existing != nil ? existing?.recipeVersionId : source == .recipe ? version : nil,
            manualTitle: existing != nil ? existing?.manualTitle : source == .manual ? manual.trimmingCharacters(in: .whitespaces) : nil, locked: locked,
            diners: diners.map { .init(membershipId: $0.membership, guestKey: $0.membership == nil ? $0.guest.trimmingCharacters(in: .whitespaces) : nil, portions: $0.portions) }))
    }
}
/// A small field for portions, with steps of a half beside it.
private struct PortionBox: View {
    var name: String
    @Binding var value: String?
    @Environment(\.t) private var t
    @State private var text = ""
    var body: some View {
        HStack(spacing: 0) {
            IconButton(.minus, t("recipe.fewer"), size: 15) { step(-0.5) }.disabled((Double(value ?? "") ?? 1) <= 0.5)
            TextField("", text: $text).keyboardType(.decimalPad).multilineTextAlignment(.center).font(.interface(17, .semibold)).frame(width: 44).foregroundStyle(value == nil ? Color.danger : .ink)
                .accessibilityLabel(t("week.portionsFor", ["name": .text(name)]))
            IconButton(.plus, t("recipe.more"), size: 15) { step(0.5) }
        }
        .background(Color.soft, in: .capsule)
        .onAppear { text = value.map { Format.input($0, t.language) } ?? "" }
        .onChange(of: text) { value = Format.parse(text, t.language).flatMap { Format.validQuantity($0, positive: true) ? $0 : nil } }
        .sensoryFeedback(.selection, trigger: value)
    }
    private func step(_ by: Double) { text = Format.number(max(0.5, (Double(value ?? "") ?? 1) + by), t.language).replacing(t.language == .de ? "." : ",", with: "") }
}

/// Searches the library for one recipe.
struct RecipePicker: View {
    var title: String, choose: (RecipeCard) -> Void
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var search = RecipeSearch()
    var body: some View {
        SearchSheet(title: title, search: search, types: Choices.dishTypes) { recipe in
            Button { choose(recipe) } label: { RecipeRow(recipe: recipe) }.buttonStyle(.row).accessibilityIdentifier("pick")
        }
    }
}
/// The library's search inside a sheet, with rows of the caller's choosing.
struct SearchSheet<Row: View>: View {
    var title: String, hint: String? = nil, search: RecipeSearch, types: [String]
    var shows: (RecipeCard) -> Bool = { _ in true }
    @ViewBuilder var row: (RecipeCard) -> Row
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    var body: some View {
        @Bindable var search = search
        NavigationStack {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    HStack { Text(search.filters.active || hint == nil ? t.count("search.found", search.total) : hint!).quiet(); Spacer(); FilterMenu(filters: $search.filters, types: types).padding(.trailing, -11) }
                    ErrorText(search.error)
                    if !search.loaded, search.error == nil { Loading(text: t("library.loading")) }
                    if search.loaded, search.items.isEmpty { Text(t("search.none")).quiet().padding(.vertical, 20) }
                    ForEach(search.items.filter(shows)) { recipe in row(recipe); Hairline() }
                    if search.hasMore { Loading(text: t("library.loading")).onAppear { Task { await search.more(from: household) } } }
                }
                .padding(.horizontal, .pagePadding).padding(.bottom, 24)
            }
            .background(Color.page).scrollDismissesKeyboard(.immediately)
            .searchable(text: $search.filters.text, placement: .navigationBarDrawer(displayMode: .always), prompt: t("search.placeholder"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) { Text(title).font(.headline(21)).foregroundStyle(Color.ink) }
                ToolbarItem(placement: .topBarTrailing) { Button { dismiss() } label: { IconView(.no, size: 16) }.accessibilityLabel(t("actions.close")) }
            }
        }
        .foregroundStyle(Color.ink).font(.interface()).presentationBackground(Color.page).presentationDragIndicator(.visible)
        .task(id: search.filters) { await search.load(from: household) }
    }
}
