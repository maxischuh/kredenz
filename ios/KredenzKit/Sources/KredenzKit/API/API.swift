import Foundation

/// How requests travel. Tests replace it.
public protocol Transport: Sendable {
    func data(for request: URLRequest) async throws -> (Data, URLResponse)
    /// Yields whenever the server announces a changed shopping list.
    func changes(for request: URLRequest) -> AsyncStream<Void>
}
extension URLSession: Transport {
    public func data(for request: URLRequest) async throws -> (Data, URLResponse) { try await data(for: request, delegate: nil) }
}

/// The address of one Kredenz server, such as http://nas.local:8080.
public struct Server: Hashable, Sendable, Codable {
    public let origin: String
    /// A personal link may name the user: http://nas.local:8080/?user=alex.
    public init?(_ text: String) {
        var text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.contains("://") { text = "http://" + text }
        guard let parts = URLComponents(string: text), let scheme = parts.scheme?.lowercased(), ["http", "https"].contains(scheme),
              let host = parts.percentEncodedHost?.lowercased(), !host.isEmpty else { return nil }
        // The way a browser writes an origin, because the server compares it exactly.
        let standard = scheme == "http" ? 80 : 443
        origin = scheme + "://" + host + (parts.port.flatMap { $0 == standard ? nil : ":\($0)" } ?? "")
    }
    public static func user(in text: String) -> String? {
        URLComponents(string: text.trimmingCharacters(in: .whitespacesAndNewlines))?.queryItems?.first { $0.name == "user" }?.value.flatMap { $0.isEmpty ? nil : $0 }
    }
    public var url: URL { URL(string: origin)! }
    var secure: Bool { origin.hasPrefix("https") }
}

/// Speaks HTTP with Kredenz, as `docs/API.md` describes it. Knows no screens.
///
/// Reads of household data are saved on the device as they are answered and come from there when the server does not.
@MainActor public final class API {
    public struct Options: Sendable {
        /// The longest wait for an answer.
        public var wait: Double?
        /// Never answer from the copy on this device.
        public var live = false
        public init(wait: Double? = nil, live: Bool = false) { self.wait = wait; self.live = live }
    }
    static let shortWait = 2.5, longWait = 20.0

    public let server: Server
    public let connection: Connection
    let store: Store
    let transport: any Transport
    public var csrf: String?
    /// The user whose private data may be kept, with their households.
    var scopes: [String: String] = [:]
    /// Called after a change to household data was saved.
    var onSaved: () -> Void = {}

    public init(server: Server, connection: Connection, store: Store, transport: any Transport) {
        self.server = server; self.connection = connection; self.store = store; self.transport = transport
    }
    /// Keeps the session cookie between starts, but no answers.
    public static func session() -> URLSession {
        let configuration = URLSessionConfiguration.default
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.waitsForConnectivity = false
        configuration.httpCookieAcceptPolicy = .always
        return URLSession(configuration: configuration)
    }

