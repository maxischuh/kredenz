import SwiftUI

/// The icons made by ios/Tools/icons.py. iOS itself remembers the choice.
enum AppIcon: String, CaseIterable {
    case drawn = "AppIcon", orange = "IconOrange", sage = "IconSage", plum = "IconPlum"
    case initial = "IconInitial", italic = "IconItalic", soup = "IconSoup", steam = "IconSteam"

    static var current: AppIcon { UIApplication.shared.alternateIconName.flatMap(AppIcon.init) ?? .drawn }
    /// iOS also reports an error if only its own message about the change could not appear, so the icon itself decides.
    func use() async throws {
        do { try await UIApplication.shared.setAlternateIconName(self == .drawn ? nil : rawValue) } catch where Self.current == self {}
    }
}

struct AppIconPicker: View {
    @Environment(\.t) private var t
    @ScaledMetric private var column: CGFloat = 72
    @State private var chosen = AppIcon.current
    @State private var work = Work()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            SectionTitle(t("ios.icon.title"))
            ErrorText(work.error)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: column), spacing: 8, alignment: .top)], spacing: 14) {
                ForEach(AppIcon.allCases, id: \.self) { icon in
                    Button { choose(icon) } label: { label(icon) }
                        .buttonStyle(.plain).disabled(work.busy)
                        .accessibilityIdentifier("icon-" + icon.rawValue)
                        .accessibilityAddTraits(icon == chosen ? .isSelected : [])
                }
            }
            Text(t("ios.icon.hint")).quiet(16)
        }
        .sensoryFeedback(.selection, trigger: chosen)
    }
    private func label(_ icon: AppIcon) -> some View {
        VStack(spacing: 6) {
            // The picture has its own dark version, like the icon on the Home Screen.
            Image(icon.rawValue + "Preview").resizable().frame(width: 60, height: 60).padding(4)
                .overlay { RoundedRectangle(cornerRadius: 18, style: .continuous).strokeBorder(icon == chosen ? Color.highlight : .clear, lineWidth: 2.5) }
            Text(t("ios.icon." + icon.rawValue)).font(.interface(13, icon == chosen ? .semibold : .regular)).multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity).contentShape(.rect)
    }
    private func choose(_ icon: AppIcon) {
        guard icon != chosen else { return }
        chosen = icon
        work.run { defer { chosen = .current }; try await icon.use() }
    }
}
