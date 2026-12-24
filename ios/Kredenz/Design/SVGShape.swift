import SwiftUI

/// Draws the paths of the web app's icons, so both apps share one drawing.
struct SVGShape: Shape {
    let path: Path, box: CGRect
    init(_ data: [String], box: CGRect) {
        path = data.reduce(into: Path()) { $0.addPath(Self.parse($1)) }
        self.box = box
    }
    nonisolated func path(in rect: CGRect) -> Path {
        path.applying(CGAffineTransform(translationX: rect.minX, y: rect.minY).scaledBy(x: rect.width / box.width, y: rect.height / box.height).translatedBy(x: -box.minX, y: -box.minY))
    }

    static func parse(_ text: String) -> Path {
        var path = Path(), numbers: [CGFloat] = [], command: Character = "M", point = CGPoint.zero, start = CGPoint.zero, control: CGPoint?
        let tokens = text.matches(of: /[A-Za-z]|-?(?:\d+\.\d+|\.\d+|\d+)/).map { String($0.output) }

        func run() {
            let relative = command.isLowercase, kind = Character(command.uppercased())
            let count = ["M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7][kind] ?? 0
            if kind == "Z" { path.closeSubpath(); point = start; control = nil; return }
            var rest = numbers[...], first = true
            while rest.count >= count, count > 0 {
                let n = Array(rest.prefix(count))
                rest = rest.dropFirst(count)
                func at(_ i: Int) -> CGPoint { relative ? CGPoint(x: point.x + n[i], y: point.y + n[i + 1]) : CGPoint(x: n[i], y: n[i + 1]) }
                func mirrored() -> CGPoint { control.map { CGPoint(x: 2 * point.x - $0.x, y: 2 * point.y - $0.y) } ?? point }
                var end = point, next: CGPoint?
                switch kind {
                case "M": end = at(0); if first { path.move(to: end); start = end } else { path.addLine(to: end) }
                case "L": end = at(0); path.addLine(to: end)
                case "H": end.x = relative ? point.x + n[0] : n[0]; path.addLine(to: end)
                case "V": end.y = relative ? point.y + n[0] : n[0]; path.addLine(to: end)
                case "C": end = at(4); next = at(2); path.addCurve(to: end, control1: at(0), control2: at(2))
                case "S": end = at(2); next = at(0); path.addCurve(to: end, control1: mirrored(), control2: at(0))
                case "Q": end = at(2); next = at(0); path.addQuadCurve(to: end, control: at(0))
                case "T": end = at(0); let middle = mirrored(); next = middle; path.addQuadCurve(to: end, control: middle)
                case "A": end = at(5); arc(&path, from: point, to: end, radius: n[0], large: n[3] != 0, sweep: n[4] != 0)
                default: break
                }
                point = end; control = next; first = false
            }
        }
        var started = false
        for token in tokens {
            if let letter = token.first, letter.isLetter {
                if started { run() }
                command = letter; numbers = []; started = true
            } else { numbers.append(CGFloat(Double(token) ?? 0)) }
        }
        if started { run() }
        return path
    }
    /// All arcs in the icons are circular.
    private static func arc(_ path: inout Path, from: CGPoint, to: CGPoint, radius: CGFloat, large: Bool, sweep: Bool) {
        let dx = to.x - from.x, dy = to.y - from.y, distance = hypot(dx, dy)
        guard distance > 0 else { return }
        let radius = max(radius, distance / 2)
        let height = sqrt(max(0, radius * radius - distance * distance / 4)) * (large != sweep ? 1 : -1)
        let center = CGPoint(x: (from.x + to.x) / 2 - dy / distance * height, y: (from.y + to.y) / 2 + dx / distance * height)
        path.addArc(center: center, radius: radius, startAngle: .radians(atan2(from.y - center.y, from.x - center.x)),
                    endAngle: .radians(atan2(to.y - center.y, to.x - center.x)), clockwise: !sweep)
    }
}
