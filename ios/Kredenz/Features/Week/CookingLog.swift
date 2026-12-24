import KredenzKit
import SwiftUI

/// What the server said about an actual event, with every reason it gave.
struct ActualError: View {
    var error: (any Error)?
    @Environment(\.t) private var t
    init(_ error: (any Error)?) { self.error = error }
    var body: some View {
        if let error {
            ErrorText(error)
            ForEach(Array(Set((error as? APIError)?.reasons.map(t.reason) ?? [])).sorted(), id: \.self) { Text("– " + $0).font(.interface(16)).foregroundStyle(Color.danger) }
        }
    }
}

/// What has happened with a planned meal so far, and the next thing to record. Works without a connection.
struct MealLog: View {
    var plan: String, meal: Meal, batch: Batch?, foods: [Food], outcome: Outcome
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var form: Form?
    @State private var work = Work()
    @State private var operation = OperationID()
    private enum Form: String, Identifiable { case cooked, eaten; var id: String { rawValue } }

    var body: some View {
        let ready = foods.filter { $0.productionId == meal.productionId && usable($0) && !$0.history.isFrozen && !$0.history.isPast(.now) }
        let cooked = batch?.actualPortions, eaten = Double(outcome.consumedQuantity) ?? 0
        let waiting = household.entries.contains { $0.status != .conflict && !Set($0.touches).isDisjoint(with: ["event:" + meal.eventId, "production:" + meal.productionId]) }
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(cooked.map { t("cooking.cooked", ["servings": .text(t.servings($0))]) } ?? t("cooking.notCooked"))
                if eaten > 0 { Text(t(outcome.closed ? "cooking.eaten" : "cooking.eatenOpen", ["servings": .text(t.servings(outcome.consumedQuantity))])) }
                else if outcome.closed { Text(t("cooking.skipped")) }
                if waiting { HStack(spacing: 6) { IconView(.clock, size: 15); Text(t("offline.pending")) }.font(.quiet(16)).foregroundStyle(Color.muted) }
            }
            .accessibilityIdentifier("meal-log")
            if needsThawing(ready) { Notice(t("cooking.thawReminder"), icon: .snow) }
            ActualError(work.error)
            Flow(spacing: 10) {
                if !outcome.closed {
                    if !ready.isEmpty { Button(t("cooking.recordEaten")) { form = .eaten }.buttonStyle(.main).accessibilityIdentifier("record-eaten") }
                    if batch != nil {
                        if cooked == nil { Button(t("cooking.recordCooked")) { form = .cooked }.buttonStyle(.main).accessibilityIdentifier("record-cooked") }
                        else { Button(t("cooking.recordAnother")) { form = .cooked }.buttonStyle(.quiet) }
                    }
                    Button(t(eaten > 0 ? "cooking.finish" : "cooking.skip")) { close(true) }.buttonStyle(.quiet)
                } else { Button(t("cooking.reopen")) { close(false) }.buttonStyle(.quiet) }
            }
            .disabled(work.busy)
        }
        .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 16)
        .overlay(alignment: .top) { Hairline(color: .rule) }.overlay(alignment: .bottom) { Hairline(color: .rule) }
        .sheet(item: $form) { form in
            switch form {
            case .cooked: if let batch { CookedSheet(plan: plan, batch: batch, title: meal.title) }
            case .eaten: if let first = ready.first { EatenSheet(plan: plan, meal: meal, foods: ready, food: first, outcome: outcome) }
            }
        }
    }
    private func usable(_ food: Food) -> Bool { food.status == "available" && Double(food.quantity) ?? 0 > 0 }
    private func needsThawing(_ ready: [Food]) -> Bool {
        guard !outcome.closed, foods.contains(where: { $0.productionId == meal.productionId && usable($0) && $0.history.isFrozen }) else { return false }
        return ready.reduce(Double(outcome.consumedQuantity) ?? 0) { $0 + (Double($1.quantity) ?? 0) } < Double(Decimals.portions(meal)) ?? 0
    }
    private func close(_ closed: Bool) {
        let expected = outcome.revision
        work.run {
            let id = operation([String(expected), String(closed)])
            try await household.recordActual(Entry(scope: household.scope, operation: id, label: meal.title, touches: ["event:" + meal.eventId], content: .outcome(plan: plan, event: meal.eventId, .init(clientOperationId: id, expectedRevision: expected, closed: closed))))
        }
    }
}
extension Household {
    /// Records an actual event. After a refusal the screens read again, because the shared state is newer.
    func recordActual(_ entry: Entry) async throws {
        do { try await record(entry) } catch { if (error as? APIError)?.status == 409 { changed() }; throw error }
        changed()
    }
}

