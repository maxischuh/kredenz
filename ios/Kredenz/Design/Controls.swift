import KredenzKit
import SwiftUI

// MARK: Buttons

/// The main action of a screen.
struct MainButton: ButtonStyle {
    var wide = false
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.interface(17, .semibold)).multilineTextAlignment(.center)
            .padding(.horizontal, 20).padding(.vertical, 12).frame(maxWidth: wide ? .infinity : nil, minHeight: 48)
            .background(Color.action, in: .capsule).foregroundStyle(Color.ink)
            .opacity(configuration.isPressed ? 0.5 : enabled ? 1 : 0.55).contentShape(.capsule)
    }
}
struct QuietButton: ButtonStyle {
    var color = Color.highlight, wide = false
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.interface(16, .semibold)).multilineTextAlignment(.center)
            .padding(.horizontal, 18).padding(.vertical, 11).frame(maxWidth: wide ? .infinity : nil, minHeight: 46)
            .background(Color.soft, in: .capsule).foregroundStyle(color)
            .opacity(configuration.isPressed ? 0.5 : enabled ? 1 : 0.55).contentShape(.capsule)
    }
}
/// Touching a row tints it from edge to edge.
struct RowButton: ButtonStyle {
    var bleed: CGFloat = .pagePadding
    /// Whether a press colors the row.
    var marks = true
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.contentShape(.rect)
            .background { if configuration.isPressed, marks { Color.soft.padding(.horizontal, -bleed) } }
    }
}
extension ButtonStyle where Self == MainButton {
    static var main: MainButton { MainButton() }
    static var mainWide: MainButton { MainButton(wide: true) }
}
extension ButtonStyle where Self == QuietButton {
    static var quiet: QuietButton { QuietButton() }
    static var quietWide: QuietButton { QuietButton(wide: true) }
}
extension ButtonStyle where Self == RowButton { static var row: RowButton { RowButton() } }

struct IconButton: View {
    var icon: Icon, label: String, size: CGFloat = 21, action: () -> Void
    init(_ icon: Icon, _ label: String, size: CGFloat = 21, action: @escaping () -> Void) { self.icon = icon; self.label = label; self.size = size; self.action = action }
    var body: some View {
        Button(action: action) { IconView(icon, size: size).frame(width: 44, height: 44).contentShape(.circle) }
            .foregroundStyle(Color.highlight).accessibilityLabel(label)
    }
}

// MARK: Messages

/// A tinted box for something that needs attention.
struct Notice<Content: View>: View {
    var icon: Icon?
    @ViewBuilder var content: Content
    init(icon: Icon? = nil, @ViewBuilder content: () -> Content) { self.icon = icon; self.content = content() }
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            if let icon { IconView(icon, size: 22).alignmentGuide(.firstTextBaseline) { $0[.bottom] - 5 } }
            VStack(alignment: .leading, spacing: 8) { content }.frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.interface(16, .medium)).padding(16).background(Color.tint, in: .rect(cornerRadius: .radius))
    }
}
extension Notice where Content == Text {
    init(_ text: String, icon: Icon? = nil) { self.init(icon: icon) { Text(text) } }
}
struct ErrorText: View {
    var error: (any Error)?
    @Environment(\.t) private var t
    init(_ error: (any Error)?) { self.error = error }
    var body: some View {
        if let error {
            Text(t.error(error)).font(.interface(16, .medium)).foregroundStyle(Color.danger).frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("error")
        }
    }
}
/// Says what is missing and what to do about it.
struct EmptyHint<Actions: View>: View {
    var title: String, hint: String?
    @ViewBuilder var actions: Actions
    init(_ title: String, hint: String? = nil, @ViewBuilder actions: () -> Actions = { EmptyView() }) { self.title = title; self.hint = hint; self.actions = actions() }
    var body: some View {
        VStack(spacing: 14) {
            Bowl(height: 58).foregroundStyle(Color.hairline.opacity(3)).padding(.bottom, 4)
            Text(title).font(.headline(24)).multilineTextAlignment(.center)
            if let hint { Text(hint).quiet().multilineTextAlignment(.center) }
            actions.padding(.top, 6)
        }
        .frame(maxWidth: .infinity).padding(.vertical, 44)
    }
}
struct Loading: View {
    var text: String
    var body: some View { HStack(spacing: 10) { ProgressView().tint(.accentOrange); Text(text).quiet() }.frame(maxWidth: .infinity, alignment: .center).padding(.vertical, 30) }
}
struct Hairline: View {
    var color = Color.hairline
    var body: some View { color.frame(height: 1).accessibilityHidden(true) }
}

// MARK: Actions with a waiting time

/// Runs one piece of work at a time and keeps its error for the form that started it.
@Observable final class Work {
    private(set) var busy = false
    var error: (any Error)?
    func run(_ work: @escaping () async throws -> Void, then done: @escaping () -> Void = {}) {
        guard !busy else { return }
        busy = true; error = nil
        Task {
            do { try await work(); busy = false; done() }
            catch is CancellationError { busy = false }
            catch { busy = false; self.error = error }
        }
    }
}

// MARK: Fields

