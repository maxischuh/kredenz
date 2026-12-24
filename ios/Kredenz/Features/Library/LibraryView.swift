import KredenzKit
import SwiftUI

struct LibraryView: View {
    @Environment(Household.self) private var household
    @Environment(\.t) private var t
    @State private var search = RecipeSearch()
    @State private var adding = false
    @State private var path: [String] = []
    @Namespace private var zoom

    private struct Key: Hashable { var filters: RecipeFilters, version: Int, epoch: Int }

    var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    PageTitle(t("nav.library")) {
                        FilterMenu(filters: $search.filters)
                        IconButton(.plus, t("ios.recipe.add")) { adding = true }.padding(.trailing, -11)
                    }
                    if search.loaded { Text(t.count(search.filters.active ? "search.found" : "library.recipeCount", search.total)).quiet().padding(.bottom, 14) }
                    if let error = search.error, !((error as? APIError)?.isPassing == true && search.loaded && search.shown == search.filters) { ErrorText(error).padding(.vertical, 10) }
                    if !search.loaded, search.error == nil { Loading(text: t("library.loading")) }
                    results
                }
                .padding(.horizontal, .pagePadding).padding(.bottom, 24)
            }
            .background(Color.page).scrollDismissesKeyboard(.immediately)
            .searchable(text: $search.filters.text, placement: .navigationBarDrawer(displayMode: .always), prompt: t("search.placeholder"))
            .header(["/recipes"])
            .refreshable { await search.load(from: household) }
            .navigationDestination(for: String.self) { id in RecipeView(id: id).navigationTransition(.zoom(sourceID: id, in: zoom)) }
        }
        .task(id: Key(filters: search.filters, version: household.version, epoch: household.connection.epoch)) { await search.load(from: household) }
        .sheet(isPresented: $adding) { WebImportSheet { path = [$0] } }
    }

    @ViewBuilder private var results: some View {
        if search.loaded, search.items.isEmpty, search.error == nil {
            if search.filters.active { Text(t(search.filters.cuisine.isEmpty ? "search.none" : "search.noneCuisine")).quiet().padding(.vertical, 20) }
            else { EmptyHint(t("library.emptyTitle"), hint: t("library.emptyDescription")) { Button(t("ios.recipe.add")) { adding = true }.buttonStyle(.main) } }
        }
        ForEach(search.items) { recipe in
            let lead = recipe.id == search.items.first?.id && search.shown?.active != true
            NavigationLink(value: recipe.id) { if lead { LeadStory(recipe: recipe, zoom: zoom) } else { RecipeRow(recipe: recipe, zoom: zoom) } }
                .buttonStyle(.row).accessibilityLabel(t("library.open", ["title": .text(recipe.title)])).accessibilityIdentifier("recipe")
            Hairline()
        }
        if search.hasMore {
            Loading(text: t("library.loading")).onAppear { Task { await search.more(from: household) } }
        }
    }
}

