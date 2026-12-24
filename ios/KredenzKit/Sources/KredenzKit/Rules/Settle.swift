/// Settling ticks with the shared list. The same rules as `frontend/src/offline/settle.ts`; both read `tests/fixtures/shared/settle.json`.
public enum Settle {
    /// Shows answers to own changes until the shared list includes them. Without this, a sent tick
    /// would disappear for a moment: it has left the queue, but the loaded list is still the old one.
    public static func withAnswers(_ list: Shopping, _ answers: [String: ShoppingItem]) -> Shopping {
        var list = list
        for section in list.sections.indices {
            for index in list.sections[section].items.indices {
                let item = list.sections[section].items[index]
                if let answer = answers[item.id], answer.revision > item.revision { list.sections[section].items[index] = answer }
            }
        }
        return list
    }

    public enum Decision: String, Codable, Sendable {
        /// The loaded list is older than the rejection.
        case wait
        /// The shared state already is what the person wanted.
        case drop
        /// Only the revision moved, for example after a recalculation. Nothing the person saw changed.
        case resend
        /// The item changed visibly, is gone, or needs a review first. Never overwrite silently.
        case ask
    }
    /// Decides about a rejected choice, given all waiting ticks of one item and the current list.
    public static func decide(_ ticks: [Tick], _ item: ShoppingItem?, stale: Bool) -> Decision {
        guard let rejected = ticks.first, let desired = ticks.last?.checked, let item, ["REVISION_CONFLICT", "SHOPPING_STALE"].contains(rejected.error) else { return .ask }
        if item.revision < rejected.serverRevision ?? 0 { return .wait }
        if item.checked == desired { return .drop }
        guard let seen = rejected.seen, item.requiredQty != "0", item.manual || !stale else { return .ask }
        return seen == Tick.Seen(item) ? .resend : .ask
    }
}
