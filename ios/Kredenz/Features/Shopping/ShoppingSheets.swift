import KredenzKit
import SwiftUI

/// Week, store and calculation of the list.
struct OptionsSheet: View {
    var stores: [Schemas.StoreView]
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var store: String?
    @State private var work = Work()

    var body: some View {
        let value = household.shownList, chosen = store ?? value?.storeId ?? "", offline = household.connection.offline
        SheetPage(t("shopping.options")) {
            ChoiceBox(label: t("shopping.choosePlan"), value: Binding { household.planId ?? "" } set: { household.choosePlan($0); store = nil },
                options: household.confirmedPlans.map { ($0.id, t("shopping.weekOption", ["date": .text(t.date($0.weekStart))])) })
            Text(t("shopping.sharedScope")).quiet()
            ChoiceBox(label: t("shopping.chooseStore"), value: Binding { chosen } set: { store = $0 }, options: [("", t("shopping.defaultStore"))] + stores.map { ($0.id, $0.name) })
            if value?.stale == true { Notice(t("shopping.stale")) }
            ErrorText(work.error)
            Button(t("shopping.recalculate")) { work.run { try await household.recalculate(store: chosen.isEmpty ? nil : chosen) } then: { dismiss() } }.buttonStyle(.mainWide).disabled(work.busy || value == nil)
            if let components = value?.components, !components.isEmpty {
                SectionTitle(t("shopping.componentProduction"))
                ForEach(components, id: \.batchKey) { component in
                    VStack(alignment: .leading, spacing: 0) {
                        Text(component.name).font(.interface(17, .semibold))
                        AmountRow(t("shopping.gross"), component.requiredQty, component.unit)
                        AmountRow(t("shopping.stockUsed"), component.stockQty, component.unit)
                        AmountRow(t("shopping.residual"), component.residualQty, component.unit)
                    }
                }
            }
            WebLink(title: t("ios.shopping.web"), fragment: "shopping").font(.interface(16, .medium))
        }
        .disabled(offline).presentationDetents([.medium, .large])
    }
}

struct AmountRow: View {
    var label: String, amount: String, unit: String
    @Environment(\.t) private var t
    init(_ label: String, _ amount: String, _ unit: String) { self.label = label; self.amount = amount; self.unit = unit }
    var body: some View {
        VStack(spacing: 0) { HStack { Text(label); Spacer(); Text(t.amount(amount, unit)).font(.interface(17, .semibold)) }.padding(.vertical, 9); Hairline() }.accessibilityElement(children: .combine)
    }
}

/// Where the amount of an item comes from.
struct ItemSheet: View {
    var item: ShoppingItem, buyer: Buyer?
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var batches = Reader<[Batch]>()
    @State private var editing = false
    var body: some View {
        SheetPage(item.label) {
            if !item.manual, Choices.states.contains(item.state) { Text(t("nutrition.state." + item.state)).quiet() }
            if household.isChecked(item) {
                switch buyer {
                case .me: Text(t("shopping.boughtByMe")).quiet()
                case .other(let member): HStack(spacing: 9) { Avatar(member: member, household: household.id, size: 28); Text(t("shopping.boughtBy", ["login": .text(member.login)])).quiet() }
                case nil: EmptyView()
                }
            }
            VStack(spacing: 0) {
                AmountRow(t("shopping.gross"), item.grossQty, item.unit)
                AmountRow(t("shopping.stockUsed"), item.stockQty, item.unit)
                AmountRow(t("shopping.bought"), item.purchasedQty, item.unit)
                AmountRow(t("shopping.net"), item.requiredQty, item.unit)
                AmountRow(t("shopping.leftover"), item.leftoverQty, item.unit)
            }
            let titles = item.productionIds.compactMap { id in batches.value?.first { $0.id == id }?.title }
            if !titles.isEmpty { VStack(alignment: .leading, spacing: 6) { ForEach(Array(titles.enumerated()), id: \.offset) { Text($1).font(.headline(20)) } } }
            if item.manual { Button(t("shopping.editManual")) { editing = true }.buttonStyle(.quietWide).disabled(household.connection.offline) }
        }
        .task { if !item.productionIds.isEmpty { await batches.load("/productions", from: household) } }
        .sheet(isPresented: $editing) { ManualSheet(item: item) }
        .presentationDetents([.medium, .large])
    }
}

/// An additional item with all its details, new or existing.
struct ManualSheet: View {
    private var item: ShoppingItem?
    private var text = ""
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var label = ""
    @State private var quantity: String? = "1"
    @State private var unit = "count"
    @State private var category = "miscellaneous"
    @State private var ready = false
    @State private var work = Work()
    @State private var operation = OperationID()
    init(text: String) { self.text = text }
    init(item: ShoppingItem) { self.item = item }

