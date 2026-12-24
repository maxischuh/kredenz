import KredenzKit
import SwiftUI

/// The shared list. A touch on a row ticks it, swiping shows its details, new items are typed at the bottom.
struct ShoppingListView: View {
    @Environment(Household.self) private var household
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    @State private var members = Reader<[Member]>()
    @State private var stores = Reader<[Schemas.StoreView]>()
    @State private var sheet: Sheet?
    @State private var late = false
    /// A list that was outdated from the start explains itself. One that becomes outdated while someone reads it only says so in the status line.
    @State private var explained = false
    @State private var work = Work()

    enum Sheet: Identifiable {
        case options, questions, details(String), add(String)
        var id: String { switch self { case .options: "options"; case .questions: "questions"; case .details(let id): id; case .add: "add" } }
    }
    /// Where the header ends and categories stay while their items scroll.
    @State private var top: CGFloat = 0
    private struct Key: Hashable { var version: Int, epoch: Int }

    var body: some View {
        let value = household.shownList, items = value?.items ?? []
        NavigationStack {
            List {
                Group {
                    head(value, items)
                    if let value { messages(value) }
                }
                .modifier(PlainRow())
                if let value {
                    ForEach(value.sections.filter { !$0.items.isEmpty }, id: \.code) { section in
                        Section {
                            ForEach(sorted(section.items)) { item in row(item, value) }
                        } header: { heading(section.label ?? t(Choices.sections.contains(section.code) ? "shopping.section." + section.code : "shopping.customSection")) }
                    }
                    waitingItems
                    if items.isEmpty { EmptyHint(t("shopping.empty"), hint: t("shopping.emptyHint")).modifier(PlainRow()) }
                    if household.connection.offline { Text(t("sync.offlineHint")).quiet(16).padding(.vertical, 14).modifier(PlainRow()) }
                }
            }
            .listStyle(.plain).scrollContentBackground(.hidden).background(Color.page).environment(\.defaultMinListRowHeight, 1)
            .scrollDismissesKeyboard(.immediately)
            .onGeometryChange(for: CGFloat.self) { $0.frame(in: .global).minY + $0.safeAreaInsets.top } action: { top = $0 }
            .safeAreaInset(edge: .bottom) { if value != nil { QuickAdd { sheet = .add($0) } } }
            .header(["/plans"])
            .refreshable { household.connect(asked: true); await household.refresh() }
        }
        .task(id: Key(version: household.version, epoch: household.connection.epoch)) {
            await members.load("/members", from: household)
            await stores.load("/stores", from: household)
        }
        // What is sent within a moment needs no message; only a lasting wait shows.
        .task(id: household.ticks.isEmpty) { late = false; if !household.ticks.isEmpty { try? await Task.sleep(for: .seconds(4)); late = !Task.isCancelled } }
        .task(id: value?.planId) { explained = value?.stale == true }
        .onChange(of: router.tab) { if router.tab == .shopping { explained = value?.stale == true } }
        .sheet(item: $sheet) { sheet in
            switch sheet {
            case .options: OptionsSheet(stores: stores.value ?? [])
            case .questions: QuestionsSheet()
            case .details(let id): if let item = household.shownList?.item(id) { ItemSheet(item: item, buyer: buyer(item)) }
            case .add(let text): ManualSheet(text: text)
            }
        }
    }

    // MARK: Above the list

