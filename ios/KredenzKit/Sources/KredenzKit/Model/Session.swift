import Foundation
import Network
import Observation

/// Which server, which user and which household this phone shows.
@MainActor @Observable public final class Session {
    public enum Phase: Sendable { case server, loading, users, ready }

    public private(set) var phase = Phase.loading
    public private(set) var server: Server?
    public private(set) var me: Me?
    public private(set) var household: Household?
    public private(set) var error: (any Error)?
    public private(set) var language: Language
    public private(set) var api: API?
    public let connection = Connection()

    @ObservationIgnored private let store: Store
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let transport: any Transport
    @ObservationIgnored private var generation = 0
    @ObservationIgnored private var active = false
    @ObservationIgnored private var refreshing: Task<Void, Never>?
    @ObservationIgnored private let monitor = NWPathMonitor()

    public init(store: Store, defaults: UserDefaults = .standard, transport: any Transport = API.session()) {
        self.store = store; self.defaults = defaults; self.transport = transport
        language = defaults.string(forKey: "language").flatMap(Language.init) ?? (Locale.preferredLanguages.first?.hasPrefix("de") == true ? .de : .en)
        monitor.pathUpdateHandler = { [weak self] path in
            let usable = path.status == .satisfied
            Task { @MainActor in self?.network(usable) }
        }
        monitor.start(queue: .main)
    }
    deinit { monitor.cancel() }

    private func network(_ usable: Bool) {
        if usable { connection.check(); if active { household?.connect() } } else { connection.unreachable() }
    }
    public func text(_ key: String, _ values: TextValues = [:]) -> String { Texts.text(key, values, language) }

    // MARK: Server

    /// Opens what this phone showed last.
    public func open() async {
        guard let server = defaults.string(forKey: "server").flatMap(Server.init) else { phase = .server; return }
        use(server)
        await load()
    }
    private func use(_ server: Server) {
        self.server = server
        api = API(server: server, connection: connection, store: store, transport: transport)
    }
    /// Checks an address and keeps it if Kredenz answers there.
    public func connect(_ address: String) async throws {
        guard let server = Server(address) else { throw APIError(422, "IOS_SERVER_INVALID") }
        let candidate = API(server: server, connection: connection, store: store, transport: transport)
        do { let _: [Schemas.UserResult] = try await candidate.get("/users", .init(wait: 8)) }
        catch let error as APIError { throw APIError(error.status, error.status == 0 ? "IOS_SERVER_UNREACHABLE" : "IOS_SERVER_UNKNOWN") }
        // Entries of another server would never find their records.
        if let old = defaults.string(forKey: "server"), old != server.origin { try await store.eraseAll() }
        defaults.set(server.origin, forKey: "server")
        use(server)
        if let user = Server.user(in: address) { do { try await choose(user); return } catch { self.error = error } }
        await load()
    }
    public func changeServer() { close(); phase = .server }
    private func close() {
        generation += 1
        household?.stop()
        household = nil; me = nil
    }

    // MARK: User

