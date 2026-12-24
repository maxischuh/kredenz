import SwiftUI

struct ShoppingListView: View {
    @Environment(\.t) private var t
    var body: some View { NavigationStack { ScrollView { PageTitle(t("nav.shopping")).padding(.horizontal, .pagePadding) }.background(Color.page).header(["/plans"]) } }
}