private struct CookedSheet: View {
    var plan: String, batch: Batch, title: String
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    private struct Row: Identifiable { var id: String, quantity: String? }
    @State private var stock = Reader<[Lot]>()
    @State private var suggestion = Reader<Schemas.CookingInputsView>()
    @State private var rows: [Row]?
    @State private var made: String?
    @State private var finished = Cooking.currentMinute()
    @State private var policy = ""
    @State private var useBy = Cooking.currentMinute().addingTimeInterval(86_400)
    @State private var source = ""
    @State private var stored = false
    @State private var setAside = false
    @State private var withoutStock = false
    @State private var work = Work()
    @State private var operation = OperationID()

    private var lots: [Lot] { Projection.lots(stock.value ?? [], household.entries(since: stock.stamp)) }
    private var nothing: Bool { made.flatMap(Double.init) == 0 }

    var body: some View {
        SheetPage(t("cooking.cookedNamed", ["title": .text(title)])) {
            if let error = suggestion.visibleError ?? stock.visibleError { ErrorText(error) }
            if rows != nil, stock.value != nil { fields } else if suggestion.visibleError == nil, stock.visibleError == nil { Loading(text: t("shopping.loading")) }
        }
        .task(id: household.version) { await stock.load("/lots", from: household) }
        .task {
            await suggestion.load("/productions/\(batch.id)/cooking-inputs", from: household)
            if let value = suggestion.value, rows == nil { rows = value.inputs.map { Row(id: $0.lotId, quantity: $0.quantity) }; made = value.servings; source = t("cooking.ownAssessment") }
        }
    }
    @ViewBuilder private var fields: some View {
        let used = rows ?? [], unused = lots.filter { lot in lot.status == "available" && Double(lot.quantity) ?? 0 > 0 && !used.contains { $0.id == lot.id } }
        QuantityBox(label: t("cooking.made"), value: $made)
        MomentBox(label: t("cooking.finishedAt"), date: $finished)
        SectionTitle(t("cooking.used"))
        Text(t("cooking.usedHint")).quiet()
        if used.isEmpty {
            Notice(t(unused.isEmpty ? "cooking.noStock" : "cooking.noSuggestion"))
            Toggle(t("cooking.withoutStock"), isOn: $withoutStock).toggleStyle(TickToggle())
            Text(t("cooking.withoutStockHint")).quiet(16)
        }
        ForEach(used) { row in input(row) }
        if let missing = suggestion.value?.missing, !missing.isEmpty {
            Notice {
                Text(t("cooking.missing"))
                ForEach(missing, id: \.sourceId) { Text("– " + $0.rawLine + short($0)) }
            }
        }
        if !unused.isEmpty {
            Menu { ForEach(unused, id: \.id) { lot in Button(lot.label + " · " + t.amount(lot.quantity, lot.unit)) { rows?.append(Row(id: lot.id, quantity: nil)) } } } label: { HStack(spacing: 8) { IconView(.plus, size: 17); Text(t("cooking.addInput")) }.font(.interface(16, .semibold)).foregroundStyle(Color.highlight).frame(minHeight: 44) }
        }
        if nothing { Notice(t("cooking.nothingMade")) } else { storage(used) }
        ActualError(work.error)
        Button(t("cooking.saveCooked")) { work.run(save) { dismiss() } }.buttonStyle(.mainWide).disabled(work.busy || !complete).accessibilityIdentifier("save-cooked")
    }
    private func short(_ item: Schemas.MissingInput) -> String {
        guard let quantity = item.quantity, let unit = item.unit else { return "" }
        return " · " + t("cooking.short") + " " + t.amount(quantity, unit)
    }
    private func input(_ row: Row) -> some View {
        let lot = lots.first { $0.id == row.id }, name = lot?.label ?? t("values.unknown")
        return VStack(alignment: .leading, spacing: 5) {
            HStack(alignment: .bottom, spacing: 4) {
                QuantityBox(label: t("cooking.usedOf", ["item": .text(name), "unit": .text(t.unit(lot?.unit ?? "count"))]),
                            value: Binding { rows?.first { $0.id == row.id }?.quantity } set: { new in if let index = rows?.firstIndex(where: { $0.id == row.id }) { rows?[index].quantity = new } }, positive: true)
                IconButton(.no, t("cooking.removeInput", ["item": .text(name)]), size: 15) { rows?.removeAll { $0.id == row.id } }.frame(height: 48)
            }
            if let lot {
                Text(t("cooking.inStock") + " " + t.amount(lot.quantity, lot.unit) + (lot.useBy.map { " · " + t("cooking.useByAt", ["at": .text(t.timestamp($0))]) } ?? "")).quiet(16)
                if lot.storageConfirmed != true || lot.deadlinePolicy == "unknown" { Notice(t("cooking.unreviewedLot")) }
            }
        }
    }
    /// Kredenz never guesses how long something keeps, so this choice has no preselection.
    @ViewBuilder private func storage(_ used: [Row]) -> some View {
        Toggle(t("cooking.setAside"), isOn: $setAside).toggleStyle(TickToggle())
        if setAside { Text(t("cooking.setAsideHint")).quiet() }
        else {
            ChoiceBox(label: t("cooking.deadline"), value: $policy, options: (policy.isEmpty ? [("", t("cooking.deadlineChoose"))] : []) + [("exclusive", t("cooking.deadlineDate")), ("not_required", t("cooking.deadlineNone"))])
            if let first = used.compactMap({ row in lots.first { $0.id == row.id }?.useBy }).min(by: { (Format.instant($0) ?? .distantFuture) < (Format.instant($1) ?? .distantFuture) }) { Notice(t("cooking.inputDeadline", ["at": .text(t.timestamp(first))])) }
            if policy == "exclusive" { MomentBox(label: t("cooking.useBy"), date: $useBy) }
            TextBox(label: t("cooking.source"), text: $source, limit: 1000)
            Toggle(t("cooking.stored"), isOn: $stored).toggleStyle(TickToggle()).accessibilityIdentifier("stored")
        }
    }
    private var complete: Bool {
        guard made != nil, let rows, rows.isEmpty ? withoutStock : rows.allSatisfy({ row in row.quantity != nil && lots.contains { $0.id == row.id } }) else { return false }
        return nothing || setAside || (!policy.isEmpty && stored && !source.allSatisfy(\.isWhitespace))
    }
    private func save() async throws {
        guard let made, let rows else { return }
        let open = nothing || setAside, at = Format.iso(finished), known = Dictionary(lots.map { ($0.id, $0) }) { first, _ in first }
        var output = Schemas.FoodHistory(availableAt: at, preparedAt: at, deadlinePolicy: "unknown", ruleSource: "", storageConfirmed: false, thawingConfirmed: false, location: "")
        if !open { output.deadlinePolicy = policy; output.useBy = policy == "exclusive" ? Format.iso(useBy) : nil; output.ruleSource = source; output.storageConfirmed = stored }
        var body = Schemas.BatchBody(clientOperationId: "", productionId: batch.id, expectedRevision: batch.revision, preparedAt: at, completedAt: at, actualQuantity: made, unit: "count",
            inputs: rows.map { .init(lotId: $0.id, expectedRevision: known[$0.id]!.revision, quantity: $0.quantity!) }, inputsUnrecorded: rows.isEmpty, output: output, status: setAside && !nothing ? "quarantined" : "available",
            storage: open ? nil : .init(since: at, quantityMode: "fixed", notRequiredConfirmed: true, reviewed: true, ruleSource: source))
        let id = operation(body)
        body.clientOperationId = id
        try await household.recordActual(Entry(scope: household.scope, operation: id, label: title, touches: ["production:" + batch.id, "food:" + Entry.localFood(id)] + rows.map { "lot:" + $0.id }, content: .cooked(plan: plan, body)))
    }
}

