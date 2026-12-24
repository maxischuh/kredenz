import KredenzKit
import SwiftUI

/// Says whether a week still needs a decision, and shows cards only while it does.
struct DiscoverView: View {
    @Environment(Household.self) private var household
    @Environment(Router.self) private var router
    @Environment(\.t) private var t
    @State private var ballot = Ballot()
    @State private var members = Reader<[Member]>()
    @State private var chosen: String?
    @State private var sheet: Sheet?
    @State private var work = Work()

    enum Sheet: Identifiable {
        case wish, options, change(Schemas.OwnChoice)
        var id: String { switch self { case .wish: "wish"; case .options: "options"; case .change(let own): own.recipe.id } }
    }
    private struct Key: Hashable { var start: String, version: Int, epoch: Int, visible: Bool }

    private var start: String { chosen ?? VotingWeeks.suggested(household.timezone) }
    private var offline: Bool { household.connection.offline }

    var body: some View {
        let round = ballot.week?.weekStart == start ? ballot.round(household) : nil, plan = ballot.week?.plan
        let voting = round.map { $0.status == "vote" && $0.state == "open" && $0.eligible && plan?.state != "confirmed" && (!$0.queue.isEmpty || ballot.isSaving) } ?? false
        NavigationStack {
            Group {
                if let round, voting {
                    Deck(round: round, offline: offline, error: ballot.error ?? work.error, undo: round.ownChoices.first.map { last in { ballot.vote(last.recipe.id, nil, in: household) } },
                         wish: { sheet = .wish }, options: { sheet = .options }) { ballot.vote($0, $1, in: household) }
                } else { page(round, plan) }
            }
            .navigationDestination(for: String.self) { RecipeView(id: $0) }
        }
        .task(id: Key(start: start, version: household.version, epoch: household.connection.epoch, visible: router.tab == .discover)) {
            guard router.tab == .discover || ballot.week == nil else { return }
            async let people: Void = members.load("/members", from: household)
            await ballot.load(start, from: household)
            await people
        }
        // The others vote on their own devices, so results arrive by themselves.
        .task(id: [router.tab == .discover, round?.status == "waiting"]) {
            while router.tab == .discover, round?.status == "waiting", (try? await Task.sleep(for: .seconds(15))) != nil { await ballot.load(start, from: household) }
        }
        .onChange(of: router.week, initial: true) { if let week = router.week { chosen = week; router.week = nil } }
        .sheet(item: $sheet) { sheet in
            switch sheet {
            case .wish: WishSheet(choices: round?.ownChoices ?? [], error: work.error, busy: work.busy, wish: wish)
            case .options: if let round { VoteOptions(round: round, members: members.value ?? [], start: start, busy: work.busy, error: work.error, open: open, takePart: { takePart(round, $0) }) }
            case .change(let own):
                SheetPage(own.recipe.title) { VoteButtons(current: own.choice) { ballot.vote(own.recipe.id, $0, in: household); self.sheet = nil } }.presentationDetents([.height(260)])
            }
        }
    }

    // MARK: Actions

    private func open(_ week: String) { chosen = week; sheet = nil }
    /// Runs a change of the vote and shows the round it returns.
    private func send(_ method: String, _ path: String, _ body: (any Encodable & Sendable)? = nil) {
        work.run {
            let stamp = household.stamp
            let round: Round = if let body { try await household.api.send(method, household.root + path, body) } else { try await household.api.send(method, household.root + path) }
            ballot.show(round, stamp: stamp)
            household.changed()
        }
    }
    private func begin() { send("POST", "/rounds", Schemas.RoundCreate(weekStart: start)) }
    private func wish(_ recipe: String) { send("POST", "/rounds/wishes", Schemas.WishBody(weekStart: start, recipeId: recipe)) }
    private func more(_ round: Round) { send("POST", "/rounds/\(round.id)/more") }
    private func takePart(_ round: Round, _ members: [String]) { send("PATCH", "/rounds/" + round.id, Schemas.RoundPatch(expectedRevision: round.revision, membershipIds: members)) }
    private func fill(_ round: Round) {
        work.run {
            let filled: Schemas.FilledPlan = try await household.api.send("POST", household.root + "/rounds/\(round.id)/plan")
            household.changed()
            router.openWeek(filled.plan.id, gaps: filled.gaps)
        }
    }

