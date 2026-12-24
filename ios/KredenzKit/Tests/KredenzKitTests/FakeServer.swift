import Foundation
@testable import KredenzKit

/// A small Kredenz in memory. It can be away, and it can lose an answer after doing the work.
actor FakeServer: Transport {
    nonisolated(unsafe) static let me: [String: Any] = ["user_id": "u", "csrf_token": "csrf", "login": "alex", "avatar": ["color": "orange", "picture_id": NSNull()], "taken_colors": [], "ui_language": "de",
                                    "households": [["id": "h", "name": "Home", "timezone": "Europe/Berlin", "demo": false]]]
    var away = false, loseAnswers = 0, unknownUser = false, proxyError = false
    var item: [String: Any], stale = false
    var operations: [String: Data] = [:]
    /// Writes that had an effect, in order.
    var effects: [String] = []
    var requests: [URLRequest] = []
    var ownChoices: [[String: Any]] = []
    var foodRevision = 1
    var draft = Fixtures.plan([])

    init() { item = Fixtures.item }

    func set(away: Bool? = nil, loseAnswers: Int? = nil, unknownUser: Bool? = nil, proxyError: Bool? = nil) {
        if let away { self.away = away }
        if let loseAnswers { self.loseAnswers = loseAnswers }
        if let unknownUser { self.unknownUser = unknownUser }
        if let proxyError { self.proxyError = proxyError }
    }
    func change(_ changes: [String: Any]) { item.merge(changes) { _, new in new }; item["revision"] = item["revision"] as! Int + 1 }
    func vote(_ choice: String, for recipe: String) { ownChoices = [["dish_type": "main", "recipe": Self.card(recipe), "choice": choice]] }
    func set(draft: Plan) { self.draft = draft }
    var checked: Bool { item["checked"] as! Bool }

    static func card(_ id: String) -> Any { try! JSONSerialization.jsonObject(with: JSONEncoder().encode(Fixtures.card(id))) }
    static func error(_ code: String, _ params: [String: Any] = [:]) -> Any { ["error": ["code": code, "field": NSNull(), "params": params, "message": code]] }

    func data(for request: URLRequest) async throws -> (Data, URLResponse) {
        requests.append(request)
        if away { throw URLError(.cannotConnectToHost) }
        if proxyError { return (Data("<html>".utf8), HTTPURLResponse(url: request.url!, statusCode: 502, httpVersion: nil, headerFields: nil)!) }
        let (status, value) = answer(request)
        if request.httpMethod != "GET", loseAnswers > 0 { loseAnswers -= 1; throw URLError(.networkConnectionLost) }
        let data = value is NSNull ? Data() : try JSONSerialization.data(withJSONObject: value, options: .fragmentsAllowed)
        return (data, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }
    private func json(_ value: some Encodable) -> Any { try! JSONSerialization.jsonObject(with: JSONEncoder().encode(value)) }
    private func answer(_ request: URLRequest) -> (Int, Any) {
        let path = request.url!.path().replacing("/api/v1", with: ""), method = request.httpMethod!
        let body = request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
        if method != "GET", request.value(forHTTPHeaderField: "Origin") != "http://nas.local:8080" { return (403, Self.error("ORIGIN_NOT_ALLOWED")) }
        if path == "/users" { return (200, [["user_id": "u", "login": "alex", "demo": false]]) }
        if path == "/sessions" { unknownUser = false; return (200, ["user_id": "u", "csrf_token": "csrf"]) }
        if unknownUser { return (401, Self.error("AUTH_REQUIRED")) }
        if method != "GET", request.value(forHTTPHeaderField: "X-CSRF-Token") != "csrf" { return (403, Self.error("CSRF_INVALID")) }
        if path == "/sessions/current" { unknownUser = true; return (204, NSNull()) }
        let operation = body["client_operation_id"] as? String
        if let operation, let earlier = operations[operation] { return (200, try! JSONSerialization.jsonObject(with: earlier)) }
        func done(_ effect: String, _ value: Any) -> (Int, Any) {
            effects.append(effect)
            if let operation { operations[operation] = try! JSONSerialization.data(withJSONObject: value) }
            return (200, value)
        }
        switch (method, path) {
        case ("GET", "/me"): return (200, Self.me)
        case ("GET", "/households/h/plans"):
            return (200, [["id": "p", "revision": 1, "input_revision": 1, "week_start": "2027-01-04", "state": "confirmed", "based_on_plan_id": NSNull(), "round_id": NSNull()]])
        case ("GET", "/households/h/plans/p/shopping"):
            return (200, ["list_id": "l", "revision": 1, "plan_id": "p", "plan_revision": 1, "store_id": NSNull(), "stale": stale, "scope": "food_and_manual_items",
                          "sections": [["id": NSNull(), "code": "miscellaneous", "label": NSNull(), "items": [item]]], "conflicts": [], "components": []])
        case ("PATCH", "/households/h/shopping-items/a"):
            let revision = item["revision"] as! Int
            guard body["expected_revision"] as? Int == revision else { return (409, Self.error("REVISION_CONFLICT", ["current_revision": revision])) }
            change(["checked": body["checked"]!])
            return done("tick \(body["checked"] as! Bool)", item)
        case ("POST", "/households/h/shopping-items/manual"):
            change(["label": body["label"]!])
            return done("add \(body["label"]!)", item)
        case ("POST", "/households/h/cooking/batches"):
            return done("cook", ["id": "b", "production_id": "A", "component_version_id": NSNull(), "actual_quantity": "4", "unit": "count", "food_id": "food-1", "lot_id": NSNull()])
        case ("POST", "/households/h/meal-events/e/consumption"): return done("eat \(body["food_id"]!)", ["ok": true])
        case ("GET", "/households/h/rounds/r"):
            return (200, ["id": "r", "revision": 1, "week_start": "2027-01-04", "state": "open", "membership_ids": ["m"], "eligible": true, "status": "open", "remaining": ["least": 1, "most": 1], "queue": [],
                          "groups": [], "own_choices": ownChoices, "progress": ["complete": false, "waiting_for": []], "more_available": false])
        case ("GET", "/households/h/rounds/week"):
            return (200, ["week_start": "2027-01-04", "goals": [], "swipes": ["least": 1, "most": 1], "without_servings": 0, "plan": NSNull(), "round": answer(URLRequest(url: URL(string: "http://nas.local:8080/api/v1/households/h/rounds/r")!)).1])
        case ("GET", "/households/h/plans/plan"): return (200, json(draft))
        case ("PATCH", "/households/h/plans/plan"):
            guard body["expected_revision"] as? Int == draft.revision else { return (409, Self.error("STALE_REVISION")) }
            for meal in body["meals"] as? [[String: Any]] ?? [] {
                draft.meals[draft.meals.firstIndex { $0.id == meal["id"] as? String }!].localDate = meal["local_date"] as! String
            }
            draft.revision += 1
            return done("plan \(draft.revision)", json(draft))
        case ("PUT", _) where path.hasPrefix("/households/h/rounds/r/votes/"):
            vote(body["choice"] as! String, for: request.url!.lastPathComponent)
            return done("vote \(body["choice"]!)", ["ok": true])
        default: return (404, Self.error("NOT_FOUND"))
        }
    }
}

@MainActor struct Phone {
    let store: Store, api: API, home: Household, server: FakeServer
    init(_ server: FakeServer = FakeServer(), store: Store? = nil) throws {
        self.server = server
        self.store = try store ?? Store.open(inMemory: true)
        api = API(server: Server("http://nas.local:8080")!, connection: Connection(), store: self.store, transport: server)
        api.csrf = "csrf"
        api.scopes = ["h": "u:h"]
        home = Household(id: "h", userId: "u", timezone: "Europe/Berlin", api: api)
        // The tests start each exchange themselves.
        home.running = true
        home.busy = true
        home.prepared = .now
    }
    func exchange(_ times: Int = 1) async { for _ in 0..<times { home.running = true; await home.exchange(); home.preparing?.cancel() } }
    var item: ShoppingItem { home.shownList!.items[0] }
    /// Ticks and waits until the choice is saved.
    func check(_ value: Bool) async { home.check(item, value); await home.writing["a"]?.value; for _ in 0..<5 { await Task.yield() } }
}