private struct EatenSheet: View {
    var plan: String, meal: Meal, foods: [Food], food: Food, outcome: Outcome
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var chosen: String?
    @State private var quantity: String?
    @State private var at = Cooking.currentMinute()
    @State private var close = true
    @State private var ready = false
    @State private var work = Work()
    @State private var operation = OperationID()
    var body: some View {
        let food = foods.first { $0.id == chosen } ?? food
        SheetPage(t("cooking.eatenNamed", ["title": .text(meal.title)])) {
            if foods.count > 1 { ChoiceBox(label: t("cooking.chooseFood"), value: Binding { food.id } set: { chosen = $0 }, options: foods.map { ($0.id, t.timestamp($0.history.preparedAt) + " · " + t.servings($0.quantity)) }) }
            QuantityBox(label: t("cooking.portionsEaten"), value: $quantity, positive: true)
            Text(t("cooking.left", ["servings": .text(t.servings(food.quantity))])).quiet()
            MomentBox(label: t("cooking.eatenAt"), date: $at)
            Toggle(t("cooking.mealFinished"), isOn: $close).toggleStyle(TickToggle())
            ActualError(work.error)
            Button(t("cooking.saveEaten")) {
                guard let quantity else { return }
                var body = Schemas.ConsumptionBody(clientOperationId: "", foodId: food.id, expectedRevision: food.revision, expectedOutcomeRevision: outcome.revision, quantity: quantity, at: Format.iso(at), closeMeal: close)
                let id = operation(body)
                body.clientOperationId = id
                let entry = Entry(scope: household.scope, operation: id, label: meal.title, touches: ["event:" + meal.eventId, "food:" + food.id], content: .eaten(plan: plan, event: meal.eventId, body))
                work.run { try await household.recordActual(entry) } then: { dismiss() }
            }
            .buttonStyle(.mainWide).disabled(work.busy || quantity == nil).accessibilityIdentifier("save-eaten")
        }
        .onAppear { if !ready { ready = true; quantity = Decimals.suggested(Decimals.portions(meal), available: food.quantity) } }
        .presentationDetents([.medium, .large])
    }
}