    // Household data that stays readable without a connection. Settings and the shopping list are absent
    // on purpose; the list has its own snapshot.
    private static let readable = try! NSRegularExpression(pattern: #"^/households/([^/]+)(/(?:plans(?:/[^/?]+(?:/(?:outcomes|recipes))?)?|members|productions(?:/[^/]+/cooking-inputs)?|cooking/finished-food|lots|rounds(?:/week\?week_start=[\d-]+|/[^/?]+(?:/recipes/[^/?]+)?)?|recipes(?:/[^/?]+|\?limit=100)?))$"#)
    private func copy(of path: String) -> (scope: String, path: String)? {
        guard let match = Self.readable.firstMatch(in: path, range: NSRange(path.startIndex..., in: path)),
              let household = Range(match.range(at: 1), in: path), let local = Range(match.range(at: 2), in: path),
              let scope = scopes[String(path[household])] else { return nil }
        return (scope, String(path[local]))
    }

    public func request(_ path: String, method: String = "GET") -> URLRequest {
        var request = URLRequest(url: URL(string: server.origin + "/api/v1" + path)!)
        request.httpMethod = method
        request.setValue(server.origin, forHTTPHeaderField: "Origin")
        if method != "GET", let csrf { request.setValue(csrf, forHTTPHeaderField: "X-CSRF-Token") }
        return request
    }

    private func exchange(_ request: URLRequest, wait: Double?, fallback: Bool) async throws -> Data {
        var request = request
        // The task below ends the wait; the system's own limit must not come first.
        request.timeoutInterval = 300
        let transport = transport, sent = request
        let work = Task { try await transport.data(for: sent) }
        // Requests can hang for minutes when the VPN is off, so waiting has its own limit.
        let limit = wait.map { seconds in Task { try await Task.sleep(for: .seconds(seconds)); work.cancel() } }
        let lost = fallback ? connection.whenLost { work.cancel() } : nil
        defer { limit?.cancel(); if let lost { connection.forget(lost) } }
        let data: Data, response: URLResponse
        do { (data, response) = try await withTaskCancellationHandler { try await work.value } onCancel: { work.cancel() } }
        catch {
            if Task.isCancelled { throw CancellationError() }
            connection.unreachable()
            throw APIError.network
        }
        if Task.isCancelled { throw CancellationError() }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        let failure = (200..<300).contains(status) ? nil : APIError.read(status, data)
        // A proxy answering for an unavailable server is not a connection to Kredenz.
        if [502, 503, 504].contains(status), failure == nil { connection.unreachable(); throw APIError.network }
        connection.reached()
        if (200..<300).contains(status) { return data }
        throw failure ?? APIError(status, "unknown")
    }

    @concurrent private nonisolated static func decode<T: Decodable & Sendable>(_ data: Data) async throws -> T {
        do { return try JSONDecoder().decode(T.self, from: data) } catch { throw APIError.mismatch }
    }

    public func get<T: Decodable & Sendable>(_ path: String, _ options: Options = .init()) async throws -> T {
        guard !options.live, let copy = copy(of: path) else {
            return try await Self.decode(exchange(request(path), wait: options.wait ?? Self.longWait, fallback: false))
        }
        let saved = (try? await store.hasCopy(copy.scope, copy.path)) ?? false
        if !connection.offline {
            do {
                let wait = options.wait ?? (saved && connection.reach == .checking ? Self.shortWait : Self.longWait)
                let data = try await exchange(request(path), wait: wait, fallback: saved)
                let value: T = try await Self.decode(data)
                connection.usedCopy(copy.path, nil)
                try? await store.saveCopy(copy.scope, copy.path, data)
                return value
            } catch let error as APIError where error.status == 0 && saved { /* Answer from the copy. */ }
        }
        guard saved, let kept = try? await store.copy(copy.scope, copy.path) else { throw APIError(0, "OFFLINE_NOT_SAVED") }
        try Task.checkCancellation()
        let value: T = try await Self.decode(kept.value)
        connection.usedCopy(copy.path, kept.savedAt)
        return value
    }

    @discardableResult
    public func raw(_ method: String, _ path: String, body: Data? = nil, type: String = "application/json", _ options: Options = .init()) async throws -> Data {
        // Find out first, so an entry is never sent into a connection known to be lost.
        if connection.offline, path.hasPrefix("/households/") { _ = try await exchange(request("/me"), wait: Self.shortWait, fallback: false) }
        var request = request(path, method: method)
        request.httpBody = body
        if body != nil { request.setValue(type, forHTTPHeaderField: "Content-Type") }
        let data = try await exchange(request, wait: options.wait, fallback: false)
        if path.hasPrefix("/households/"), !path.contains("/shopping-items/") { onSaved() }
        return data
    }
    public func send<T: Decodable & Sendable>(_ method: String, _ path: String, _ body: (any Encodable & Sendable)? = nil, _ options: Options = .init()) async throws -> T {
        try await Self.decode(raw(method, path, body: body.map { try JSONEncoder().encode($0) }, options))
    }
    public func send(_ method: String, _ path: String, _ body: (any Encodable & Sendable)? = nil, _ options: Options = .init()) async throws {
        try await raw(method, path, body: body.map { try JSONEncoder().encode($0) }, options)
    }
    /// Bytes of a picture. `url` is the path the server names, such as /api/v1/households/…/media/….
    public func picture(_ url: String) async throws -> Data {
        var request = URLRequest(url: URL(string: server.origin + url)!)
        request.setValue(server.origin, forHTTPHeaderField: "Origin")
        return try await exchange(request, wait: Self.longWait, fallback: true)
    }
    public func notifications(household: String) -> URLRequest {
        var request = request("/households/\(household)/shopping/notifications")
        request.url = URL(string: (server.secure ? "wss" : "ws") + request.url!.absoluteString.drop { $0 != ":" })
        return request
    }
}
