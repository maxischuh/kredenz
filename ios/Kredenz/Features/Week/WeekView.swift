import SwiftUI

struct WeekView: View {
    @Environment(\.t) private var t
    var body: some View { NavigationStack { ScrollView { PageTitle(t("nav.week")).padding(.horizontal, .pagePadding) }.background(Color.page).header(["/plans"]) } }
}
