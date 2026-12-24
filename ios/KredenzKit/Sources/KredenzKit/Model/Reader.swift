import Foundation
import Observation

/// One answer of the server for a screen. It keeps the old value while reading again.
@MainActor @Observable public final class Reader<Value: Decodable & Sendable & Equatable> {
    public private(set) var value: Value?
    public private(set) var error: (any Error)?
    public private(set) var loading = false
    /// When reading began, to know which entries the value already contains.
    public private(set) var stamp = 0
    private var path: String?

    public init() {}
    public func set(_ value: Value, stamp: Int) { self.value = value; self.stamp = stamp; error = nil }

    public func load(_ path: String?, from household: Household) async {
        if self.path != path { value = nil; error = nil; self.path = path }
        guard let path else { return }
        loading = true
        let stamp = household.stamp
        do {
            let new: Value = try await household.api.get(household.root + path)
            guard self.path == path, !Task.isCancelled else { return }
            if value != new { value = new }
            if self.stamp != stamp { self.stamp = stamp }
            if error != nil { error = nil }
        } catch is CancellationError { return }
        catch {
            guard self.path == path, !Task.isCancelled else { return }
            self.error = error
            household.noticed(error)
        }
        loading = false
    }
    /// An error worth showing: with a value on the screen, passing ones are not.
    public var visibleError: (any Error)? { value != nil && (error as? APIError)?.isPassing == true ? nil : error }
}
extension Household {
    /// An answer may mean that the user or the household is gone.
    public func noticed(_ error: any Error) {
        if let error = error as? APIError, [401, 404].contains(error.status) { identityChanged(error.status != 401) }
    }
}