// MARK: Leftovers

struct LeftoverWarnings: View {
    var foods: [Food], batches: [Batch]
    @Environment(\.t) private var t
    var body: some View {
        let unsafe = foods.filter { Double($0.quantity) ?? 0 > 0 && ($0.status == "quarantined" || ($0.status == "available" && $0.history.isPast(.now))) }
        if !unsafe.isEmpty {
            Notice(icon: .info) {
                ForEach(unsafe, id: \.id) { food in
                    Text(([batches.first { $0.id == food.productionId }?.title ?? t("values.unknown")] + (food.history.isPast(.now) ? [t("cooking.expired", ["at": .text(t.timestamp(food.history.useBy ?? ""))])] : []) + (food.status == "quarantined" ? [t("cooking.quarantined")] : [])).joined(separator: " · "))
                }
            }
        }
    }
}
struct Leftovers: View {
    var foods: [Food], batches: [Batch], change: (Food, String) -> Void
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    var body: some View {
        let left = foods.filter { Double($0.quantity) ?? 0 > 0 && ["available", "quarantined"].contains($0.status) }.sorted(by: Self.first)
        if !left.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                SectionTitle(t("cooking.leftovers"))
                Text(t("cooking.leftoversHint")).quiet()
                ForEach(left, id: \.id) { food in row(food); Hairline() }
            }
            .padding(.top, 30)
        }
    }
    /// What has to be eaten first stands first; frozen food can wait.
    private static func first(_ a: Food, _ b: Food) -> Bool {
        func key(_ food: Food) -> (Int, Date, Date) { (food.history.isFrozen ? 1 : 0, food.history.useBy.flatMap(Format.instant) ?? .distantFuture, Format.instant(food.history.preparedAt) ?? .distantPast) }
        return key(a) < key(b)
    }
    private func row(_ food: Food) -> some View {
        let title = batches.first { $0.id == food.productionId }?.title ?? t("values.unknown"), history = food.history
        return Button { change(food, title) } label: {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(title).font(.headline(20)).multilineTextAlignment(.leading)
                    Text(t("cooking.left", ["servings": .text(t.servings(food.quantity))]) + (history.location?.isEmpty == false ? " · " + history.location! : "")).quiet(16)
                    if history.isFrozen { HStack(spacing: 6) { IconView(.snow, size: 15); Text(t("cooking.frozenSince", ["at": .text(t.timestamp(history.frozenAt ?? ""))])) }.quiet(16) }
                    else if let useBy = history.useBy { Text(t(history.isPast(.now) ? "cooking.expired" : "cooking.useByAt", ["at": .text(t.timestamp(useBy))])).font(.interface(15, .medium)).foregroundStyle(history.isPast(.now) ? Color.danger : .ink) }
                    else if food.status == "available" { Text(t("cooking.noDeadline")).quiet(16) }
                    if food.status == "quarantined" { Text(t("cooking.quarantined")).font(.interface(15, .medium)).foregroundStyle(Color.danger) }
                }
                Spacer(minLength: 0)
                if !Entry.isLocal(food.id) { IconView(.next, size: 16).foregroundStyle(Color.highlight) }
            }
            .padding(.vertical, 12)
        }
        .buttonStyle(.row).disabled(Entry.isLocal(food.id) || household.connection.offline)
    }
}