    // MARK: Everything but the cards

    private func page(_ round: Round?, _ plan: Schemas.WeekPlan?) -> some View {
        let editable = round?.state == "open" && plan == nil
        return ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                PageTitle(t("discover.title")) {
                    HStack(spacing: 0) {
                        if editable, let round, round.eligible, let last = round.ownChoices.first { IconButton(.undo, t("discover.undo")) { ballot.vote(last.recipe.id, nil, in: household) } }
                        if editable { IconButton(.sliders, t("discover.options")) { sheet = .options } }
                    }
                    .padding(.trailing, -11)
                }
                WeekPicker(start: start, open: open)
                if let error = ballot.error ?? work.error ?? ballot.loadError { ErrorText(error) }
                if let week = ballot.week, week.weekStart == start { state(week, round) } else if ballot.loadError == nil { Loading(text: t("library.loading")) }
            }
            .padding(.horizontal, .pagePadding).padding(.bottom, 30)
        }
        .background(Color.page).header(["/rounds"])
        .refreshable { await ballot.load(start, from: household) }
    }
    @ViewBuilder private func state(_ week: Schemas.VotingWeek, _ round: Round?) -> some View {
        if let plan = week.plan {
            StateBox(icon: .check, title: t("discover.set"), hint: t(plan.state == "confirmed" ? "discover.setHint" : "discover.draftHint")) {
                Button(t("discover.openPlan")) { router.openWeek(plan.id) }.buttonStyle(.mainWide)
                let weeks = VotingWeeks.both(household.timezone)
                if start == weeks[0] { Button(t("discover.planNext")) { open(weeks[1]) }.buttonStyle(.quietWide) }
                if plan.state == "draft", let round {
                    if round.moreAvailable { quiet("discover.more") { more(round) } }
                    if round.progress.complete, found(round) { quiet("fill.refill") { fill(round) } }
                }
            }
            if let round { VStack(spacing: 0) { Hairline(color: .rule); Fold(t("discover.record")) { results(round, editable: false) } } }
        } else if let round { voted(round) } else { question(week) }
    }
    @ViewBuilder private func question(_ week: Schemas.VotingWeek) -> some View {
        StateBox(icon: .discover, title: t("discover.question"), hint: week.goals.isEmpty ? t("discover.noGoals") : week.swipes.most == 0 ? t("discover.noRecipes") : t("discover.startHint", ["range": .text(week.swipes.text)])) {
            Flow(spacing: 8) {
                ForEach(week.goals, id: \.dishType) { goal in
                    Text("\(goal.needed) " + t((goal.needed == 1 ? "dish." : "discover.goal.") + goal.dishType)).font(.interface(15, .medium)).padding(.horizontal, 13).padding(.vertical, 6).background(Color.soft, in: .capsule)
                }
            }
            if week.swipes.most > 0 {
                Button(t("discover.start"), action: begin).buttonStyle(.mainWide).disabled(work.busy || offline).accessibilityIdentifier("start-vote")
                search
            } else if !week.goals.isEmpty { Button(t("library.back")) { router.tab = .library }.buttonStyle(.quietWide) }
        }
        if week.withoutServings > 0, week.goals.contains(where: { $0.available < $0.needed }) { Text(t.count("discover.withoutServings", week.withoutServings)).quiet() }
        WebLink(title: t("discover.amounts"), fragment: "admin").font(.interface(16, .medium)).foregroundStyle(Color.highlight)
    }
    @ViewBuilder private func voted(_ round: Round) -> some View {
        let mayWish = round.eligible && round.state == "open"
        if !round.eligible, round.state == "open" {
            Notice {
                Text(t("discover.notVoter"))
                if let own = members.value?.first(where: { $0.userId == household.userId }) { Button(t("discover.join")) { takePart(round, round.membershipIds + [own.membershipId]) }.buttonStyle(.main).disabled(work.busy || offline) }
            }
        }
        if round.status == "vote", round.eligible { StateBox(icon: .offline, title: t("offline.votes"), hint: t("offline.votesHint")) {} }
        else if round.status == "ready" {
            StateBox(icon: .spark, title: t("discover.match"), hint: t("discover.readyHint")) { main("fill.action") { fill(round) }.accessibilityIdentifier("fill"); if mayWish { search } }
        } else if round.status == "short" {
            StateBox(icon: .discover, title: t("discover.short"), hint: t(round.moreAvailable ? "discover.shortHint" : "discover.shortEnd")) {
                if round.moreAvailable { main("discover.more") { more(round) } }
                if found(round) { if round.moreAvailable { quiet("fill.some") { fill(round) } } else { main("fill.some") { fill(round) } } }
                if mayWish { search }
            }
        } else {
            let names = (members.value ?? []).filter { round.progress.waitingFor.contains($0.membershipId) }.map(\.login).joined(separator: ", ")
            StateBox(icon: .clock, title: t(round.eligible ? "discover.waiting" : "discover.pending"), hint: t("discover.waitingFor", ["names": .text(names)])) { if mayWish { search } }
        }
        results(round, editable: round.state == "open" && round.eligible)
    }
    private func main(_ key: String, _ action: @escaping () -> Void) -> some View { Button(t(key), action: action).buttonStyle(.mainWide).disabled(work.busy || offline) }
    private func quiet(_ key: String, _ action: @escaping () -> Void) -> some View { Button(t(key), action: action).buttonStyle(.quietWide).disabled(work.busy || offline) }
    private var search: some View { Button { sheet = .wish } label: { HStack(spacing: 8) { IconView(.search, size: 18); Text(t("wish.title")) } }.buttonStyle(.quietWide).disabled(offline) }
    private func found(_ round: Round) -> Bool { round.groups.contains { !$0.found.isEmpty } }

    /// What everyone agreed on, against what the week needs, and everything this person said.
    @ViewBuilder private func results(_ round: Round, editable: Bool) -> some View {
        ForEach(round.groups, id: \.dishType) { group in
            VStack(alignment: .leading, spacing: 10) {
                HStack(alignment: .firstTextBaseline) { SectionTitle(t("discover.goal." + group.dishType)); Spacer(); Text(t("discover.count", ["found": .count(group.found.count), "needed": .count(group.needed)])).quiet() }
                if !group.found.isEmpty { Tiles(recipes: group.found) { recipe, tile in NavigationLink(value: recipe.id) { tile }.buttonStyle(.plain) } }
            }
            .padding(.top, 8)
        }
        if !round.ownChoices.isEmpty {
            Fold(t.count("discover.own", round.ownChoices.count)) {
                ForEach(["favorite", "yes", "maybe", "no"], id: \.self) { choice in
                    let items = round.ownChoices.filter { $0.choice == choice }
                    if !items.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            HStack { Text(t("discover." + choice)).font(.interface(16, .semibold)); Spacer(); Text(String(items.count)).quiet() }
                            Tiles(recipes: items.map(\.recipe)) { recipe, tile in
                                Button { sheet = items.first { $0.recipe.id == recipe.id }.map(Sheet.change) } label: { tile }.buttonStyle(.plain).disabled(!editable).accessibilityLabel(editable ? t("discover.editChoice", ["title": .text(recipe.title)]) : recipe.title)
                            }
                        }
                    }
                }
            }
        }
    }
}

