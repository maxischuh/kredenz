/// Shows saved entries as if the server had accepted them, including the revisions it will assign.
/// The same rules as `frontend/src/offline/projection.ts`.
public enum Projection {
    public static func batches(_ values: [Batch], _ entries: [Entry]) -> [Batch] {
        entries.reduce(into: values) { all, entry in
            guard case .cooked(_, let body) = entry.content, let index = all.firstIndex(where: { $0.id == body.productionId }) else { return }
            all[index].revision += 1
            all[index].actualPortions = Decimals.combine(all[index].actualPortions ?? "0", body.actualQuantity)
        }
    }
    public static func lots(_ values: [Lot], _ entries: [Entry]) -> [Lot] {
        entries.reduce(into: values) { all, entry in
            guard case .cooked(_, let body) = entry.content else { return }
            for input in body.inputs {
                guard let index = all.firstIndex(where: { $0.id == input.lotId }) else { continue }
                all[index].revision += 1
                all[index].quantity = Decimals.combine(all[index].quantity, input.quantity, subtract: true)
                if all[index].quantity == "0" { all[index].status = "consumed" }
            }
        }
    }
    public static func foods(_ values: [Food], _ entries: [Entry]) -> [Food] {
        entries.reduce(into: values) { all, entry in
            switch entry.content {
            case .cooked(_, let body):
                guard let production = body.productionId, Decimals.value(body.actualQuantity) > 0 else { return }
                all.insert(Food(id: entry.food ?? Entry.localFood(entry.ref), revision: 1, productionId: production, batchId: entry.ref,
                                quantity: Decimals.combine(body.actualQuantity, "0"), status: body.status ?? "available", history: body.output), at: 0)
            case .eaten(_, _, let body):
                guard let index = all.firstIndex(where: { $0.id == body.foodId }) else { return }
                all[index].revision += 1
                all[index].quantity = Decimals.combine(all[index].quantity, body.quantity, subtract: true)
                if all[index].quantity == "0" { all[index].status = "consumed" }
            default: return
            }
        }
    }
    public static func outcomes(_ values: [Outcome], _ entries: [Entry]) -> [Outcome] {
        entries.reduce(into: values) { all, entry in
            switch entry.content {
            case .outcome(_, let event, let body):
                guard let index = all.firstIndex(where: { $0.eventId == event }) else { return }
                all[index].revision += 1
                all[index].closed = body.closed
            case .eaten(_, let event, let body):
                guard let index = all.firstIndex(where: { $0.eventId == event }) else { return }
                all[index].revision += 1
                all[index].closed = body.closeMeal ?? true
                all[index].consumedQuantity = Decimals.combine(all[index].consumedQuantity, body.quantity)
            default: return
            }
        }
    }
    /// Own waiting votes count at once. Which card would follow is the server's decision, so only dealt cards remain.
    public static func round(_ round: Round, _ entries: [Entry]) -> Round {
        let cards = round.queue + round.ownChoices.map { .init(dishType: $0.dishType, recipe: $0.recipe) }
        var result = round
        for entry in entries {
            guard case .vote(round.id, let recipe, let choice, _) = entry.content else { continue }
            result.ownChoices.removeAll { $0.recipe.id == recipe }
            result.queue.removeAll { $0.recipe.id == recipe }
            guard let card = cards.first(where: { $0.recipe.id == recipe }) else { continue }
            if let choice { result.ownChoices.insert(.init(dishType: card.dishType, recipe: card.recipe, choice: choice), at: 0) }
            else { result.queue.insert(card, at: 0) }
        }
        let cast = result.ownChoices.count - round.ownChoices.count
        result.remaining.least = max(result.queue.count, round.remaining.least - cast)
        result.remaining.most = max(result.queue.count, round.remaining.most - cast)
        return result
    }
}
