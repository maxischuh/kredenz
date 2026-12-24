import KredenzKit
import SwiftUI

/// One icon for the connection and for entries that wait. It has a fixed place in the header, so losing
/// or regaining the connection moves nothing. Details open in a sheet.
struct StatusButton: View {
    var paths: [String]
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var open = false
    @State private var late = false

    var body: some View {
        let offline = household.connection.offline, waiting = household.entries.filter { $0.status != .conflict }, conflicts = household.conflicts
        Group {
            if offline || (late && !waiting.isEmpty) || !conflicts.isEmpty {
                Button { open = true } label: {
                    IconView(offline ? .offline : .cloud, size: 21).frame(width: 44, height: 44)
                        .overlay(alignment: .topTrailing) { if !conflicts.isEmpty { Circle().fill(Color.accentOrange).frame(width: 9, height: 9).padding(8) } }
                }
                .buttonStyle(.plain).foregroundStyle(Color.highlight)
                .accessibilityLabel([state, waiting.isEmpty ? nil : t.count("offline.waiting", waiting.count), conflicts.isEmpty ? nil : t("offline.review")].compactMap(\.self).joined(separator: " "))
                .accessibilityIdentifier("status")
            }
        }
        // What is sent within a moment is not worth showing.
        .task(id: waiting.isEmpty) { late = false; if !waiting.isEmpty { try? await Task.sleep(for: .seconds(4)); late = !Task.isCancelled } }
        .sheet(isPresented: $open) { StatusSheet(state: state, waiting: waiting, conflicts: conflicts) }
    }
    private var state: String? {
        guard household.connection.offline else { return nil }
        return household.connection.oldestCopy(paths).map { t("offline.savedAt", ["at": .text(t.timestamp($0))]) } ?? t("offline.noCopy")
    }
}

private struct StatusSheet: View {
    var state: String?, waiting: [Entry], conflicts: [Entry]
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var work = Work()

    private func name(_ entry: Entry) -> String { t("offline.entry." + entry.kind, ["label": .text(entry.label)]) }
    var body: some View {
        SheetPage(t(conflicts.isEmpty ? "offline.title" : "offline.review")) {
            if let state { Text(state) }
            if !conflicts.isEmpty {
                Text(t("offline.reviewHint")).quiet()
                ErrorText(work.error)
                ForEach(conflicts) { entry in
                    VStack(alignment: .leading, spacing: 10) {
                        Text(name(entry)).font(.interface(17, .semibold))
                        Text(t("errors." + (entry.error ?? "unknown")))
                        ForEach(entry.reasons, id: \.self) { Text("– " + t.reason($0)) }
                        HStack {
                            Button(t("offline.keepMine")) { resolve { try await household.keepMine(entry) } }.buttonStyle(.main).disabled(household.connection.offline)
                            Button(t("offline.discard")) { resolve { try await household.discard(entry) } }.buttonStyle(.quiet)
                        }
                    }
                    .disabled(work.busy)
                    Hairline()
                }
            }
            if !waiting.isEmpty {
                Text(t.count("offline.waiting", waiting.count)).font(.interface(17, .semibold))
                ForEach(waiting) { Text(name($0)).quiet() }
            }
        }
        .presentationDetents([.medium, .large])
    }
    private func resolve(_ action: @escaping () async throws -> Void) { work.run(action) { if household.conflicts.isEmpty { dismiss() } } }
}
extension Translator {
    func reason(_ code: String) -> String { Texts.knows("cooking.reason." + code) ? self("cooking.reason." + code) : self("cooking.reason.OTHER") }
}
