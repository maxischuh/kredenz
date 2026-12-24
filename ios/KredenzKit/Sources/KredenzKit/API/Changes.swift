import Foundation

extension API {
    /// Announcements that the list changed elsewhere. Ends when the connection does.
    func changes(household: String) -> AsyncStream<Void> { transport.changes(for: notifications(household: household)) }
}
public extension Transport {
    func changes(for request: URLRequest) -> AsyncStream<Void> { AsyncStream { $0.finish() } }
}
extension URLSession {
    public func changes(for request: URLRequest) -> AsyncStream<Void> {
        struct Message: Decodable { var type: String }
        let socket = webSocketTask(with: request)
        return AsyncStream(bufferingPolicy: .bufferingNewest(1)) { continuation in
            let reading = Task {
                socket.resume()
                while let message = try? await socket.receive() {
                    // Malformed announcements are ignored; HTTP stays authoritative.
                    guard case .string(let text) = message, let value = try? JSONDecoder().decode(Message.self, from: Data(text.utf8)), value.type == "shopping.changed" else { continue }
                    continuation.yield()
                }
                continuation.finish()
            }
            continuation.onTermination = { _ in reading.cancel(); socket.cancel(with: .goingAway, reason: nil) }
        }
    }
}
