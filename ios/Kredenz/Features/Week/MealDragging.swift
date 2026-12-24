import KredenzKit
import SwiftUI
import UIKit

/// A meal in the hand. The week below already shows what letting go would do.
struct MealDrag {
    var meal: Meal
    /// The day under the finger.
    var day: String
    /// The top left corner of the card, inside the days.
    var corner: CGPoint
    var size: CGSize
    /// From the card's corner to the finger.
    var grip: CGSize
    /// The heights of the days as they were at the start. They stay as they are, so days never dance under a resting finger.
    var bands: [(day: String, end: CGFloat)]
    var saved = false, landing = false

    /// The plan as it would be after letting go.
    func preview(_ plan: Plan) -> Plan {
        guard !saved, day != meal.localDate else { return plan }
        return Arrange.applied(PlanChange(meals: Arrange.moving(meal, to: day, in: plan.meals, weekStart: plan.weekStart).map(\.body)), to: plan)
    }
}

/// Where things are on the screen right now. Changing it draws nothing.
@MainActor final class WeekLayout {
    /// The part of each row that can be lifted, inside the days.
    var cards: [String: CGRect] = [:]
    var rows: [String: CGRect] = [:]
    /// The top of the days on the screen.
    var top: CGFloat = 0
    var viewport: ClosedRange<CGFloat> = 0...0
    var scrolled: CGFloat = 0, longest: CGFloat = 0
    var finger = CGPoint.zero
    /// A finger that just let go of a meal must not open it too.
    var dropped = Date.distantPast
}

/// Holding lifts, moving drags, and a quick swipe still scrolls the page.
struct LiftGesture: UIGestureRecognizerRepresentable {
    /// Returns false if there is nothing to lift here.
    var began: (CGPoint) -> Bool, moved: (CGPoint) -> Void, ended: (_ cancelled: Bool) -> Void

    /// The button of a row already holds the finger; the lift may start beside it, but never beside scrolling.
    final class Coordinator: NSObject, UIGestureRecognizerDelegate {
        func gestureRecognizer(_ recognizer: UIGestureRecognizer, shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer) -> Bool { !(other is UIPanGestureRecognizer) }
    }
    func makeCoordinator(converter: CoordinateSpaceConverter) -> Coordinator { Coordinator() }
    func makeUIGestureRecognizer(context: Context) -> UILongPressGestureRecognizer {
        let recognizer = UILongPressGestureRecognizer()
        recognizer.minimumPressDuration = 0.3
        recognizer.delegate = context.coordinator
        return recognizer
    }
    func handleUIGestureRecognizerAction(_ recognizer: UILongPressGestureRecognizer, context: Context) {
        let place = context.converter.location(in: .global)
        switch recognizer.state {
        case .began: if !began(place) { recognizer.isEnabled = false; recognizer.isEnabled = true }
        case .changed: moved(place)
        case .ended: ended(false)
        case .cancelled, .failed: ended(true)
        default: break
        }
    }
}

/// The card under the finger: the same row, lifted off the page.
struct LiftedMeal<Row: View>: View {
    var drag: MealDrag
    @ViewBuilder var row: Row
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var up = false
    var body: some View {
        let raised = up && !drag.landing
        row.frame(width: drag.size.width, height: drag.size.height)
            .background {
                RoundedRectangle(cornerRadius: .radius).fill(Color.surface).padding(.horizontal, -8)
                    .shadow(color: .black.opacity(0.2), radius: 18, y: 8).opacity(raised ? 1 : 0)
            }
            .scaleEffect(raised && !still ? 1.03 : 1)
            .offset(x: drag.corner.x, y: drag.corner.y)
            .allowsHitTesting(false).accessibilityHidden(true)
            .onAppear { withAnimation(.spring(duration: 0.28, bounce: 0.35)) { up = true } }
    }
}

/// The names of the days and the lines between them. They stay in place while meals trade theirs.
struct DayMarks: View {
    /// All rows from top to bottom; a day is named beside its first one.
    var rows: [(id: String, day: String, first: Bool)], places: [String: Anchor<CGRect>], target: String?
    var body: some View {
        GeometryReader { space in
            ForEach(marks(space), id: \.day) { day, top, height in
                Hairline().frame(width: space.size.width).offset(y: top)
                DayLabel(day: day).scaleEffect(target == day ? 1.18 : 1).frame(width: 38, height: height).offset(y: top)
            }
        }
        .allowsHitTesting(false).accessibilityHidden(true)
    }
    /// Counted from the heights alone: a row on its way to another day must not take the name along.
    private func marks(_ space: GeometryProxy) -> [(day: String, top: CGFloat, height: CGFloat)] {
        var top: CGFloat = 0, marks: [(day: String, top: CGFloat, height: CGFloat)] = []
        for row in rows {
            let height = places[row.id].map { space[$0].height } ?? 0
            if row.first { marks.append((row.day, top, height)) }
            top += height
        }
        return marks
    }
}
struct RowPlaces: PreferenceKey {
    static let defaultValue: [String: Anchor<CGRect>] = [:]
    static func reduce(value: inout [String: Anchor<CGRect>], nextValue: () -> [String: Anchor<CGRect>]) { value.merge(nextValue()) { $1 } }
}

/// A firm tap when the meal comes off, a tick for every day, a soft one when it lands.
struct DragFeedback: ViewModifier {
    var meal: String?, day: String?, landing: Bool
    init(drag: MealDrag?) { meal = drag?.meal.id; day = drag?.day; landing = drag?.landing ?? false }
    func body(content: Content) -> some View {
        content
            .sensoryFeedback(trigger: meal) { (_: String?, lifted: String?) -> SensoryFeedback? in lifted == nil ? nil : .impact(weight: .medium) }
            .sensoryFeedback(trigger: day) { (before: String?, now: String?) -> SensoryFeedback? in before == nil || now == nil ? nil : .selection }
            .sensoryFeedback(trigger: landing) { (_: Bool, landing: Bool) -> SensoryFeedback? in landing ? .impact(flexibility: .soft) : nil }
    }
}
