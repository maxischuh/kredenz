import KredenzKit
import SwiftUI

/// One card at a time, from edge to edge. The server decides which card comes next and when the week is covered.
struct Deck: View {
    var round: Round, offline: Bool, error: (any Error)?, undo: (() -> Void)?, wish: () -> Void, options: () -> Void, vote: (String, String) -> Void
    @Environment(\.accessibilityReduceMotion) private var still
    @Environment(\.t) private var t
    @State private var offset = CGSize.zero
    @State private var choice: String?
    @State private var leaving = false
    @State private var detail: RecipeCard?
    @State private var cast = 0

    var body: some View {
        let next = round.queue.first
        GeometryReader { space in
            ZStack {
                Color.photoShade
                if let next {
                    if round.queue.count > 1 { Card(recipe: round.queue[1].recipe, space: space).id(round.queue[1].recipe.id).accessibilityHidden(true) }
                    Card(recipe: next.recipe, space: space)
                        .overlay { if let choice { stamp(choice) } }
                        .clipShape(.rect(cornerRadius: offset == .zero ? 0 : 38))
                        .offset(offset).rotationEffect(.degrees(still ? 0 : offset.width * 0.035)).opacity(still && leaving ? 0 : 1)
                        .id(next.recipe.id).transition(.identity)
                        .onTapGesture { detail = next.recipe }.gesture(drag(next.recipe, space.size))
                        .accessibilityElement(children: .combine).accessibilityAddTraits(.isButton).accessibilityHint(t("discover.details")).accessibilityIdentifier("card")
                        .accessibilityActions { ForEach(Self.choices, id: \.self) { choice in Button(Self.name(choice, t)) { vote(next.recipe.id, choice) } } }
                } else { ProgressView().tint(Color.onPhoto).controlSize(.large) }
                VStack(spacing: 0) {
                    top(next?.dishType).padding(.top, space.safeAreaInsets.top + 4)
                    Spacer()
                    VoteButtons(onPhoto: true) { choice in if let next { leave(next.recipe, choice, space.size) } }.disabled(next == nil || leaving).padding(.bottom, space.safeAreaInsets.bottom + 10)
                }
                .padding(.horizontal, .pagePadding)
            }
            .frame(width: space.size.width, height: space.size.height + space.safeAreaInsets.top + space.safeAreaInsets.bottom).ignoresSafeArea()
        }
        .background(Color.photoShade.ignoresSafeArea()).toolbar(.hidden, for: .navigationBar)
        .sensoryFeedback(trigger: choice) { _, new in new == nil ? nil : .impact(weight: .medium) }
        .sensoryFeedback(.success, trigger: cast)
        .onChange(of: next?.recipe.id) { offset = .zero; choice = nil; leaving = false }
        .sheet(item: $detail) { recipe in CardDetails(recipe: recipe, round: round.id) { choice in detail = nil; vote(recipe.id, choice); cast += 1 } }
    }

    static let choices = ["no", "maybe", "favorite", "yes"]
    static func name(_ choice: String, _ t: Translator) -> String { t(choice == "no" ? "discover.skip" : "discover." + choice) }

    // MARK: Above the card

