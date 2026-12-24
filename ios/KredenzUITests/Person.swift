import Foundation

/// Somebody else at the household's table: talks to the test server directly, without the app.
@MainActor final class Person {
    typealias Object = [String: Any]
    private let session = URLSession(configuration: .ephemeral)
    private var root = "", token = ""

    init(_ login: String) async throws {
        _ = try await call("POST", "/sessions", ["login": login])
        let me = try await call("GET", "/me") as! Object
        token = me["csrf_token"] as! String
        root = "/households/" + ((me["households"] as! [Object])[0]["id"] as! String)
    }
    @discardableResult private func call(_ method: String, _ path: String, _ body: Any? = nil) async throws -> Any? {
        var request = URLRequest(url: URL(string: KredenzTestCase.server + "/api/v1" + path)!)
        request.httpMethod = method
        request.setValue(KredenzTestCase.server, forHTTPHeaderField: "Origin")
        request.setValue(token, forHTTPHeaderField: "X-CSRF-Token")
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let (data, response) = try await session.data(for: request), status = (response as! HTTPURLResponse).statusCode
        guard status < 300 else { throw NSError(domain: "\(method) \(path): \(String(decoding: data, as: UTF8.self))", code: status) }
        return data.isEmpty ? nil : try JSONSerialization.jsonObject(with: data, options: .fragmentsAllowed)
    }
    func get(_ path: String) async throws -> Object { try await call("GET", root + path) as! Object }
    func all(_ path: String) async throws -> [Object] { try await call("GET", root + path) as! [Object] }
    @discardableResult func send(_ method: String, _ path: String, _ body: Object? = nil) async throws -> Object { try await call(method, root + path, body) as? Object ?? [:] }

    func confirmedPlan() async throws -> String? { try await all("/plans").first { $0["state"] as? String == "confirmed" }?["id"] as? String }
    func items() async throws -> [Object] {
        guard let plan = try await confirmedPlan() else { return [] }
        return (try await get("/plans/\(plan)/shopping")["sections"] as! [Object]).flatMap { $0["items"] as! [Object] }
    }
}