extension Schemas.SwipeRange { var text: String { least == most ? String(most) : "\(least)–\(most)" } }

private struct Tile: View {
    var recipe: RecipeCard
    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            Photo(recipe.thumbnailUrl).frame(width: 132, height: 132).clipShape(.rect(cornerRadius: .radius))
            Text(recipe.title).font(.headline(17)).lineLimit(2, reservesSpace: true).multilineTextAlignment(.leading)
        }
        .frame(width: 132).contentShape(.rect)
    }
}
private struct Tiles<Item: View>: View {
    var recipes: [RecipeCard]
    @ViewBuilder var item: (RecipeCard, Tile) -> Item
    var body: some View {
        ScrollView(.horizontal) { LazyHStack(alignment: .top, spacing: 14) { ForEach(recipes) { item($0, Tile(recipe: $0)) } }.padding(.horizontal, .pagePadding) }
            .scrollIndicators(.hidden).padding(.horizontal, -.pagePadding)
    }
}
private struct StateBox<Actions: View>: View {
    var icon: Icon, title: String, hint: String
    @ViewBuilder var actions: Actions
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            IconView(icon, size: 34).foregroundStyle(Color.accentOrange)
            VStack(alignment: .leading, spacing: 6) { Text(title).font(.headline(30)).tracking(-0.4).accessibilityAddTraits(.isHeader); Text(hint).font(.quiet(19)) }.accessibilityElement(children: .combine)
            actions
        }
        .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 14)
    }
}
struct WeekPicker: View {
    var start: String, open: (String) -> Void
    @Environment(Household.self) private var household
    @Environment(\.dynamicTypeSize) private var size
    @Environment(\.t) private var t
    var body: some View {
        let large = size.isAccessibilitySize
        let layout = large ? AnyLayout(VStackLayout(spacing: 4)) : AnyLayout(HStackLayout(spacing: 4))
        let corner: CGFloat = large ? .radius : 26
        layout {
            ForEach(Array(VotingWeeks.both(household.timezone).enumerated()), id: \.element) { index, monday in
                Button { open(monday) } label: {
                    VStack(spacing: 1) { Text(t(index == 0 ? "discover.thisWeek" : "discover.nextWeek")).font(.interface(15, .semibold)); Text(Format.weekRange(monday, t.language)).font(.quiet(15)) }
                        .lineLimit(1).minimumScaleFactor(0.7).frame(maxWidth: .infinity, minHeight: 48).background(monday == start ? Color.surface : .clear, in: .rect(cornerRadius: corner)).contentShape(.rect)
                }
                .buttonStyle(.plain).accessibilityAddTraits(monday == start ? .isSelected : [])
            }
        }
        .padding(4).background(Color.soft, in: .rect(cornerRadius: corner + 4)).accessibilityElement(children: .contain).accessibilityLabel(t("discover.week"))
    }
}
private struct VoteOptions: View {
    var round: Round, members: [Member], start: String, busy: Bool, error: (any Error)?, open: (String) -> Void, takePart: ([String]) -> Void
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    var body: some View {
        SheetPage(t("discover.options")) {
            WeekPicker(start: start, open: open)
            ErrorText(error)
            SectionTitle(t("discover.voters"))
            VStack(spacing: 4) {
                ForEach(members) { member in
                    let active = round.membershipIds.contains(member.membershipId)
                    Toggle(isOn: Binding { active } set: { _ in takePart(active ? round.membershipIds.filter { $0 != member.membershipId } : round.membershipIds + [member.membershipId]) }) {
                        HStack(spacing: 10) { Avatar(member: member, household: household.id, size: 30); Text(member.login) }
                    }
                    .toggleStyle(TickToggle()).disabled(busy || household.connection.offline || (active && round.membershipIds.count == 1))
                }
            }
            Text(t("discover.gestures")).quiet()
            WebLink(title: t("discover.amounts"), fragment: "admin").font(.interface(16, .medium))
        }
        .presentationDetents([.medium, .large])
    }
}
/// Finds a dish by name or mood instead of waiting for its card.
private struct WishSheet: View {
    var choices: [Schemas.OwnChoice], error: (any Error)?, busy: Bool, wish: (String) -> Void
    @Environment(\.t) private var t
    @State private var search = RecipeSearch()
    @State private var asked = ""
    var body: some View {
        SearchSheet(title: t("wish.title"), hint: t("wish.hint"), search: search, types: Choices.plannable, shows: \.plannable) { recipe in
            let wished = choices.contains { $0.recipe.id == recipe.id && $0.choice == "favorite" }
            VStack(alignment: .leading, spacing: 0) {
                RecipeRow(recipe: recipe)
                if recipe.servings == nil { Text(t("library.unknownServings")).quiet() }
                else {
                    Button { asked = recipe.id; wish(recipe.id) } label: { HStack(spacing: 8) { IconView(wished ? .check : .fav, size: 18); Text(t(wished ? "wish.done" : "wish.add")) } }
                        .buttonStyle(.quiet).disabled(busy || wished).accessibilityLabel(t(wished ? "wish.doneFor" : "wish.addFor", ["title": .text(recipe.title)]))
                }
                // The answer belongs where the finger is, not at the top of a long list.
                if asked == recipe.id, let error { ErrorText(error).padding(.top, 8) }
            }
            .padding(.bottom, 16)
        }
    }
}