    @ViewBuilder private func head(_ value: Shopping?, _ items: [ShoppingItem]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            PageTitle(t("nav.shopping")) { if value != nil { IconButton(.sliders, t("shopping.options")) { sheet = .options }.padding(.trailing, -11) } }
            statusLine(value)
            if !items.isEmpty { progress(value, items) }
            ErrorText(household.listError ?? work.error ?? ((household.error as? APIError)?.isPassing == true ? nil : household.error))
            if household.plans == nil, value == nil, household.listError == nil { Loading(text: t("shopping.loading")) }
            if household.plans != nil, household.confirmedPlans.isEmpty {
                EmptyHint(t("shopping.empty"), hint: t("shopping.noPlans")) { Button(t("shopping.openWeek")) { router.openWeek() }.buttonStyle(.main) }
            }
        }
        .padding(.bottom, 10)
    }
    private func statusLine(_ value: Shopping?) -> some View {
        let questions = household.questions, offline = household.connection.offline
        return HStack(spacing: 8) {
            // The count takes the place of the hint, so it can come and go without moving the list below.
            if !questions.isEmpty {
                Button(t.count("sync.reviewCount", questions.count)) { sheet = .questions }.font(.interface(16, .semibold)).foregroundStyle(Color.highlight).accessibilityIdentifier("review")
            } else if value?.stale == true, !explained {
                Button(t("shopping.staleShort"), action: recalculate).font(.interface(16, .semibold)).foregroundStyle(Color.highlight).disabled(work.busy || offline)
            } else if offline || late, !household.ticks.isEmpty { Text(t.count("sync.queuedCount", household.ticks.count)).quiet() }
            else if offline, let saved = household.snapshot?.savedAt { Text(t("offline.copy", ["at": .text(t.timestamp(saved))])).quiet() }
            else { Text(t("shopping.scope")).quiet() }
            Spacer(minLength: 4)
            Button { household.connect(asked: true) } label: {
                HStack(spacing: 6) { IconView(offline ? .offline : .cloud, size: 17); Text(t("sync.connection." + household.status.rawValue)) }.font(.interface(14, .medium)).frame(minHeight: 34).contentShape(.rect)
            }
            .buttonStyle(.plain).foregroundStyle(Color.muted).accessibilityHint(t("sync.retry"))
        }
        .lineLimit(1).minimumScaleFactor(0.75).dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
    private func progress(_ value: Shopping?, _ items: [ShoppingItem]) -> some View {
        let done = items.count(where: household.isChecked), complete = done == items.count && value?.stale != true && value?.conflicts.isEmpty == true && household.questions.isEmpty
        return HStack(spacing: 12) {
            ProgressView(value: Double(done), total: Double(items.count)).tint(.accentOrange)
            if complete { IconView(.spark, size: 16).foregroundStyle(Color.accentOrange) }
            Text(complete ? t("shopping.done") : "\(done) / \(items.count)").font(.interface(15, .semibold)).monospacedDigit().contentTransition(.numericText())
        }
        .accessibilityElement().accessibilityLabel(t("shopping.progress", ["done": .count(done), "total": .count(items.count)])).accessibilityIdentifier("progress")
        .sensoryFeedback(.success, trigger: complete) { !$0 && $1 }
    }
    @ViewBuilder private func messages(_ value: Shopping) -> some View {
        if value.stale, explained {
            Notice { Text(t("shopping.stale")); Button(t("shopping.recalculate"), action: recalculate).buttonStyle(.main).disabled(work.busy || household.connection.offline) }.padding(.vertical, 8)
        }
        if !value.conflicts.isEmpty {
            Notice {
                DisclosureGroup {
                    VStack(alignment: .leading, spacing: 14) {
                        ForEach(Array(value.conflicts.enumerated()), id: \.offset) { ConflictText(conflict: $1) }
                        WebLink(title: t("shopping.review"), fragment: "shopping").font(.interface(16, .semibold))
                    }
                    .padding(.top, 10)
                } label: { Text(t("shopping.conflicts") + " · \(value.conflicts.count)").foregroundStyle(Color.ink) }.tint(.highlight)
            }
            .padding(.vertical, 8)
        }
    }
    private func recalculate() { work.run { try await household.recalculate(store: household.shownList?.storeId) } then: { explained = false } }

    // MARK: Rows

    private func sorted(_ items: [ShoppingItem]) -> [ShoppingItem] {
        items.sorted { a, b in
            let order = a.label.compare(b.label, options: [.caseInsensitive, .numeric], locale: t.language.locale)
            return order == .orderedSame ? a.id < b.id : order == .orderedAscending
        }
    }
    private func heading(_ title: String) -> some View { CategoryHeading(title: title, top: top).listRowInsets(EdgeInsets()) }
    private func row(_ item: ShoppingItem, _ value: Shopping) -> some View {
        let checked = household.isChecked(item), asks = household.questions.contains(item.id)
        let blocked = item.requiredQty == "0" || (!item.manual && value.stale)
        return ShoppingRow(item: item, checked: checked, waits: (household.connection.offline || late) && household.waits(item), asks: asks, buyer: checked ? buyer(item) : nil, details: { sheet = .details(item.id) }) {
            if asks { sheet = .questions } else { household.check(item, !checked) }
        }
        .disabledTick(blocked && !asks)
        .modifier(PlainRow())
        .swipeActions(edge: .trailing) { Button(t("ios.shopping.details")) { sheet = .details(item.id) }.tint(.highlight) }
    }
    /// Who bought an item, if this is known.
    private func buyer(_ item: ShoppingItem) -> Buyer? {
        let own = household.isChecked(item) && !item.checked
        guard let id = own ? household.userId : item.purchasedBy else { return nil }
        if id == household.userId { return .me }
        return members.value?.first { $0.userId == id }.map { .other($0) }
    }
    /// Items added without a connection. They can be ticked right away and join the shared list later.
    @ViewBuilder private var waitingItems: some View {
        let entries = household.entries.filter { $0.kind == "manual_item" && $0.status != .conflict }
        if !entries.isEmpty {
            Section {
                Text(t("offline.pendingItemsHint")).quiet(16).padding(.vertical, 8).modifier(PlainRow())
                ForEach(entries) { entry in
                    if case .manualItem(let body, let checked) = entry.content {
                        VStack(spacing: 0) {
                            Button { Task { try? await household.tickWaiting(entry, checked: !checked) } } label: {
                                HStack(spacing: 14) {
                                    Tick(checked: checked)
                                    Text(entry.label).strikethrough(checked).frame(maxWidth: .infinity, alignment: .leading)
                                    Text(t.amount(body.quantity, body.unit)).font(.interface(16, .semibold))
                                }
                                .opacity(checked ? 0.55 : 1).padding(.vertical, 12).contentShape(.rect)
                            }
                            .buttonStyle(.row).accessibilityLabel(t("offline.bought", ["label": .text(entry.label)])).accessibilityAddTraits(checked ? .isSelected : [])
                            Hairline()
                        }
                        .modifier(PlainRow())
                        .swipeActions { Button(t("shopping.remove"), role: .destructive) { Task { try? await household.discard(entry) } } }
                    }
                }
            } header: { heading(t("offline.pendingItems")) }
        }
    }
}

