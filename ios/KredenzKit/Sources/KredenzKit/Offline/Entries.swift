import Foundation

/// A tick waiting to be sent.
public struct Tick: Codable, Hashable, Sendable, Identifiable {
    public enum Status: String, Codable, Sendable { case queued, conflict }
    /// What the person saw when choosing. A choice may only follow an item that still looks like this.
    public struct Seen: Codable, Hashable, Sendable {
        public var label: String, unit: String, quantity: String, needed: String, checked: Bool
        public init(_ item: ShoppingItem, checked: Bool? = nil) {
            label = item.label; unit = item.unit; quantity = item.purchaseQty; needed = item.requiredQty; self.checked = checked ?? item.checked
        }
    }
    public var sequence = 0
    public var scope: String, itemId: String, operation: String, expectedRevision: Int, checked: Bool
    public var attempted = false, status = Status.queued
    public var error: String?, serverRevision: Int?, seen: Seen?
    public var id: Int { sequence }

    public init(sequence: Int = 0, scope: String, itemId: String, operation: String = newID(), expectedRevision: Int, checked: Bool, seen: Seen? = nil) {
        self.sequence = sequence; self.scope = scope; self.itemId = itemId; self.operation = operation
        self.expectedRevision = expectedRevision; self.checked = checked; self.seen = seen
    }
}

public func newID() -> String { UUID().uuidString.lowercased() }

/// One everyday entry recorded on this device and sent later.
public struct Entry: Codable, Hashable, Sendable, Identifiable {
    public enum Content: Codable, Hashable, Sendable {
        case manualItem(Schemas.ManualItemCreate, checked: Bool)
        /// `known` are the own choices this device already knew about; "" stands for none.
        case vote(round: String, recipe: String, choice: String?, known: [String])
        case cooked(plan: String, Schemas.BatchBody)
        case eaten(plan: String, event: String, Schemas.ConsumptionBody)
        case outcome(plan: String, event: String, Schemas.OutcomeBody)
    }
    public var sequence = 0
    public var scope: String
    /// The server stores the result under this ID, so sending the same entry again never records it twice.
    public var operation: String
    /// Stays the same when a conflicting entry is applied again under a new operation ID.
    public var ref: String
    /// The person's own words or the recipe title, shown untranslated.
    public var label: String
    /// Records this entry reads or changes. An unresolved entry holds back later ones that share a record.
    public var touches: [String]
    public var content: Content
    public var attempted = false, status = Tick.Status.queued
    public var error: String?, reasons: [String] = []
    /// The food the server created for a cooked entry.
    public var food: String?
    public var id: String { operation }

    public init(sequence: Int = 0, scope: String, operation: String = newID(), label: String, touches: [String] = [], content: Content) {
        self.sequence = sequence; self.scope = scope; self.operation = operation; ref = operation
        self.label = label; self.touches = touches; self.content = content
    }
    /// Food that was cooked without a connection has no server ID yet.
    public static func localFood(_ ref: String) -> String { "local:" + ref }
    public static func isLocal(_ food: String) -> Bool { food.hasPrefix("local:") }
    /// The key of the text that names the entry.
    public var kind: String {
        switch content { case .manualItem: "manual_item"; case .vote: "vote"; case .cooked: "cooked"; case .eaten: "eaten"; case .outcome: "outcome" }
    }

    /// Entries that may proceed: neither in conflict nor building on one that is.
    public static func runnable(_ entries: [Entry]) -> [Entry] {
        var held = Set<String>()
        return entries.filter { entry in
            guard entry.status == .conflict || !held.isDisjoint(with: entry.touches) else { return true }
            held.formUnion(entry.touches)
            return false
        }
    }
    /// The request that sends this entry, below the household's path.
    var request: (method: String, path: String, body: (any Encodable & Sendable)?) {
        switch content {
        case .manualItem(var body, _): body.clientOperationId = operation; return ("POST", "/shopping-items/manual", body)
        case .cooked(_, var body): body.clientOperationId = operation; return ("POST", "/cooking/batches", body)
        case .eaten(_, let event, var body): body.clientOperationId = operation; return ("POST", "/meal-events/\(event)/consumption", body)
        case .outcome(_, let event, var body): body.clientOperationId = operation; return ("PUT", "/meal-events/\(event)/outcome", body)
        case .vote(let round, let recipe, let choice, _):
            let path = "/rounds/\(round)/votes/\(recipe)"
            return choice.map { ("PUT", path, Schemas.VoteBody(choice: $0)) } ?? ("DELETE", path, nil)
        }
    }
}
