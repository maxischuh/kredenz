import KredenzKit
import SwiftUI

@main struct KredenzApp: App {
    @State private var session = KredenzApp.openSession()
    @State private var router = Router()
    @Environment(\.scenePhase) private var scene

    private static func openSession() -> Session {
        let arguments = ProcessInfo.processInfo.arguments
        #if DEBUG
        // UI tests begin like a new phone.
        if arguments.contains("-reset"), let domain = Bundle.main.bundleIdentifier {
            UserDefaults.standard.removePersistentDomain(forName: domain)
            HTTPCookieStorage.shared.removeCookies(since: .distantPast)
        }
        #endif
        // Without storage the app still works; it only forgets when it closes.
        let store = (try? Store.open()) ?? (try! Store.open(inMemory: true))
        return Session(store: store)
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session).environment(router).environment(Timers.shared)
                .environment(\.t, Translator(language: session.language, zone: session.household?.timezone ?? "Europe/Berlin"))
                .environment(\.locale, session.language.locale)
                .tint(.highlight)
                .task { await session.open() }
                .onChange(of: scene, initial: true) { session.activate(scene == .active) }
        }
    }
}

/// Where the app is. Screens of other tabs can be opened from anywhere.
@Observable final class Router {
    enum Tab: Hashable { case discover, week, shopping, library }
    var tab = Tab.library
    /// A plan another screen wants the week to show, with what could not be filled.
    var plan: String?
    var gaps: [Schemas.WeekGap] = []
    /// The week Discover should open on, for example after a wish.
    var week: String?
    var settings = false
    func openWeek(_ plan: String? = nil, gaps: [Schemas.WeekGap] = []) { self.plan = plan; self.gaps = gaps; tab = .week }
}