enum Buyer { case me, other(Member) }

/// List rows without the system's own insets, separators and backgrounds.
/// A category in the list. While its items scroll below, it floats above them as a small capsule.
private struct CategoryHeading: View {
    var title: String, top: CGFloat
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var floating = false
    var body: some View {
        // The title keeps its full size in the layout, so nothing below moves when it shrinks.
        SectionTitle(title).scaleEffect(floating ? 0.72 : 1)
            .background {
                GeometryReader { space in
                    if floating { Color.clear.glassEffect(.regular, in: .capsule).frame(width: space.size.width * 0.72 + 32, height: 36).position(x: space.size.width / 2, y: space.size.height / 2).transition(.opacity) }
                }
            }
            // In the middle it covers neither the names nor the amounts.
            .offset(y: floating ? -6 : 0).frame(maxWidth: .infinity, alignment: floating ? .center : .leading).padding(.top, 12).padding(.bottom, 7)
            .overlay(alignment: .bottom) { Hairline(color: .rule).opacity(floating ? 0 : 1) }
            .padding(.horizontal, .pagePadding).foregroundStyle(Color.ink).textCase(nil)
            .onGeometryChange(for: Bool.self) { [top] in $0.frame(in: .global).minY < top + 1 } action: { now in withAnimation(still ? nil : .snappy(duration: 0.2)) { floating = now } }
    }
}
private struct PlainRow: ViewModifier {
    func body(content: Content) -> some View {
        content.listRowInsets(EdgeInsets(top: 0, leading: .pagePadding, bottom: 0, trailing: .pagePadding)).listRowSeparator(.hidden).listRowBackground(Color.clear)
    }
}

private struct ShoppingRow: View {
    var item: ShoppingItem, checked: Bool, waits: Bool, asks: Bool, buyer: Buyer?, details: () -> Void, tap: () -> Void
    var locked = false
    @Environment(Household.self) private var household
    @Environment(\.t) private var t

