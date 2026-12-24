import Foundation
import Observation

public struct RecipeFilters: Hashable, Sendable {
    public var text = "", type = "", cuisine = "", minutes = 0
    public init() {}
    var words: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }
    public var active: Bool { !words.isEmpty || narrowed }
    public var narrowed: Bool { !type.isEmpty || !cuisine.isEmpty || minutes > 0 }
    func path(cursor: String? = nil) -> String {
        var parts = URLComponents()
        parts.queryItems = [("cursor", cursor ?? ""), ("q", String(words.prefix(100))), ("dish_type", type), ("cuisine", cuisine), ("max_min", minutes > 0 ? String(minutes) : "")]
            .filter { !$0.1.isEmpty }.map { URLQueryItem(name: $0.0, value: $0.1) }
        // A plus sign would arrive as a space.
        return "/recipes" + (parts.queryItems!.isEmpty ? "" : "?" + parts.percentEncodedQuery!.replacing("+", with: "%2B"))
    }
}

/// Recipes that fit the filters. The earlier results stay in place until the new ones arrive, so nothing jumps while typing.
@MainActor @Observable public final class RecipeSearch {
    public var filters = RecipeFilters()
    public private(set) var items: [RecipeCard] = []
    public private(set) var total = 0
    /// The filters that led to the shown items.
    public private(set) var shown: RecipeFilters?
    public private(set) var loading = false
    public private(set) var error: (any Error)?
    private var cursor: String?
    private var generation = 0

    public init() {}
    public var hasMore: Bool { cursor != nil }
    public var loaded: Bool { shown != nil }

    public func load(from household: Household) async {
        generation += 1
        let expected = generation, wanted = filters
        // Typing waits for a short pause, a choice from a list applies at once.
        if let shown, shown.words != wanted.words, !wanted.words.isEmpty { do { try await Task.sleep(for: .milliseconds(250)) } catch { return } }
        loading = true
        defer { if expected == generation { loading = false } }
        do {
            let result: Schemas.RecipeList = try await household.api.get(household.root + wanted.path())
            guard expected == generation, !Task.isCancelled else { return }
            // Pages that are already loaded stay after a refresh that brings nothing new.
            if shown != wanted || total != result.total || items.prefix(result.items.count) != result.items[...] { items = result.items; cursor = result.nextCursor }
            total = result.total; shown = wanted; error = nil
        } catch is CancellationError {
        } catch { if expected == generation { self.error = error; household.noticed(error) } }
    }
    public func more(from household: Household) async {
        guard let cursor, let shown, !loading else { return }
        let expected = generation
        loading = true
        defer { if expected == generation { loading = false } }
        do {
            let result: Schemas.RecipeList = try await household.api.get(household.root + shown.path(cursor: cursor))
            guard expected == generation else { return }
            items += result.items; self.cursor = result.nextCursor; total = result.total
        } catch is CancellationError {
        } catch { if expected == generation { self.error = error } }
    }
}
