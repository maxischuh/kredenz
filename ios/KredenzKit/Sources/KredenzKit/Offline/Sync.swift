import Foundation

/// The regular exchange with the server: who am I, waiting entries, waiting ticks, then the current list.
extension Household {
    public func start() {
        guard !running else { return connect() }
        running = true
        api.onSaved = { [weak self] in self?.prepareSoon() }
        loop = Task { [weak self] in
            await self?.loadLocal()
            while !Task.isCancelled, let self, self.running {
                self.connect()
                try? await Task.sleep(for: .seconds(self.interval))
            }
        }
    }
    public func stop() {
        running = false
        loop?.cancel(); listener?.cancel(); preparing?.cancel()
        loop = nil; listener = nil; preparing = nil
    }
    func loadLocal() async {
        await loadQueue()
        if snapshot == nil { snapshot = try? await api.store.snapshot(scope) }
    }

    /// `asked` marks a request by hand; the regular exchange stays silent.
    public func connect(asked: Bool = false) {
        guard running else { return }
        if asked { connection.check(); status = .syncing }
        if busy { rerun = true; return }
        busy = true
        Task {
            repeat { rerun = false; await exchange() } while rerun && running
            busy = false
        }
    }
    /// One complete exchange. Tests call it directly.
    func exchange() async {
        let slow = Task { try await Task.sleep(for: .seconds(4)); if !(ticks.isEmpty && entries.isEmpty), !connection.offline { status = .syncing } }
        defer { slow.cancel() }
        do {
            let me: Me = try await api.get("/me", .init(wait: 8))
            guard running else { return }
            guard me.userId == userId, me.households.contains(where: { $0.id == id }) else { return leave(known: true) }
            api.csrf = me.csrfToken
            // Added items first: a tick on one of them becomes an ordinary shopping change.
            let sent = try await transmitEntries()
            try await transmitTicks()
            guard running else { return }
            await loadQueue()
            if connection.offline { status = .offline; return }
            status = .online
            if error != nil { error = nil }
            if sent > 0 { connection.readAgain() }
            await refresh()
            if sent > 0 || Date.now.timeIntervalSince(prepared) > 600 { prepareSoon() }
            listen()
        } catch {
            guard running else { return }
            guard let error = error as? APIError else { return }
            if error.status == 401 { return leave(known: false) }
            status = error.status == 0 ? .offline : .connecting
            self.error = error
        }
    }
    func leave(known: Bool) {
        stop()
        identityChanged(known)
    }
    private func listen() {
        guard listener == nil, running else { return }
        let changes = api.changes(household: id)
        listener = Task { [weak self] in
            for await _ in changes { await self?.refresh() }
            if !Task.isCancelled { self?.listener = nil }
        }
    }

    // MARK: Waiting entries

    private static func later(_ error: APIError) -> Bool {
        error.status < 400 || error.status >= 500 || [401, 408, 429].contains(error.status) || (error.status == 403 && error.code != "VOTER_REQUIRED")
    }
    /// Sends entries one at a time in recorded order. Returns how many the server confirmed.
    func transmitEntries() async throws -> Int {
        var count = 0
        // Read again after every entry: confirming one can complete the content of the next.
        while running, let entry = Entry.runnable(try await api.store.entries(scope)).first {
            guard try await api.store.change(entry.sequence, { $0.attempted = true }) else { return count }
            do {
                let result = try await send(entry)
                guard running else { return count }
                try await api.store.complete(entry, result: result)
                remember(entry, result)
                confirmed(entry)
                await loadQueue()
                count += 1
            } catch let error as APIError {
                guard running else { return count }
                if error.status == 401 { throw error }
                // Uncertain outcomes keep the exact entry; repeating it is safe.
                if Self.later(error) { return count }
                let code = error.code, reasons = error.reasons
                try await api.store.change(entry.sequence) { $0.status = .conflict; $0.error = code; $0.reasons = reasons }
            }
        }
        return count
    }

    // MARK: Waiting ticks

