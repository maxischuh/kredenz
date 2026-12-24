import SwiftUI

struct DiscoverView: View {
    @Environment(\.t) private var t
    var body: some View { NavigationStack { ScrollView { PageTitle(t("nav.discover")).padding(.horizontal, .pagePadding) }.background(Color.page).header(["/plans"]) } }
}
