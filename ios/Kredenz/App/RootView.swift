import KredenzKit
import SwiftUI

struct RootView: View {
    @Environment(Session.self) private var session
    @Environment(\.t) private var t

    var body: some View {
        ZStack {
            Color.page.ignoresSafeArea()
            switch session.phase {
            case .server: ServerView()
            case .loading: starting
            case .users: UserPicker()
            case .ready:
                if let household = session.household { MainView(household: household).environment(household).id(household.scope) }
                else { NoHousehold() }
            }
        }
        .foregroundStyle(Color.ink).font(.interface())
        .onAppear(perform: Self.styleBars)
    }
    private var starting: some View {
        VStack(spacing: 22) {
            Bowl(height: 74).foregroundStyle(Color.accentOrange)
            if let error = session.error {
                ErrorText(error).multilineTextAlignment(.center)
                Button(t("actions.retry")) { Task { await session.retry() } }.buttonStyle(.main)
                Button(t("ios.server.change")) { session.changeServer() }.buttonStyle(.quiet)
            } else { ProgressView().tint(.accentOrange).accessibilityLabel(t("account.loading")) }
        }
        .padding(30)
    }
    /// UIKit draws the labels of the tab bar.
    private static func styleBars() {
        let font = UIFont(name: "Figtree-Medium", size: 11) ?? .systemFont(ofSize: 11)
        UITabBarItem.appearance().setTitleTextAttributes([.font: font], for: .normal)
        UITabBarItem.appearance().setTitleTextAttributes([.font: font], for: .selected)
    }
}

struct MainView: View {
    var household: Household
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    var body: some View {
        @Bindable var router = router
        TabView(selection: $router.tab) {
            Tab(value: Router.Tab.discover) { DiscoverView() } label: { label(.discover, "nav.discover") }
            Tab(value: Router.Tab.week) { WeekView() } label: { label(.week, "nav.week") }
            Tab(value: Router.Tab.shopping) { ShoppingListView() } label: { label(.shop, "nav.shopping") }
            Tab(value: Router.Tab.library) { LibraryView() } label: { label(.books, "nav.library") }
        }
        .tint(.highlight)
        .sheet(isPresented: $router.settings) { SettingsView() }
    }
    private func label(_ icon: Icon, _ key: String) -> some View { Label { Text(t(key)) } icon: { TabIcons.image(icon) } }
}
private enum TabIcons {
    private static var images: [Icon: Image] = [:]
    static func image(_ icon: Icon) -> Image {
        if let image = images[icon] { return image }
        let image = icon.image()
        images[icon] = image
        return image
    }
}

/// The page of a tab: nameplate, state of the connection and the way to the settings.
struct Header: ViewModifier {
    /// What the page shows, to say how old saved data is.
    var paths: [String]?
    @Environment(Session.self) private var session
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    func body(content: Content) -> some View {
        content
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) { Nameplate() }
                if let paths {
                    ToolbarItem(placement: .topBarLeading) { StatusButton(paths: paths) }.sharedBackgroundVisibility(.hidden)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    if let me = session.me {
                        Button { router.settings = true } label: { Avatar(me: me) }
                            .buttonStyle(.plain).accessibilityLabel(me.login + " · " + t("settings.title")).accessibilityIdentifier("settings")
                    }
                }.sharedBackgroundVisibility(.hidden)
            }
    }
}
extension View {
    func header(_ paths: [String]? = nil) -> some View { modifier(Header(paths: paths)) }
}

struct NoHousehold: View {
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    var body: some View {
        @Bindable var router = router
        VStack(alignment: .leading, spacing: 20) {
            Nameplate()
            Text(t("account.noHousehold"))
            WebLink(title: t("admin.title"), fragment: "admin")
            Button(t("settings.title")) { router.settings = true }.buttonStyle(.quiet)
        }
        .padding(.pagePadding).sheet(isPresented: $router.settings) { SettingsView() }
    }
}

/// Opens the matching page of the web app for the current user.
struct WebLink: View {
    var title: String, fragment: String
    @Environment(Session.self) private var session
    var body: some View {
        if let url { Link(destination: url) { HStack { Text(title); Spacer(); IconView(.expand, size: 17).foregroundStyle(Color.highlight) }.contentShape(.rect) } }
    }
    private var url: URL? {
        guard let server = session.server, var parts = URLComponents(string: server.origin) else { return nil }
        parts.path = "/"
        if let login = session.me?.login { parts.queryItems = [URLQueryItem(name: "user", value: login)] }
        parts.fragment = fragment + (fragment == "admin" ? "" : session.household.map { "/" + $0.id } ?? "")
        return parts.url
    }
}