    var body: some View {
        SheetPage(t(item == nil ? "shopping.addManual" : "shopping.editManual")) {
            if item == nil { Text(t("shopping.manualHint")).quiet() }
            TextBox(label: t("shopping.label"), text: $label)
            HStack(alignment: .top, spacing: 12) {
                QuantityBox(label: t("shopping.quantity"), value: $quantity, positive: true)
                ChoiceBox(label: t("shopping.unit"), value: $unit, options: units.map { ($0, t.unit($0)) })
            }
            ChoiceBox(label: t("shopping.category"), value: $category, options: Choices.sections.map { ($0, t("shopping.section." + $0)) })
            ErrorText(work.error)
            Button(t(item == nil ? "shopping.addManual" : "shopping.save"), action: save).buttonStyle(.mainWide).disabled(work.busy || quantity == nil || label.allSatisfy(\.isWhitespace))
            if let item {
                Button(t("shopping.remove")) { finish { try await household.api.send("DELETE", household.root + "/shopping-items/\(item.id)/manual?expected_revision=\(item.revision)") } }
                    .buttonStyle(QuietButton(color: .danger, wide: true)).disabled(work.busy)
            }
        }
        .presentationDetents([.medium, .large])
        .onAppear {
            guard !ready else { return }
            ready = true
            if let item { label = item.label; quantity = item.requiredQty; unit = item.unit; category = Choices.sections.contains(item.category) ? item.category : category }
            else if let typed = QuickItem(text, t.language) { label = typed.label; quantity = typed.quantity; unit = typed.unit }
        }
    }
    private var units: [String] { Choices.units + (Choices.units.contains(unit) ? [] : [unit]) }
    private func save() {
        guard let quantity else { return }
        let name = label.trimmingCharacters(in: .whitespacesAndNewlines)
        if let item {
            finish { let _: ShoppingItem = try await household.api.send("PATCH", household.root + "/shopping-items/\(item.id)/manual", Schemas.ManualItemPatch(label: name, quantity: quantity, unit: unit, category: category, expectedRevision: item.revision)) }
        } else {
            let body = Schemas.ManualItemCreate(label: name, quantity: quantity, unit: unit, category: category)
            finish { try await household.record(Entry(scope: household.scope, operation: operation(body), label: name, content: .manualItem(body, checked: false))) }
        }
    }
    private func finish(_ action: @escaping () async throws -> Void) { work.run(action) { dismiss(); Task { await household.refresh() } } }
}

/// Choices the server rejected and that need a person.
struct QuestionsSheet: View {
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var busy = false
    var body: some View {
        SheetPage(t("sync.conflicts")) {
            ForEach(household.questions, id: \.self) { id in
                question(id)
                Hairline()
            }
        }
        .disabled(busy).presentationDetents([.medium, .large])
        .onChange(of: household.questions.isEmpty) { if household.questions.isEmpty { dismiss() } }
    }
    @ViewBuilder private func question(_ id: String) -> some View {
        let ticks = household.waiting(id), item = household.shownList?.item(id), rejected = ticks.first { $0.status == .conflict }
        let mine = ticks.last?.checked ?? false
        VStack(alignment: .leading, spacing: 10) {
            Text(item?.label ?? rejected?.seen?.label ?? t("sync.removedItem")).font(.interface(18, .semibold))
            Text(t("errors." + (rejected?.error ?? "REVISION_CONFLICT")))
            if let item, let seen = rejected?.seen {
                // The need can change while the amount to buy stays the same, for example after buying more than needed.
                let same = seen.quantity == item.purchaseQty
                let before = t.amount(same ? seen.needed : seen.quantity, seen.unit), after = t.amount(same ? item.requiredQty : item.purchaseQty, item.unit)
                if before != after { Text(t("sync.amountChanged", ["before": .text(before), "after": .text(after)])) }
            }
            Text(t("sync.yourState", ["state": .text(t(mine ? "sync.checked" : "sync.unchecked"))])).quiet()
            if let item { Text(t("sync.serverState", ["state": .text(t(item.checked ? "sync.checked" : "sync.unchecked"))])).quiet() }
            Button(t("sync.useServer")) { resolve(id, false) }.buttonStyle(.quietWide)
            if let item {
                Button(t("sync.useMine")) { resolve(id, true) }.buttonStyle(.mainWide).accessibilityIdentifier("keep-mine")
                    .disabled(household.connection.offline || item.requiredQty == "0" || item.revision < rejected?.serverRevision ?? 0 || (!item.manual && household.shownList?.stale == true))
            }
        }
    }
    private func resolve(_ id: String, _ keep: Bool) { busy = true; Task { await household.resolve(id, keepMine: keep); busy = false } }
}

/// Something about the plan or the stock that the list could not settle by itself.
struct ConflictText: View {
    var conflict: Schemas.ShoppingConflict
    @Environment(\.t) private var t
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(t("errors." + conflict.code, values))
            if let line = conflict.rawLine { Text(line).quiet(16) }
        }
    }
    private var values: TextValues {
        let given = conflict.params?.additionalProperties ?? [:]
        return given.reduce(into: [:]) { result, pair in
            result[pair.key] = .text(pair.key == "quantity" ? Format.amount(pair.value, unit: given["unit"] ?? "", t.language) : pair.key == "unit" ? t.unit(pair.value) : pair.value)
        }
    }
}