/// What happened to leftovers: thrown away, frozen, thawed, moved or set aside.
struct LeftoverSheet: View {
    var food: Food, title: String
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var kind = "discard"
    @State private var quantity: String?
    @State private var reason = ""
    @State private var at = Cooking.currentMinute()
    @State private var useBy = Date.now
    @State private var place = ""
    @State private var confirmed = false
    @State private var ready = false
    @State private var work = Work()
    @State private var operation = OperationID()

    private var kinds: [String] {
        ["discard"] + (food.history.isFrozen ? ["thaw"] : food.history.frozenAt == nil ? ["freeze"] : []) + ["move", food.status == "available" ? "quarantine" : "release"]
    }
    private var storing: Bool { ["freeze", "thaw", "move"].contains(kind) }
    var body: some View {
        let history = food.history
        SheetPage(title) {
            VStack(alignment: .leading, spacing: 4) {
                Text(t("cooking.left", ["servings": .text(t.servings(food.quantity))]))
                Text(t("cooking.preparedAt", ["at": .text(t.timestamp(history.preparedAt))])).quiet()
                if let place = history.location, !place.isEmpty { Text(t("cooking.storedAt", ["place": .text(place)])).quiet() }
                if history.isFrozen { Text(t(history.useBy == nil ? "cooking.frozenHint" : "cooking.frozenPaused")).quiet() }
            }
            ChoiceBox(label: t("cooking.action"), value: $kind, options: kinds.map { ($0, t("cooking." + $0)) })
            if kind == "discard" { QuantityBox(label: t("cooking.discardPortions"), value: $quantity, positive: true) }
            if kind == "freeze" || kind == "thaw" { MomentBox(label: t(kind == "freeze" ? "cooking.frozenAt" : "cooking.thawedAt"), date: $at) }
            if kind == "freeze", history.useBy != nil { Text(t("cooking.freezeHint")).quiet() }
            if kind == "thaw", history.useBy != nil { MomentBox(label: t("cooking.useBy"), date: $useBy); Text(t("cooking.thawHint")).quiet() }
            if storing { TextBox(label: t("cooking.place"), text: $place) } else { TextBox(label: t("cooking.why"), text: $reason, limit: 1000) }
            if kind == "freeze" || kind == "thaw" { Toggle(t(kind == "freeze" ? "cooking.freezeConfirm" : "cooking.thawConfirm"), isOn: $confirmed).toggleStyle(TickToggle()) }
            ActualError(work.error)
            Button(t("shopping.save")) { work.run(save) { dismiss() } }.buttonStyle(.mainWide).disabled(work.busy || !complete)
        }
        .onAppear { if !ready { ready = true; quantity = food.quantity; place = history.location ?? "" } }
        .onChange(of: kind) { at = Cooking.currentMinute(); confirmed = false }
        .onChange(of: [kind == "thaw" ? at : .distantPast]) {
            if let deadline = history.useBy, let frozen = history.frozenAt, let resumed = Cooking.resumedDeadline(useBy: deadline, frozenAt: frozen, thawedAt: at) { useBy = resumed }
        }
    }
    private var complete: Bool {
        switch kind {
        case "discard": quantity != nil && !reason.allSatisfy(\.isWhitespace)
        case "freeze", "thaw": confirmed
        case "move": !place.allSatisfy(\.isWhitespace)
        default: !reason.allSatisfy(\.isWhitespace)
        }
    }
    private func save() async throws {
        var history = food.history
        let moment = Format.iso(at)
        if storing { history.location = place }
        if kind == "thaw" {
            history.thawedAt = moment; history.availableAt = Cooking.latest(history.availableAt, moment); history.thawingConfirmed = true
            if history.useBy != nil { history.useBy = Format.iso(useBy) }
        } else if kind == "freeze" {
            history.cooledAt = history.cooledAt ?? moment; history.frozenAt = moment; history.freezingSuitable = true
            history.availableAt = Cooking.latest(history.availableAt, history.cooledAt!)
        }
        var body = Schemas.FoodUpdate(clientOperationId: "", expectedRevision: food.revision, action: storing ? "storage" : kind, quantity: kind == "discard" ? quantity : nil, reason: storing ? t("cooking." + kind) : reason, history: storing ? history : nil)
        body.clientOperationId = operation(body)
        do { try await household.api.send("PUT", household.root + "/cooking/finished-food/" + food.id, body) } catch { if (error as? APIError)?.status == 409 { household.changed() }; throw error }
        household.changed()
    }
}