/// The first recipe opens the library like the lead story of a magazine.
private struct LeadStory: View {
    var recipe: RecipeCard, zoom: Namespace.ID
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Tags(recipe: recipe)
            Text(recipe.title.uppercased()).font(.display(38)).lineSpacing(-2).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
            if recipe.thumbnailUrl != nil { Photo(recipe.thumbnailUrl, pixels: 900).aspectRatio(4 / 3, contentMode: .fit).clipShape(.rect(cornerRadius: .radius)).matchedTransitionSource(id: recipe.id, in: zoom) }
            KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition).padding(.top, 4)
        }
        .padding(.top, 6).padding(.bottom, 20)
    }
}
struct RecipeRow: View {
    var recipe: RecipeCard, zoom: Namespace.ID? = nil
    var body: some View {
        HStack(alignment: .top, spacing: 16) {
            VStack(alignment: .leading, spacing: 6) {
                Text(recipe.title).font(.headline(24)).tracking(-0.25).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                KeyFacts(minutes: recipe.totalMin, nutrition: recipe.nutrition, compact: true)
                RowTags(recipe: recipe)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Photo(recipe.thumbnailUrl).frame(width: 92, height: 92).clipShape(.rect(cornerRadius: .radiusSmall)).modifier(ZoomSource(id: recipe.id, zoom: zoom))
        }
        .padding(.vertical, 16)
    }
}
private struct RowTags: View {
    var recipe: RecipeCard
    @Environment(\.t) private var t
    var body: some View {
        Text((recipe.dishTypes.map { t("dish." + $0) } + [recipe.cuisine.map { t("cuisine." + $0) }].compactMap(\.self)).joined(separator: " · ")).quiet(16).lineLimit(1)
    }
}
private struct ZoomSource: ViewModifier {
    var id: String, zoom: Namespace.ID?
    func body(content: Content) -> some View { if let zoom { content.matchedTransitionSource(id: id, in: zoom) } else { content } }
}

/// Type, cuisine and time in one menu. The icon is filled while something is chosen.
struct FilterMenu: View {
    @Binding var filters: RecipeFilters
    var types = Choices.dishTypes
    @Environment(\.t) private var t
    var body: some View {
        Menu {
            Picker(selection: $filters.type) { Text(t("ios.filter.any")).tag(""); ForEach(types, id: \.self) { Text(t("dish." + $0)).tag($0) } } label: { Text(t("dish.all")) }.pickerStyle(.menu)
            Picker(selection: $filters.cuisine) { Text(t("ios.filter.any")).tag(""); ForEach(Choices.cuisines, id: \.self) { Text(t("cuisine." + $0)).tag($0) } } label: { Text(t("cuisine.all")) }.pickerStyle(.menu)
            Picker(selection: $filters.minutes) { Text(t("ios.filter.any")).tag(0); ForEach(Choices.minutes, id: \.self) { Text(t.count("search.upTo", $0)).tag($0) } } label: { Text(t("search.anyTime")) }.pickerStyle(.menu)
            if filters.narrowed { Divider(); Button(t("search.clear"), role: .destructive) { let text = filters.text; filters = RecipeFilters(); filters.text = text } }
        } label: {
            IconView(.sliders, size: 21).frame(width: 44, height: 44).background { if filters.narrowed { Circle().fill(Color.action).padding(3) } }.contentShape(.circle)
        }
        .foregroundStyle(Color.highlight).accessibilityLabel(t(filters.narrowed ? "ios.filter.active" : "ios.filter.title"))
    }
}

/// Adds one recipe from its web address. The server reads the page, never the phone.
private struct WebImportSheet: View {
    var open: (String) -> Void
    @Environment(Household.self) private var household
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    @State private var address = ""
    @State private var result: Schemas.WebImportResult?
    @State private var work = Work()

    var body: some View {
        SheetPage(t("ios.recipe.add")) {
            Labeled(t("webImport.address")) {
                HStack(spacing: 8) {
                    TextField("", text: $address).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled().submitLabel(.go).onSubmit(start).accessibilityIdentifier("address")
                    if address.isEmpty { PasteButton(payloadType: String.self) { values in Task { @MainActor in address = values.first ?? "" } }.labelStyle(.iconOnly).buttonBorderShape(.capsule).tint(.highlight) }
                }
                .modifier(FieldBox())
            }
            Text(t("webImport.hint")).quiet()
            ErrorText(work.error)
            if work.busy { Loading(text: t("webImport.reading")) }
            else { Button(t("webImport.start"), action: start).buttonStyle(.mainWide).disabled(address.trimmingCharacters(in: .whitespaces).isEmpty) }
            if let result {
                Notice(icon: .check) {
                    Text(t("webImport." + result.result, ["title": .text(result.title)]))
                    ForEach(result.warnings, id: \.self) { Text(t("errors." + $0)).quiet() }
                    Button(t("webImport.open")) { dismiss(); open(result.recipeId) }.buttonStyle(.quiet)
                }
            }
            WebLink(title: t("import.fileTitle"), fragment: "library").font(.interface(16, .medium)).padding(.top, 8)
        }
        .presentationDetents([.medium, .large])
    }
    private func start() {
        let url = address.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !url.isEmpty else { return }
        result = nil
        work.run {
            result = try await household.api.send("POST", household.root + "/imports/url", Schemas.WebImport(url: url))
            address = ""
            household.changed()
        }
    }
}
