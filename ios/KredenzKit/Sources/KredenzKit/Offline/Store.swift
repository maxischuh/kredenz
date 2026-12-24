import Foundation
import SwiftData

@Model final class CopyRecord {
    #Unique<CopyRecord>([\.key])
    var key: String
    var scope: String
    var path: String
    var value: Data
    var savedAt: Date
    init(scope: String, path: String, value: Data, savedAt: Date) { key = scope + "|" + path; self.scope = scope; self.path = path; self.value = value; self.savedAt = savedAt }
}
@Model final class TickRecord {
    #Unique<TickRecord>([\.sequence])
    var sequence: Int
    var scope: String
    var value: Data
    init(sequence: Int, scope: String, value: Data) { self.sequence = sequence; self.scope = scope; self.value = value }
}
@Model final class EntryRecord {
    #Unique<EntryRecord>([\.sequence])
    var sequence: Int
    var scope: String
    var value: Data
    init(sequence: Int, scope: String, value: Data) { self.sequence = sequence; self.scope = scope; self.value = value }
}

public struct Copy: Sendable { public var value: Data, savedAt: Date }
/// The list as last seen on this device, with the plans it belongs to.
public struct Snapshot: Codable, Sendable { public var value: Shopping, plans: [Schemas.PlanSummary], savedAt: Date }

