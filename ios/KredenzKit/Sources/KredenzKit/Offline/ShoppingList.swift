import Foundation

/// The shared list as this device sees it, including choices that still wait.
extension Household {
    // MARK: What to show

    public var confirmedPlans: [Schemas.PlanSummary] { (plans ?? snapshot?.plans ?? []).filter { $0.state == "confirmed" } }
    /// The chosen week, else the one last seen here, else the newest confirmed one.
    public var planId: String? {
        let plans = confirmedPlans
        return [chosenPlan, snapshot?.value.planId].compactMap(\.self).first { id in plans.contains { $0.id == id } } ?? plans.first?.id
    }
    public var shownList: Shopping? {
        let loaded = list?.planId == planId ? list : snapshot?.value.planId == planId ? snapshot?.value : nil
        return loaded.map { Settle.withAnswers($0, answers) }
    }
    public func isChecked(_ item: ShoppingItem) -> Bool { drafts[item.id] ?? ticks.last { $0.itemId == item.id }?.checked ?? item.checked }
    public func waits(_ item: ShoppingItem) -> Bool { ticks.contains { $0.itemId == item.id } }
    public func waiting(_ item: String) -> [Tick] { ticks.filter { $0.itemId == item } }
    /// Rejected choices that need a person. Those that settle themselves with the next list are only waiting.
    public var questions: [String] {
        let rejected = ticks.filter { $0.status == .conflict }
        guard !rejected.isEmpty else { return [] }
        let value = shownList
        var ids: [String] = []
        for id in rejected.map(\.itemId) where !ids.contains(id) && Settle.decide(waiting(id), value?.item(id), stale: value?.stale ?? false) == .ask { ids.append(id) }
        return ids
    }
    public func choosePlan(_ id: String) { chosenPlan = id; Task { await refresh() } }

    // MARK: Reading

    /// Reads the plans and the list. HTTP stays authoritative; notifications only say when to look.
    public func refresh() async {
        do {
            let plans: [Schemas.PlanSummary] = try await api.get(root + "/plans")
            if self.plans != plans { self.plans = plans }
            guard let planId else { if list != nil { list = nil }; listError = nil; return }
            let list: Shopping = try await api.get(root + "/plans/\(planId)/shopping", .init(live: true))
            guard planId == self.planId else { return }
            await adopt(list)
        } catch is CancellationError {
        } catch {
            if (error as? APIError)?.isPassing != true || shownList == nil { listError = error }
        }
    }
    /// Takes over a list the server just sent, for example after a recalculation.
    public func adopt(_ list: Shopping) async {
        if self.list != list { self.list = list }
        listError = nil
        answers = answers.filter { id, answer in (list.item(id)?.revision).map { $0 < answer.revision } ?? false }
        if list.listId != nil, let plans {
            let snapshot = Snapshot(value: Settle.withAnswers(list, answers), plans: plans, savedAt: .now)
            self.snapshot = snapshot
            do { try await api.store.saveSnapshot(scope, snapshot) } catch { self.error = error }
        }
        await settle(list)
    }
    /// Each newly loaded list settles rejected choices that need no decision. Running only then, and
    /// not when the queue changes, keeps an outdated list from sending the same choice in circles.
    private func settle(_ list: Shopping) async {
        var changed = false
        for (id, group) in Dictionary(grouping: (try? await api.store.ticks(scope)) ?? [], by: \.itemId) where group[0].status == .conflict {
            let item = list.item(id)
            switch Settle.decide(group, item, stale: list.stale) {
            case .drop: changed = (try? await api.store.replace(group)) ?? false || changed
            case .resend: changed = (try? await api.store.replace(group, with: tick(item!, group.last!.checked))) ?? false || changed
            case .ask, .wait: break
            }
        }
        if changed { await loadQueue(); connect() }
    }
    func answer(_ item: ShoppingItem) {
        guard (answers[item.id]?.revision ?? 0) < item.revision else { return }
        answers[item.id] = item
    }

    // MARK: Choosing

    private func tick(_ item: ShoppingItem, _ checked: Bool, before: Bool? = nil, revision: Int? = nil) -> Tick {
        Tick(scope: scope, itemId: item.id, expectedRevision: revision ?? item.revision, checked: checked, seen: .init(item, checked: before))
    }
    /// Taps on one item are saved in order, so a quick second tap counts instead of being ignored.
    public func check(_ item: ShoppingItem, _ checked: Bool) {
        drafts[item.id] = checked
        let before = writing[item.id]
        let task = Task {
            await before?.value
            do {
                let last = try await api.store.ticks(scope).last { $0.itemId == item.id }
                let base = answers[item.id].flatMap { $0.revision > item.revision ? $0 : nil } ?? item
                if (last?.checked ?? base.checked) != checked {
                    try await api.store.add(tick(base, checked, before: last?.checked ?? base.checked, revision: last.map { $0.expectedRevision + 1 }))
                    await loadQueue()
                    connect()
                }
            } catch { self.error = APIError.storage }
        }
        writing[item.id] = task
        Task {
            await task.value
            // Only the newest tap clears what is shown.
            if writing[item.id] == task { writing[item.id] = nil; drafts[item.id] = nil }
        }
    }
    /// Answers a question: keep the own choice or take the shared one.
    public func resolve(_ itemId: String, keepMine: Bool) async {
        do {
            let waiting = try await api.store.ticks(scope).filter { $0.itemId == itemId }
            guard let desired = waiting.last?.checked else { return }
            let item = shownList?.item(itemId)
            let again = keepMine ? item.flatMap { $0.checked == desired ? nil : tick($0, desired) } : nil
            try await api.store.replace(waiting, with: again)
            await loadQueue()
            connect()
        } catch { self.error = APIError.storage }
    }
    /// Calculates the list again from the current plan and stock.
    public func recalculate(store: String?) async throws {
        guard let value = shownList else { return }
        let body = Schemas.RecalculateBody(expectedRevision: value.planRevision, expectedListRevision: value.revision, storeId: store)
        await adopt(try await api.send("POST", root + "/plans/\(value.planId)/shopping/recalculate", body))
        await refresh()
    }
}

public extension Shopping {
    var items: [ShoppingItem] { sections.flatMap(\.items) }
    func item(_ id: String) -> ShoppingItem? {
        for section in sections { if let item = section.items.first(where: { $0.id == id }) { return item } }
        return nil
    }
}
