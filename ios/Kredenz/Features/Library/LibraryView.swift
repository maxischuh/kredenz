import SwiftUI

struct LibraryView: View {
    @Environment(\.t) private var t
    var body: some View { NavigationStack { ScrollView { PageTitle(t("nav.library")).padding(.horizontal, .pagePadding) }.background(Color.page).header(["/plans"]) } }
}