/// Private data on this device, separated by user and household. A scope is "user:household".
@ModelActor public actor Store {
    static let keptCopies = 300
    static let snapshotPath = "snapshot"

    public static func open(inMemory: Bool = false) throws -> Store {
        let schema = Schema([CopyRecord.self, TickRecord.self, EntryRecord.self])
        return Store(modelContainer: try ModelContainer(for: schema, configurations: ModelConfiguration("kredenz", schema: schema, isStoredInMemoryOnly: inMemory)))
    }
    public static func scope(user: String, household: String) -> String { user + ":" + household }

    /// All or nothing, like a database transaction.
    private func write<T>(_ work: () throws -> T) throws -> T {
        do { let result = try work(); try modelContext.save(); return result }
        catch { modelContext.rollback(); throw APIError.storage }
    }

    // MARK: Copies of answers

    private func record(_ scope: String, _ path: String) throws -> CopyRecord? {
        let key = scope + "|" + path
        return try modelContext.fetch(FetchDescriptor<CopyRecord>(predicate: #Predicate { $0.key == key })).first
    }
    func hasCopy(_ scope: String, _ path: String) throws -> Bool {
        let key = scope + "|" + path
        return try modelContext.fetchCount(FetchDescriptor<CopyRecord>(predicate: #Predicate { $0.key == key })) > 0
    }
    func copy(_ scope: String, _ path: String) throws -> Copy? { try record(scope, path).map { Copy(value: $0.value, savedAt: $0.savedAt) } }
    func saveCopy(_ scope: String, _ path: String, _ value: Data, at date: Date = .now) throws {
        try write {
            if let old = try record(scope, path) { old.value = value; old.savedAt = date }
            else { modelContext.insert(CopyRecord(scope: scope, path: path, value: value, savedAt: date)) }
        }
    }
    /// Forgets the oldest copies so the storage stays bounded.
    func trimCopies(_ scope: String, keep: Int = keptCopies) throws {
        let snapshot = Self.snapshotPath
        try write {
            let rows = try modelContext.fetch(FetchDescriptor<CopyRecord>(predicate: #Predicate { $0.scope == scope && $0.path != snapshot }, sortBy: [SortDescriptor(\.savedAt, order: .reverse)]))
            rows.dropFirst(keep).forEach(modelContext.delete)
        }
    }
    func snapshot(_ scope: String) throws -> Snapshot? { try copy(scope, Self.snapshotPath).flatMap { try? JSONDecoder().decode(Snapshot.self, from: $0.value) } }
    func saveSnapshot(_ scope: String, _ value: Snapshot) throws { try saveCopy(scope, Self.snapshotPath, JSONEncoder().encode(value), at: value.savedAt) }

    /// Drops what belongs to households the user has left. Other users keep their unsent entries.
    func keepOnly(_ scopes: Set<String>, of user: String) throws {
        let prefix = user + ":"
        try write {
            for row in try modelContext.fetch(FetchDescriptor<CopyRecord>(predicate: #Predicate { $0.scope.starts(with: prefix) })) where !scopes.contains(row.scope) { modelContext.delete(row) }
            for row in try modelContext.fetch(FetchDescriptor<TickRecord>(predicate: #Predicate { $0.scope.starts(with: prefix) })) where !scopes.contains(row.scope) { modelContext.delete(row) }
            for row in try modelContext.fetch(FetchDescriptor<EntryRecord>(predicate: #Predicate { $0.scope.starts(with: prefix) })) where !scopes.contains(row.scope) { modelContext.delete(row) }
        }
    }
    /// Everything, for a change to another server.
    public func eraseAll() throws {
        try write {
            try modelContext.delete(model: CopyRecord.self)
            try modelContext.delete(model: TickRecord.self)
            try modelContext.delete(model: EntryRecord.self)
        }
    }
    /// Ticks and entries of a user that have not been sent, in all households.
    public func unsent(user: String) throws -> Int {
        let prefix = user + ":"
        return try modelContext.fetchCount(FetchDescriptor<TickRecord>(predicate: #Predicate { $0.scope.starts(with: prefix) }))
            + modelContext.fetchCount(FetchDescriptor<EntryRecord>(predicate: #Predicate { $0.scope.starts(with: prefix) }))
    }
    public func unsentInTotal() throws -> Int {
        try modelContext.fetchCount(FetchDescriptor<TickRecord>()) + modelContext.fetchCount(FetchDescriptor<EntryRecord>())
    }

    // MARK: Ticks

    private func tickRows(_ scope: String) throws -> [TickRecord] {
        try modelContext.fetch(FetchDescriptor<TickRecord>(predicate: #Predicate { $0.scope == scope }, sortBy: [SortDescriptor(\.sequence)]))
    }
    private func tickRow(_ sequence: Int) throws -> TickRecord? {
        try modelContext.fetch(FetchDescriptor<TickRecord>(predicate: #Predicate { $0.sequence == sequence })).first
    }
    private func insert(_ tick: Tick) throws {
        var newest = FetchDescriptor<TickRecord>(sortBy: [SortDescriptor(\.sequence, order: .reverse)])
        newest.fetchLimit = 1
        var tick = tick
        tick.sequence = try max(modelContext.fetch(newest).first?.sequence ?? 0, lastTick) + 1
        lastTick = tick.sequence
        modelContext.insert(TickRecord(sequence: tick.sequence, scope: tick.scope, value: try JSONEncoder().encode(tick)))
    }
    // Numbers are never used twice, so a late answer cannot meet another tick.
    private var lastTick = 0, lastEntry = 0

    func ticks(_ scope: String) throws -> [Tick] { try tickRows(scope).map { try JSONDecoder().decode(Tick.self, from: $0.value) } }
    func add(_ tick: Tick) throws { try write { try insert(tick) } }
    /// Changes a tick that still waits.
    func update(_ tick: Tick) throws { try write { try tickRow(tick.sequence)?.value = JSONEncoder().encode(tick) } }
    func removeTick(_ sequence: Int) throws { try write { try tickRow(sequence).map(modelContext.delete) } }
    /// Replaces all waiting ticks of an item in one step, or removes them without a replacement.
    /// Does nothing and reports false if they changed since they were read.
    @discardableResult
    func replace(_ read: [Tick], with replacement: Tick? = nil) throws -> Bool {
        guard let first = read.first else { return false }
        return try write {
            let current = try ticks(first.scope).filter { $0.itemId == first.itemId }
            guard current.map(\.sequence) == read.map(\.sequence) else { return false }
            for tick in current { try tickRow(tick.sequence).map(modelContext.delete) }
            if let replacement { try insert(replacement) }
            return true
        }
    }

    // MARK: Entries

    private func entryRow(_ sequence: Int) throws -> EntryRecord? {
        try modelContext.fetch(FetchDescriptor<EntryRecord>(predicate: #Predicate { $0.sequence == sequence })).first
    }
    func entries(_ scope: String) throws -> [Entry] {
        try modelContext.fetch(FetchDescriptor<EntryRecord>(predicate: #Predicate { $0.scope == scope }, sortBy: [SortDescriptor(\.sequence)]))
            .map { try JSONDecoder().decode(Entry.self, from: $0.value) }
    }
    /// Adds an entry, replacing earlier ones it supersedes in the same step.
    func add(_ entry: Entry, replacing superseded: [Int] = []) throws {
        try write {
            for sequence in superseded { try entryRow(sequence).map(modelContext.delete) }
            var newest = FetchDescriptor<EntryRecord>(sortBy: [SortDescriptor(\.sequence, order: .reverse)])
            newest.fetchLimit = 1
            var entry = entry
            entry.sequence = try max(modelContext.fetch(newest).first?.sequence ?? 0, lastEntry) + 1
            lastEntry = entry.sequence
            modelContext.insert(EntryRecord(sequence: entry.sequence, scope: entry.scope, value: try JSONEncoder().encode(entry)))
        }
    }
    /// Applies the change only if the entry still exists; reports whether it did.
    @discardableResult
    func change(_ sequence: Int, _ edit: @Sendable (inout Entry) -> Void) throws -> Bool {
        try write {
            guard let row = try entryRow(sequence) else { return false }
            var entry = try JSONDecoder().decode(Entry.self, from: row.value)
            edit(&entry)
            row.value = try JSONEncoder().encode(entry)
            return true
        }
    }
    /// Discards an entry together with everything that builds on food it would have created.
    func discard(_ entry: Entry) throws {
        try write {
            try entryRow(entry.sequence).map(modelContext.delete)
            guard case .cooked = entry.content else { return }
            for other in try entries(entry.scope) where other.touches.contains("food:" + Entry.localFood(entry.ref)) { try entryRow(other.sequence).map(modelContext.delete) }
        }
    }
    /// Removes a confirmed entry and hands its server IDs to the entries that waited for them.
    func complete(_ entry: Entry, result: Data?) throws {
        try write {
            guard let row = try entryRow(entry.sequence) else { return }
            // The tick may have changed while the item was being sent, so read the current entry.
            let current = try JSONDecoder().decode(Entry.self, from: row.value)
            modelContext.delete(row)
            switch current.content {
            case .manualItem(_, checked: true):
                let item = try JSONDecoder().decode(ShoppingItem.self, from: result ?? Data())
                try insert(Tick(scope: entry.scope, itemId: item.id, expectedRevision: item.revision, checked: true, seen: .init(item)))
            case .cooked:
                guard let food = try JSONDecoder().decode(Schemas.BatchView.self, from: result ?? Data()).foodId else { return }
                let local = Entry.localFood(entry.ref)
                for var other in try entries(entry.scope) {
                    guard case .eaten(let plan, let event, var body) = other.content, body.foodId == local else { continue }
                    body.foodId = food
                    other.content = .eaten(plan: plan, event: event, body)
                    other.touches = other.touches.map { $0 == "food:" + local ? "food:" + food : $0 }
                    try entryRow(other.sequence)?.value = JSONEncoder().encode(other)
                }
            default: break
            }
        }
    }
}
