import SwiftUI

/// The three families of Kredenz. Every size follows the text size chosen in iOS.
/// Bold headlines play against light italics; two neighboring lines never share both.
extension Font {
    /// Flared capitals, only for the nameplate, the lead story, a recipe page and the Discover card.
    static func display(_ size: CGFloat) -> Font { .custom("Federo-Regular", size: size, relativeTo: .largeTitle) }
    static func headline(_ size: CGFloat) -> Font { .custom("EBGaramond-SemiBold", size: size, relativeTo: size > 30 ? .largeTitle : .title2) }
    static func quiet(_ size: CGFloat = 17) -> Font { .custom("EBGaramond-Italic", size: size, relativeTo: .callout) }
    static let section = Font.custom("EBGaramond-MediumItalic", size: 28, relativeTo: .title)
    static func reading(_ size: CGFloat = 21, bold: Bool = false) -> Font { .custom(bold ? "EBGaramond-Bold" : "EBGaramond-Regular", size: size, relativeTo: .title3) }
    static func interface(_ size: CGFloat = 17, _ weight: Face = .regular) -> Font { .custom(weight.name, size: size, relativeTo: size < 14 ? .caption : size < 16 ? .subheadline : .body) }
    static let kicker = Font.custom("Figtree-Bold", size: 12, relativeTo: .caption)

    enum Face {
        case regular, medium, semibold, bold
        var name: String { switch self { case .regular: "Figtree-Regular"; case .medium: "Figtree-Medium"; case .semibold: "Figtree-SemiBold"; case .bold: "Figtree-Bold" } }
    }
}

extension View {
    func kicker(_ color: Color = .highlight) -> some View { font(.kicker).tracking(1.2).textCase(.uppercase).foregroundStyle(color) }
    func quiet(_ size: CGFloat = 17) -> some View { font(.quiet(size)).foregroundStyle(Color.muted) }
}

/// The title of a page, larger than the nameplate and aligned left, so the two never look alike.
struct PageTitle<Actions: View>: View {
    var title: String
    @ViewBuilder var actions: Actions
    init(_ title: String, @ViewBuilder actions: () -> Actions = { EmptyView() }) { self.title = title; self.actions = actions() }
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 4) {
            Text(title).font(.headline(42)).tracking(-0.9).lineLimit(1).minimumScaleFactor(0.6).accessibilityAddTraits(.isHeader)
            Spacer(minLength: 8)
            actions
        }
        .padding(.top, 10)
    }
}
struct SectionTitle: View {
    var title: String
    init(_ title: String) { self.title = title }
    var body: some View { Text(title).font(.section).tracking(-0.3).accessibilityAddTraits(.isHeader) }
}