    private func top(_ kind: String?) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            let voted = Double(round.ownChoices.count)
            ProgressView(value: voted, total: max(1, voted + Double(round.remaining.least))).tint(Color.onPhoto).background(Color.onPhoto.opacity(0.3), in: .capsule).accessibilityLabel(t("discover.progress"))
            HStack(alignment: .center, spacing: 0) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(kind.map { t("discover.goal." + $0) } ?? t("discover.title")).font(.headline(27)).lineLimit(1).minimumScaleFactor(0.7).accessibilityAddTraits(.isHeader)
                    Text(t("discover.left", ["range": .text(round.remaining.text)])).font(.quiet(17))
                }
                Spacer(minLength: 4)
                if offline { IconView(.offline, size: 20).frame(width: 40, height: 44).accessibilityLabel(t("sync.connection.offline")) }
                if let undo { button(.undo, "discover.undo", undo).accessibilityIdentifier("undo-vote") }
                button(.search, "wish.title", wish).disabled(offline).opacity(offline ? 0.4 : 1)
                button(.sliders, "discover.options", options).padding(.trailing, -10)
            }
            if let error { Text(t.error(error)).font(.interface(15, .medium)).padding(12).background(Color.photoShade.opacity(0.85), in: .rect(cornerRadius: .radius)).accessibilityIdentifier("error") }
        }
        .foregroundStyle(Color.onPhoto).dynamicTypeSize(...DynamicTypeSize.accessibility1).shadow(color: .black.opacity(0.35), radius: 8)
    }
    private func button(_ icon: Icon, _ key: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { IconView(icon, size: 22).frame(width: 44, height: 44).contentShape(.circle) }.buttonStyle(.plain).accessibilityLabel(t(key))
    }

    // MARK: Swiping

    private func stamp(_ choice: String) -> some View {
        HStack(spacing: 10) { IconView(VoteButtons.icon(choice), size: 28); Text(Self.name(choice, t)).font(.headline(30)) }
            .foregroundStyle(Color.onAccent).padding(.horizontal, 24).padding(.vertical, 12).background(Color.accentOrange, in: .capsule).transition(.scale(scale: 0.8).combined(with: .opacity)).accessibilityHidden(true)
    }
    private static func direction(_ move: CGSize, _ least: CGFloat) -> String? {
        let x = abs(move.width), y = abs(move.height)
        guard max(x, y) >= least else { return nil }
        if x > y * 1.25 { return move.width > 0 ? "yes" : "no" }
        if y > x * 1.25 { return move.height < 0 ? "favorite" : "maybe" }
        return nil
    }
    private func drag(_ recipe: RecipeCard, _ size: CGSize) -> some Gesture {
        DragGesture(minimumDistance: 8)
            .onChanged { value in
                guard !leaving else { return }
                offset = value.translation
                let now = Self.direction(value.translation, 80)
                if now != choice { withAnimation(.snappy(duration: 0.15)) { choice = now } }
            }
            .onEnded { value in
                guard !leaving else { return }
                // A quick flick counts like a long pull in the same direction.
                let flick = Self.direction(value.predictedEndTranslation, 260)
                if let choice = choice ?? (Self.direction(value.translation, 30) == flick ? flick : nil) { leave(recipe, choice, size) }
                else { withAnimation(.spring(duration: 0.35, bounce: 0.3)) { offset = .zero } }
            }
    }
    /// The card leaves in the direction of the choice, then the next one is already there.
    private func leave(_ recipe: RecipeCard, _ choice: String, _ size: CGSize) {
        guard !leaving else { return }
        leaving = true; cast += 1
        withAnimation(.snappy(duration: 0.12)) { self.choice = choice }
        withAnimation(.easeIn(duration: 0.24)) {
            if !still {
                offset = switch choice {
                case "yes": CGSize(width: size.width * 1.5, height: offset.height)
                case "no": CGSize(width: -size.width * 1.5, height: offset.height)
                case "favorite": CGSize(width: offset.width, height: -size.height * 1.4)
                default: CGSize(width: offset.width, height: size.height * 1.4)
                }
            }
        } completion: { vote(recipe.id, choice) }
    }
}