    /// Asks the server who this is. Without an answer, the user this phone knows continues with saved data.
    private func load() async {
        guard let api else { return }
        let expected = generation
        let login = defaults.string(forKey: "user")
        var remembered: Me?
        if me == nil, let login, let kept = try? await store.copy(Self.sessions, login) { remembered = try? JSONDecoder().decode(Me.self, from: kept.value) }
        do {
            let me: Me
            do { me = try await api.get("/me", .init(wait: remembered == nil ? 8 : 2.5)) }
            // The cookie is gone, but this phone knows its user.
            catch let error as APIError where error.status == 401 && login != nil { me = try await signIn(login!, api) }
            guard expected == generation else { return }
            await adopt(me)
        } catch let error as APIError {
            guard expected == generation else { return }
            if error.status == 401 || error.code == "USER_NOT_FOUND" { askUser(error.code == "AUTH_REQUIRED" ? nil : error) }
            else if me != nil { return }
            else if error.status == 0, let remembered { await adopt(remembered, remember: false) }
            else { self.error = error; phase = login == nil ? .users : .loading }
        } catch { return }
    }
    private static let sessions = "session"
    private func signIn(_ login: String, _ api: API) async throws -> Me {
        let _: Schemas.SessionResult = try await api.send("POST", "/sessions", Schemas.LoginInput(login: login), .init(wait: 8))
        do { return try await api.get("/me", .init(wait: 8)) }
        catch let error as APIError where error.status == 401 { throw APIError(401, "SELECTION_NOT_SAVED") }
    }
    private func askUser(_ error: (any Error)?) {
        close()
        defaults.removeObject(forKey: "user")
        self.error = error
        phase = .users
    }
    public func users() async throws -> [Schemas.UserResult] {
        guard let api else { return [] }
        return try await api.get("/users", .init(wait: 8))
    }
    public func choose(_ login: String) async throws {
        guard let api else { return }
        generation += 1
        let expected = generation
        let me = try await signIn(login, api)
        if expected == generation { await adopt(me) }
    }
    public func leaveUser() async throws {
        do { try await api?.send("DELETE", "/sessions/current") }
        catch let error as APIError where error.status == 401 {}
        askUser(nil)
    }
    private func adopt(_ me: Me, remember: Bool = true) async {
        guard let api else { return }
        if remember {
            if let value = try? JSONEncoder().encode(me) { try? await store.saveCopy(Self.sessions, me.login, value) }
            try? await store.keepOnly(Set(me.households.map { Store.scope(user: me.userId, household: $0.id) }), of: me.userId)
        }
        defaults.set(me.login, forKey: "user")
        if self.me != me { self.me = me }
        error = nil
        api.csrf = me.csrfToken
        api.scopes = Dictionary(uniqueKeysWithValues: me.households.map { ($0.id, Store.scope(user: me.userId, household: $0.id)) })
        if let own = Language(rawValue: me.uiLanguage), own != language { language = own; defaults.set(own.rawValue, forKey: "language") }
        let wanted = household?.userId == me.userId ? household?.id : defaults.string(forKey: "household")
        open(me.households.first { $0.id == wanted } ?? me.households.first, me)
        phase = .ready
    }
    private func open(_ value: Schemas.HouseholdResult?, _ me: Me) {
        if let household, household.id == value?.id, household.userId == me.userId {
            household.timezone = value!.timezone
            if active { household.start() }
            return
        }
        household?.stop()
        connection.forgetCopies()
        household = value.map { Household(id: $0.id, userId: me.userId, timezone: $0.timezone, api: api!) }
        household?.identityChanged = { [weak self] _ in self?.refresh() }
        defaults.set(value?.id, forKey: "household")
        if active { household?.start() }
    }
    public func select(_ household: String) {
        guard let me, let value = me.households.first(where: { $0.id == household }) else { return }
        open(value, me)
    }
    /// Reads the user again, for example after a change to the picture.
    public func refresh() {
        guard refreshing == nil, phase != .server else { return }
        refreshing = Task { await load(); refreshing = nil }
    }
    public func reload() async { await load() }
    /// Entries and ticks of this user that no server has yet.
    public func unsent() async -> Int {
        guard let me else { return 0 }
        return (try? await store.unsent(user: me.userId)) ?? 0
    }
    public func retry() async { error = nil; connection.check(); await load() }

    /// The app is in front, or not.
    public func activate(_ active: Bool) {
        guard self.active != active else { return }
        self.active = active
        if active { connection.check(); household?.start(); if phase == .ready { refresh() } } else { household?.stop() }
    }
    public func setLanguage(_ language: Language) async throws {
        let before = self.language
        self.language = language
        defaults.set(language.rawValue, forKey: "language")
        guard me != nil, let api else { return }
        do {
            let saved: Schemas.LanguageResult = try await api.send("PATCH", "/me", Schemas.LanguageInput(uiLanguage: language.rawValue))
            me?.uiLanguage = saved.uiLanguage
        } catch { self.language = before; defaults.set(before.rawValue, forKey: "language"); throw error }
    }
}