    func disabledTick(_ locked: Bool) -> Self { var row = self; row.locked = locked; return row }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 4) {
                Button(action: tap) {
                    HStack(alignment: .center, spacing: 14) {
                        mark.opacity(waits ? 0.5 : 1)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(item.label).font(.interface(18, .medium)).strikethrough(checked, color: .muted).multilineTextAlignment(.leading)
                            if let state { Text(state).quiet(16) }
                        }
                        .opacity(dimmed)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        VStack(alignment: .trailing, spacing: 1) {
                            Text(t.amount(item.purchaseQty, item.unit)).font(.interface(16, .semibold))
                            if let packages = item.packages { Text(t.count("shopping.packages", packages)).quiet(15) }
                        }
                        .opacity(dimmed)
                    }
                    .padding(.vertical, 11).frame(minHeight: 54).contentShape(.rect)
                }
                .buttonStyle(.row).disabled(locked)
                .accessibilityLabel(asks ? t("sync.ask", ["label": .text(item.label)]) : item.label)
                .accessibilityValue([t.amount(item.purchaseQty, item.unit), t(waits ? "sync.pending" : checked ? "shopping.covered" : "shopping.outstanding"), boughtBy].compactMap(\.self).joined(separator: ", "))
                .accessibilityAddTraits(checked ? .isSelected : []).accessibilityIdentifier("item")
                Button(action: details) { IconView(.next, size: 16).frame(width: 34, height: 44).contentShape(.rect) }
                    .buttonStyle(.plain).foregroundStyle(Color.highlight).padding(.trailing, -10)
                    .accessibilityLabel(t("shopping.lineDetails", ["label": .text(item.label)]))
            }
            Hairline()
        }
        .sensoryFeedback(.impact(weight: .light), trigger: checked)
    }
    private var dimmed: Double { checked || item.requiredQty == "0" ? 0.55 : 1 }
    /// "As sold" goes without saying in a shop. The details name it.
    private var state: String? {
        if item.requiredQty == "0" { return t("shopping.covered") }
        return item.manual || item.state == "as_sold" ? nil : Choices.states.contains(item.state) ? t("nutrition.state." + item.state) : item.state
    }
    private var boughtBy: String? { if case .other(let member) = buyer { t("shopping.boughtBy", ["login": .text(member.login)]) } else { nil } }
    /// The tick has the color of whoever bought the item.
    @ViewBuilder private var mark: some View {
        if asks { Text("?").font(.interface(16, .bold)).foregroundStyle(Color.onAccent).frame(width: 26, height: 26).background(Color.accentOrange, in: .circle) }
        else if case .other(let member) = buyer { Avatar(member: member, household: household.id, size: 26) }
        else { Tick(checked: checked) }
    }
}

/// Adds an item from one line. Everything else about it can be said in the form behind the second button.
private struct QuickAdd: View {
    var form: (String) -> Void
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var text = ""
    @State private var work = Work()
    @State private var operation = OperationID()
    @State private var added = 0
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if let error = work.error { ErrorText(error).padding(10).background(Color.page, in: .rect(cornerRadius: .radiusSmall)) }
            HStack(spacing: 6) {
                IconView(.plus, size: 20).foregroundStyle(Color.highlight).accessibilityHidden(true)
                TextField("", text: $text, prompt: Text(t(focused ? "ios.shopping.quickHint" : "ios.shopping.add")).foregroundStyle(Color.muted))
                    .font(.interface(17, .medium)).focused($focused).submitLabel(.done).onSubmit(add).accessibilityLabel(t("ios.shopping.add")).accessibilityIdentifier("quick-add")
                if focused || !text.isEmpty {
                    IconButton(.sliders, t("ios.shopping.more"), size: 19) { form(text); text = ""; focused = false }
                    Button(action: add) { IconView(.check, size: 18).frame(width: 40, height: 40).background(Color.action, in: .circle) }
                        .buttonStyle(.plain).disabled(text.allSatisfy(\.isWhitespace) || work.busy).accessibilityLabel(t("ios.shopping.addNow"))
                }
            }
            .padding(.leading, 18).padding(.trailing, 6).frame(minHeight: 52).glassEffect(.regular.interactive(), in: .capsule)
        }
        .padding(.horizontal, .pagePadding).padding(.bottom, 8).sensoryFeedback(.success, trigger: added)
    }
    private func add() {
        guard let item = QuickItem(text, t.language) else { return }
        let body = Schemas.ManualItemCreate(label: item.label, quantity: item.quantity, unit: item.unit, category: "miscellaneous")
        work.run { try await household.record(Entry(scope: household.scope, operation: operation(body), label: item.label, content: .manualItem(body, checked: false))) } then: {
            text = ""; added += 1; operation = OperationID(); focused = true
            household.connect()
            Task { await household.refresh() }
        }
    }
}