struct FieldBox: ViewModifier {
    func body(content: Content) -> some View {
        content.font(.interface(17)).padding(.horizontal, 13).frame(minHeight: 48)
            .background(Color.surface, in: .rect(cornerRadius: .radiusSmall))
            .overlay { RoundedRectangle(cornerRadius: .radiusSmall).strokeBorder(Color.outline, lineWidth: 1) }
    }
}
struct Labeled<Content: View>: View {
    var label: String
    @ViewBuilder var content: Content
    init(_ label: String, @ViewBuilder content: () -> Content) { self.label = label; self.content = content() }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) { Text(label).font(.interface(15, .medium)).accessibilityHidden(true); content.accessibilityLabel(label) }
    }
}
struct TextBox: View {
    var label: String
    @Binding var text: String
    var limit = 300
    var body: some View {
        Labeled(label) { TextField("", text: $text).modifier(FieldBox()).onChange(of: text) { if text.count > limit { text = String(text.prefix(limit)) } } }
    }
}
/// A typed quantity. Keeps what was typed and reports the canonical value, or nil while it is not valid.
struct QuantityBox: View {
    var label: String
    @Binding var value: String?
    var positive = false
    @State private var text = ""
    @State private var shown: String?
    @Environment(\.t) private var t
    private var canonical: String? { Format.parse(text, t.language).flatMap { Format.validQuantity($0, positive: positive) ? $0 : nil } }
    var body: some View {
        Labeled(label) {
            VStack(alignment: .leading, spacing: 4) {
                TextField("", text: $text).keyboardType(.decimalPad).modifier(FieldBox())
                if !text.isEmpty, canonical == nil { Text(t("errors.INVALID_QUANTITY")).font(.interface(14)).foregroundStyle(Color.danger) }
            }
        }
        .onChange(of: text) { shown = canonical; value = canonical }
        .onChange(of: value, initial: true) { if value != shown { shown = value; text = value.map { Format.input($0, t.language) } ?? "" } }
    }
}
/// A choice from a list, always the same field with the same chevron.
struct ChoiceBox<Value: Hashable>: View {
    var label: String
    @Binding var value: Value
    var options: [(Value, String)]
    var body: some View {
        Labeled(label) {
            Menu {
                Picker(label, selection: $value) { ForEach(options, id: \.0) { Text($0.1).tag($0.0) } }
            } label: {
                HStack { Text(options.first { $0.0 == value }?.1 ?? "").lineLimit(1); Spacer(); IconView(.down, size: 16).foregroundStyle(Color.highlight) }.modifier(FieldBox())
            }
            .accessibilityValue(options.first { $0.0 == value }?.1 ?? "")
        }
    }
}
struct MomentBox: View {
    var label: String
    @Binding var date: Date
    var range: ClosedRange<Date>?
    @Environment(\.t) private var t
    var body: some View {
        HStack {
            Text(label).font(.interface(16, .medium)).accessibilityHidden(true)
            Spacer()
            Group { if let range { DatePicker(label, selection: $date, in: range) } else { DatePicker(label, selection: $date) } }
                .labelsHidden().environment(\.timeZone, TimeZone(identifier: t.zone) ?? .current).tint(.highlight)
        }
        .frame(minHeight: 46)
    }
}
/// The round tick of the lists.
struct Tick: View {
    var checked: Bool, color = Color.accentOrange, mark = Color.onAccent
    var body: some View {
        ZStack {
            Circle().strokeBorder(checked ? color : .outline, lineWidth: 1.5)
            if checked { Circle().fill(color); IconView(.check, size: 15).foregroundStyle(mark).fontWeight(.bold) }
        }
        .frame(width: 26, height: 26)
    }
}
struct TickToggle: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            HStack(alignment: .center, spacing: 12) { Tick(checked: configuration.isOn); configuration.label.multilineTextAlignment(.leading); Spacer(minLength: 0) }.contentShape(.rect)
        }
        .buttonStyle(.plain).frame(minHeight: 44).font(.interface(16, .medium)).accessibilityRepresentation { Toggle(isOn: configuration.$isOn) { configuration.label } }
    }
}

// MARK: Sheets

/// A sheet with a title in the page's own type and a close control.
struct SheetPage<Content: View>: View {
    var title: String
    @ViewBuilder var content: Content
    @Environment(\.dismiss) private var dismiss
    @Environment(\.t) private var t
    init(_ title: String, @ViewBuilder content: () -> Content) { self.title = title; self.content = content() }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(alignment: .top) {
                    Text(title).font(.headline(28)).tracking(-0.3).accessibilityAddTraits(.isHeader)
                    Spacer()
                    Button { dismiss() } label: { IconView(.no, size: 15).frame(width: 34, height: 34).background(Color.soft, in: .circle) }
                        .foregroundStyle(Color.highlight).accessibilityLabel(t("actions.close"))
                }
                content
            }
            .padding(.horizontal, .pagePadding).padding(.top, 26).padding(.bottom, 30)
        }
        .scrollBounceBehavior(.basedOnSize).foregroundStyle(Color.ink).font(.interface()).scrollDismissesKeyboard(.interactively)
        .presentationBackground(Color.page).presentationDragIndicator(.visible).presentationCornerRadius(28)
    }
}

/// Places its children in lines, like words.
struct Flow: Layout {
    var spacing: CGFloat = 8
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize { place(subviews, proposal.width ?? .infinity).size }
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (view, point) in zip(subviews, place(subviews, bounds.width).points) { view.place(at: CGPoint(x: bounds.minX + point.x, y: bounds.minY + point.y), proposal: .unspecified) }
    }
    private func place(_ subviews: Subviews, _ width: CGFloat) -> (points: [CGPoint], size: CGSize) {
        var points: [CGPoint] = [], x: CGFloat = 0, y: CGFloat = 0, line: CGFloat = 0, widest: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width { x = 0; y += line + spacing; line = 0 }
            points.append(CGPoint(x: x, y: y))
            x += size.width + spacing; line = max(line, size.height); widest = max(widest, x - spacing)
        }
        return (points, CGSize(width: widest, height: y + line))
    }
}
