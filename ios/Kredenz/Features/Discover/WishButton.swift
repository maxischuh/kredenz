import KredenzKit
import SwiftUI

/// The two weeks people choose for. From Friday on they shop and cook for the week after.
enum VotingWeeks {
    static func both(_ zone: String) -> [String] { let monday = Format.monday(zone: zone); return [monday, Format.adding(7, to: monday)] }
    static func suggested(_ zone: String) -> String { both(zone)[Format.weekday(.now, zone: zone) >= 4 ? 1 : 0] }
}

/// Wishes for a dish from the recipe itself, for this week or the next.
struct WishButton: View {
    var recipe: RecipeDetail
    @Environment(Household.self) private var household
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    @State private var asking = false
    @State private var week: String?
    @State private var work = Work()

    var body: some View {
        if recipe.servings != nil, recipe.plannable {
            VStack(spacing: 8) {
                if let week {
                    HStack(spacing: 8) { IconView(.check, size: 18).foregroundStyle(Color.highlight); Text(t("wish.saved", ["week": .text(Format.weekRange(week, t.language))])) }
                    Button(t("wish.toVote")) { router.week = week; router.tab = .discover }.buttonStyle(.quiet)
                } else {
                    Button { asking = true } label: { HStack(spacing: 8) { IconView(.fav, size: 19); Text(t("wish.recipe")) } }.buttonStyle(.quiet).disabled(household.connection.offline)
                }
            }
            .frame(maxWidth: .infinity)
            .sheet(isPresented: $asking) {
                SheetPage(t("wish.when")) {
                    Text(t("wish.hint")).quiet()
                    ErrorText(work.error)
                    ForEach(Array(VotingWeeks.both(household.timezone).enumerated()), id: \.element) { index, monday in
                        Button {
                            work.run { let _: Round = try await household.api.send("POST", household.root + "/rounds/wishes", Schemas.WishBody(weekStart: monday, recipeId: recipe.id)) }
                                then: { week = monday; asking = false; household.changed() }
                        } label: { VStack(spacing: 2) { Text(t(index == 0 ? "discover.thisWeek" : "discover.nextWeek")); Text(Format.weekRange(monday, t.language)).font(.quiet(16)) } }
                        .buttonStyle(.mainWide).disabled(work.busy)
                    }
                }
                .presentationDetents([.medium])
            }
        }
    }
}