private struct Card: View {
    var recipe: RecipeCard, space: GeometryProxy
    @Environment(\.t) private var t
    var body: some View {
        ZStack(alignment: .bottom) {
            if recipe.thumbnailUrl == nil {
                RadialGradient(colors: [.plate, .plateRim], center: .init(x: 0.68, y: 0.32), startRadius: 0, endRadius: space.size.height * 0.55)
                IconView(.bowl, size: 84).foregroundStyle(Color.onPhoto).frame(maxHeight: .infinity).offset(y: -space.size.height * 0.16)
            } else { Photo(recipe.thumbnailUrl, pixels: Photo.large, empty: .photoShade) }
            LinearGradient(stops: [.init(color: .photoShade.opacity(0.62), location: 0), .init(color: .clear, location: 0.24), .init(color: .clear, location: 0.42), .init(color: .photoShade.opacity(0.9), location: 0.78), .init(color: .photoShade, location: 1)], startPoint: .top, endPoint: .bottom)
            VStack(alignment: .leading, spacing: 10) {
                Text([(recipe.emojis ?? []).prefix(3).joined(separator: " "), recipe.cuisine.map { t("cuisine." + $0) } ?? recipe.tags.first ?? ""].filter { !$0.isEmpty }.joined(separator: "  ")).font(.interface(15, .semibold))
                DisplayTitle(recipe.title)
                KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition, color: .onPhoto, quietColor: .onPhoto.opacity(0.85))
                if recipe.nutrition.status != "complete" { Text(t(recipe.nutrition.status == "needs_review" ? "nutrition.review" : recipe.nutrition.status == "partial" ? "nutrition.partialDay" : "nutrition.unknown")).font(.quiet(16)) }
            }
            .foregroundStyle(Color.onPhoto).dynamicTypeSize(...DynamicTypeSize.accessibility1).padding(.horizontal, .pagePadding).padding(.bottom, space.safeAreaInsets.bottom + 122).frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(width: space.size.width, height: space.size.height + space.safeAreaInsets.top + space.safeAreaInsets.bottom).contentShape(.rect)
    }
}

struct VoteButtons: View {
    var current: String?, onPhoto = false, vote: (String) -> Void
    init(current: String? = nil, onPhoto: Bool = false, vote: @escaping (String) -> Void) { self.current = current; self.onPhoto = onPhoto; self.vote = vote }
    @Environment(\.t) private var t
    static func icon(_ choice: String) -> Icon { switch choice { case "yes": .yes; case "no": .no; case "maybe": .maybe; default: .fav } }
    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            ForEach(Deck.choices, id: \.self) { choice in
                let strong = current == nil ? choice == "yes" : current == choice
                Button { vote(choice) } label: {
                    VStack(spacing: 6) {
                        IconView(Self.icon(choice), size: 26).foregroundStyle(strong ? Color.onAccent : .highlight).frame(width: 62, height: 62).background(strong ? Color.accentOrange : .surface, in: .circle)
                        Text(Deck.name(choice, t)).font(.interface(14, .medium)).dynamicTypeSize(...DynamicTypeSize.accessibility1).foregroundStyle(onPhoto ? Color.onPhoto : .ink).lineLimit(1).minimumScaleFactor(0.7)
                    }
                    .frame(maxWidth: .infinity).contentShape(.rect)
                }
                .buttonStyle(.plain).accessibilityAddTraits(current == choice ? .isSelected : []).accessibilityIdentifier("vote-" + choice)
            }
        }
    }
}

/// The recipe behind a card, in the version people vote on.
private struct CardDetails: View {
    var recipe: RecipeCard, round: String, vote: (String) -> Void
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var detail = Reader<RecipeDetail>()
    @State private var portions: Double?
    var body: some View {
        SheetPage(recipe.title) {
            KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition)
            Tags(recipe: recipe)
            VStack(alignment: .leading, spacing: 4) {
                Text(recipe.servings.map(t.servings) ?? t("library.unknownServings"))
                if let minutes = recipe.activeMin { Text(t("library.activeTime", ["time": .text(t.count("time.minutes", minutes))])) }
            }
            .quiet()
            ErrorText(detail.visibleError)
            if let value = detail.value {
                ForEach(Array(value.warnings.enumerated()), id: \.offset) { Notice(t("errors." + $1)) }
                if let text = value.description, !text.isEmpty { Text(text).font(.quiet(19)) }
                RecipeContent(ingredients: value.ingredients, instructions: value.instructions, servings: value.servings.flatMap(Double.init), portions: $portions, title: value.title)
            } else if detail.error == nil { Loading(text: t("library.loadingDetail")) }
            SectionTitle(t("recipe.nutrition"))
            NutritionSummary(value: recipe.nutrition)
        }
        .safeAreaInset(edge: .bottom) { VoteButtons(vote: vote).padding(.horizontal, .pagePadding).padding(.top, 12).padding(.bottom, 4).background(Color.page).overlay(alignment: .top) { Hairline() } }
        .task { await detail.load("/rounds/\(round)/recipes/\(recipe.id)", from: household) }
        .presentationDetents([.large])
    }
}