    func transmitTicks() async throws {
        let groups = Dictionary(grouping: try await api.store.ticks(scope), by: \.itemId)
        try await withThrowingTaskGroup(of: Void.self) { group in
            for ticks in groups.values { group.addTask { try await self.transmit(ticks) } }
            try await group.waitForAll()
        }
    }
    /// The ticks of one item in their order. The next one continues from the revision the last one produced.
    private func transmit(_ ticks: [Tick]) async throws {
        var revision: Int?
        for var tick in ticks {
            guard running, tick.status == .queued else { return }
            if !tick.attempted, let revision { tick.expectedRevision = revision }
            tick.attempted = true
            try await api.store.update(tick)
            do {
                let body = Schemas.CheckItemBody(clientOperationId: tick.operation, expectedRevision: tick.expectedRevision, checked: tick.checked)
                let item: ShoppingItem = try await api.send("PATCH", root + "/shopping-items/" + tick.itemId, body, .init(wait: Self.sendWait))
                guard running else { return }
                answer(item)
                try await api.store.removeTick(tick.sequence)
                revision = item.revision
            } catch let error as APIError {
                guard running else { return }
                if error.status == 401 { throw error }
                // Network and server failures keep the exact request for a safe repetition.
                guard (400..<500).contains(error.status), ![403, 429].contains(error.status) else { return }
                tick.status = .conflict
                tick.error = error.status == 404 ? "SHOPPING_ITEM_REMOVED" : error.code
                if case .number(let current)? = error.values["current_revision"] { tick.serverRevision = Int(current) }
                try await api.store.update(tick)
                return
            }
        }
    }

    // MARK: Copies for later

    /// Entries made just now need their results on this device too.
    func prepareSoon() {
        guard preparing == nil, running else { return }
        preparing = Task { [weak self, prepareAfter] in
            try? await Task.sleep(for: .seconds(prepareAfter))
            guard !Task.isCancelled, let self else { return }
            self.preparing = nil
            self.prepared = .now
            do { try await self.prepareOffline() } catch { self.prepared = .distantPast }
        }
    }
    /// Reads what everyday use needs, so the phone holds a current copy before the connection is lost.
    /// Requests run one at a time to leave the server free for the visible screen.
    func prepareOffline() async throws {
        let root = root
        func read<T: Decodable & Sendable>(_ path: String, as type: T.Type = T.self) async throws -> T? {
            guard running, connection.reach == .online else { throw APIError.network }
            do { return try await api.get(root + path) as T }
            catch let error as APIError where error.status != 0 && error.status != 401 { return nil }
        }
        let plans = try await read("/plans", as: [Schemas.PlanSummary].self) ?? []
        _ = try await read("/members", as: [Member].self)
        let batches = try await read("/productions", as: [Batch].self) ?? []
        _ = try await read("/cooking/finished-food", as: [Food].self)
        _ = try await read("/lots", as: [Lot].self)
        let monday = Format.monday(zone: timezone)
        let current = plans.filter { $0.state == "confirmed" && $0.weekStart >= monday }.suffix(3)
        var ids: [String] = []
        for id in plans.prefix(1).map(\.id) + current.map(\.id) where !ids.contains(id) { ids.append(id) }
        for id in ids {
            guard let plan = try await read("/plans/" + id, as: Plan.self) else { continue }
            if plan.meals.contains(where: { $0.recipeVersionId != nil }) { _ = try await read("/plans/\(id)/recipes", as: [RecipeDetail].self) }
            guard plan.state == "confirmed" else { continue }
            _ = try await read("/plans/\(id)/outcomes", as: [Outcome].self)
            for production in Set(plan.meals.map(\.productionId)) where batches.contains(where: { $0.id == production && $0.actualPortions == nil }) {
                _ = try await read("/productions/\(production)/cooking-inputs", as: Schemas.CookingInputsView.self)
            }
        }
        for week in [monday, Format.adding(7, to: monday)] { _ = try await read("/rounds/week?week_start=" + week, as: Schemas.VotingWeek.self) }
        _ = try await read("/recipes?limit=100", as: Schemas.RecipeList.self)
        try await api.store.trimCopies(scope)
    }
}
