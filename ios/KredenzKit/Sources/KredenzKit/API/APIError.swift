import Foundation

/// A stable code from the server, or one of this app's own with status 0. Never shown untranslated.
public struct APIError: Error, Hashable, Sendable {
    public var status: Int, code: String, values: TextValues = [:]
    /// Codes from a list-valued `reasons` parameter.
    public var reasons: [String] = []

    public init(_ status: Int, _ code: String, values: TextValues = [:], reasons: [String] = []) {
        self.status = status; self.code = code; self.values = values; self.reasons = reasons
    }
    public static let network = APIError(0, "NETWORK_ERROR")
    public static let storage = APIError(0, "LOCAL_STORAGE_FAILED")
    /// The answer did not have the expected form.
    public static let mismatch = APIError(422, "IOS_UPDATE_NEEDED")

    /// The server or the connection will recover by itself.
    public var isPassing: Bool { (status == 0 || status >= 500) && code != Self.storage.code }

    private struct Envelope: Decodable {
        struct Detail: Decodable { var code: String?; var params: [String: Value]? }
        enum Value: Decodable {
            case text(String), number(Double), list([String]), other
            init(from decoder: any Decoder) throws {
                let container = try decoder.singleValueContainer()
                if let value = try? container.decode(String.self) { self = .text(value) }
                else if let value = try? container.decode(Double.self) { self = .number(value) }
                else if let value = try? container.decode([String].self) { self = .list(value) }
                else { self = .other }
            }
        }
        var error: Detail?
    }
    /// Nil if the body is not one of Kredenz's error answers.
    static func read(_ status: Int, _ body: Data) -> APIError? {
        guard let detail = (try? JSONDecoder().decode(Envelope.self, from: body))?.error else { return nil }
        var error = APIError(status, detail.code ?? "unknown")
        for (name, value) in detail.params ?? [:] {
            switch value {
            case .text(let text): error.values[name] = .text(text)
            case .number(let number): error.values[name] = .number(number)
            case .list(let list): if name == "reasons" { error.reasons = list }
            case .other: break
            }
        }
        return error
    }
}
