import KredenzKit
import PhotosUI
import SwiftUI

/// Grouped list: label left, value right.
struct GroupedRows<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View { VStack(spacing: 0) { content }.background(Color.surface).clipShape(.rect(cornerRadius: .radius)) }
}
struct SettingsRow: ViewModifier {
    func body(content: Content) -> some View { content.padding(.horizontal, 16).padding(.vertical, 8).frame(maxWidth: .infinity, minHeight: 52, alignment: .leading) }
}

struct SettingsView: View {
    @Environment(Session.self) private var session
    @Environment(\.t) private var t
    @Environment(\.dismiss) private var dismiss
    @State private var work = Work()
    @State private var members: [Member] = []
    @State private var unsent = 0

    var body: some View {
        SheetPage(t("settings.title")) {
            if let me = session.me {
                ErrorText(work.error)
                if unsent > 0 { Notice(t.count("sync.unsentNotice", unsent)) }
                GroupedRows {
                    HStack { Text(t("account.user")); Spacer(); Text(me.login).font(.interface(17, .semibold)) }.modifier(SettingsRow())
                    Hairline().padding(.leading, 16)
                    Button { work.run { try await session.leaveUser() } then: { Pictures.shared.erase(); dismiss() } } label: { Text(t("account.switch")).foregroundStyle(Color.highlight).modifier(SettingsRow()) }
                        .buttonStyle(RowButton(bleed: 0)).disabled(work.busy)
                }
                AvatarSettings(me: me)
                GroupedRows {
                    LanguagePicker().modifier(SettingsRow())
                    if let household = session.household {
                        Hairline().padding(.leading, 16)
                        HStack {
                            Text(t("account.household"))
                            Spacer()
                            if me.households.count > 1 {
                                Menu {
                                    Picker("", selection: Binding(get: { household.id }, set: { session.select($0) })) { ForEach(me.households, id: \.id) { Text($0.name).tag($0.id) } }
                                } label: { HStack(spacing: 6) { Text(me.households.first { $0.id == household.id }?.name ?? ""); IconView(.down, size: 14) }.foregroundStyle(Color.highlight) }
                            } else { Text(me.households.first?.name ?? "").foregroundStyle(Color.muted) }
                        }
                        .modifier(SettingsRow())
                        Hairline().padding(.leading, 16)
                        HStack(alignment: .firstTextBaseline) { Text(t("account.members")); Spacer(); Text(members.map(\.login).joined(separator: ", ")).foregroundStyle(Color.muted).multilineTextAlignment(.trailing) }.modifier(SettingsRow())
                    }
                }
                AppIconPicker()
                VStack(alignment: .leading, spacing: 8) {
                    GroupedRows {
                        WebLink(title: t("ios.web.open"), fragment: "library").modifier(SettingsRow())
                        Hairline().padding(.leading, 16)
                        WebLink(title: t("admin.title"), fragment: "admin").modifier(SettingsRow())
                        Hairline().padding(.leading, 16)
                        Button { dismiss(); session.changeServer() } label: {
                            HStack { Text(t("ios.server.address")); Spacer(); Text(session.server?.url.host() ?? "").foregroundStyle(Color.muted).lineLimit(1) }.modifier(SettingsRow())
                        }.buttonStyle(RowButton(bleed: 0))
                    }
                    Text(t("ios.web.hint")).quiet(16)
                }
                Text(t("app.version", ["version": .text(Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "")])).font(.interface(13)).foregroundStyle(Color.muted).frame(maxWidth: .infinity)
            }
        }
        .task(id: session.household?.scope) {
            members = []
            guard let household = session.household else { return }
            unsent = await session.unsent()
            members = (try? await household.api.get(household.root + "/members")) ?? []
        }
    }
}

struct LanguagePicker: View {
    @Environment(Session.self) private var session
    @Environment(\.t) private var t
    @State private var failed = false
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(t("settings.language"))
                Spacer()
                Picker(t("settings.language"), selection: Binding(get: { session.language }, set: choose)) {
                    Text(verbatim: "Deutsch").tag(Language.de)
                    Text(verbatim: "English").tag(Language.en)
                }
                .pickerStyle(.segmented).fixedSize()
            }
            if failed { Text(t("settings.saveFailed")).font(.interface(14)).foregroundStyle(Color.danger) }
        }
    }
    private func choose(_ language: Language) { failed = false; Task { do { try await session.setLanguage(language) } catch { failed = true } } }
}

private struct AvatarSettings: View {
    var me: Me
    @Environment(Session.self) private var session
    @Environment(\.t) private var t
    @State private var picked: PhotosPickerItem?
    @State private var chosen: String?
    @State private var work = Work()

    var body: some View {
        let color = chosen ?? me.avatar.color, pick = t(me.avatar.pictureId == nil ? "avatar.upload" : "avatar.replace")
        VStack(alignment: .leading, spacing: 14) {
            SectionTitle(t("avatar.title"))
            ErrorText(work.error)
            HStack(spacing: 16) {
                Avatar(login: me.login, color: color, picture: me.avatar.pictureId.map { "/api/v1/me/avatar/picture?v=" + $0 }, size: 72)
                VStack(alignment: .leading) {
                    PhotosPicker(selection: $picked, matching: .images) { Text(pick) }.buttonStyle(.quiet)
                    if me.avatar.pictureId != nil { Button(t("avatar.remove")) { save { try await $0.send("DELETE", "/me/avatar/picture") } }.buttonStyle(QuietButton(color: .danger)) }
                }
            }
            Text(t("avatar.color", ["color": .text(t("avatar." + color))])).font(.interface(15, .medium))
            Flow(spacing: 10) {
                ForEach(Choices.avatarColors, id: \.self) { option in
                    let taken = me.takenColors.contains(option)
                    Button { chosen = option; save { try await $0.send("PUT", "/me/avatar", Schemas.AvatarInput(color: option)) } } label: {
                        Circle().fill(Color.person(option)).frame(width: 34, height: 34).padding(5)
                            .overlay { Circle().strokeBorder(option == color ? Color.ink : .clear, lineWidth: 2) }.opacity(taken ? 0.3 : 1)
                    }
                    .disabled(taken).accessibilityLabel(t("avatar." + option)).accessibilityAddTraits(option == color ? .isSelected : [])
                }
            }
            Text(t(me.takenColors.isEmpty ? "avatar.colorHint" : "avatar.colorTaken")).quiet(16)
        }
        .onChange(of: picked) {
            guard let item = picked else { return }
            picked = nil
            save { api in
                guard let data = try await item.loadTransferable(type: Data.self), let picture = UIImage(data: data)?.square(512) else { throw APIError(0, "INVALID_PICTURE") }
                try await api.raw("PUT", "/me/avatar/picture", body: picture, type: "image/jpeg")
            }
        }
    }
    private func save(_ action: @escaping (API) async throws -> Void) {
        guard let api = session.api else { return }
        work.run { defer { chosen = nil }; try await action(api); await session.reload() }
    }
}
private extension UIImage {
    /// The centered square, small enough for the upload; the server keeps only a small picture.
    func square(_ side: CGFloat) -> Data? {
        guard size.width > 0, size.height > 0 else { return nil }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1; format.opaque = true
        let factor = side / min(size.width, size.height), scaled = CGSize(width: size.width * factor, height: size.height * factor)
        return UIGraphicsImageRenderer(size: CGSize(width: side, height: side), format: format)
            .jpegData(withCompressionQuality: 0.9) { _ in draw(in: CGRect(x: (side - scaled.width) / 2, y: (side - scaled.height) / 2, width: scaled.width, height: scaled.height)) }
    }
}
