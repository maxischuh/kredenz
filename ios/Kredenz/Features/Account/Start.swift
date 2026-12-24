import KredenzKit
import SwiftUI

/// The first screen: where is your Kredenz?
struct ServerView: View {
    @Environment(Session.self) private var session
    @Environment(\.t) private var t
    @State private var address = ""
    @State private var work = Work()
    @FocusState private var focused: Bool

    var body: some View {
        StartPage(title: t("ios.server.title")) {
            Text(t("ios.server.hint")).quiet()
            Labeled(t("ios.server.address")) {
                TextField("", text: $address, prompt: Text(verbatim: "http://nas.local:8080").foregroundStyle(Color.muted.opacity(0.6)))
                    .modifier(FieldBox()).keyboardType(.URL).textContentType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .focused($focused).submitLabel(.go).onSubmit(connect).accessibilityIdentifier("server")
            }
            ErrorText(work.error)
            Button(action: connect) { if work.busy { ProgressView().tint(.ink) } else { Text(t("ios.server.connect")) } }
                .buttonStyle(.mainWide).disabled(work.busy || address.isEmpty)
            LanguagePicker()
        }
        .onAppear { if let server = session.server { address = server.origin } }
    }
    private func connect() { focused = false; work.run { try await session.connect(address) } }
}

/// Who is there? There are no passwords, as in the web app.
struct UserPicker: View {
    @Environment(Session.self) private var session
    @Environment(\.t) private var t
    @State private var users: [Schemas.UserResult]?
    @State private var loading: (any Error)?
    @State private var attempt = 0
    @State private var work = Work()

    var body: some View {
        StartPage(title: t("account.who")) {
            ErrorText(work.error ?? loading ?? session.error)
            if let users {
                if users.isEmpty { Text(t("account.noUsers")) }
                else {
                    GroupedRows {
                        ForEach(users, id: \.userId) { user in
                            Button { work.run { try await session.choose(user.login) } } label: {
                                HStack { Text(user.login); Spacer(); IconView(.next, size: 17).foregroundStyle(Color.highlight) }.modifier(SettingsRow())
                            }
                            .buttonStyle(RowButton(bleed: 0)).disabled(work.busy)
                            if user.userId != users.last?.userId { Hairline().padding(.leading, 16) }
                        }
                    }
                }
            } else if loading != nil { Button(t("actions.retry")) { attempt += 1 }.buttonStyle(.main) }
            else { Loading(text: t("account.usersLoading")) }
            LanguagePicker()
            WebLink(title: t("admin.title"), fragment: "admin").font(.interface(16, .medium))
            Button(t("ios.server.change")) { session.changeServer() }.font(.interface(16, .medium)).foregroundStyle(Color.highlight)
        }
        .task(id: attempt) {
            loading = nil
            do { users = try await session.users() } catch is CancellationError {} catch { loading = error }
        }
    }
}

private struct StartPage<Content: View>: View {
    var title: String
    @ViewBuilder var content: Content
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Nameplate().frame(maxWidth: .infinity).padding(.vertical, 18)
                Hairline()
                Text(title).font(.headline(42)).tracking(-0.9).padding(.top, 14).accessibilityAddTraits(.isHeader)
                content
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 30)
        }
        .scrollBounceBehavior(.basedOnSize).scrollDismissesKeyboard(.interactively)
    }
}
