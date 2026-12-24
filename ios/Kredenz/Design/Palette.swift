import SwiftUI

/// The colors of `frontend/src/style.css`: 60% background, 30% text, 10% accent. The accent colors
/// shapes, never text on the background. Dark mode uses the dark shades of the same colors.
extension Color {
    private init(_ light: UInt32, _ dark: UInt32) {
        func color(_ value: UInt32) -> UIColor {
            // Eight digits carry the opacity last, as in CSS.
            let (rgb, alpha) = value > 0xffffff ? (value >> 8, CGFloat(value & 0xff) / 255) : (value, 1)
            return UIColor(red: CGFloat(rgb >> 16 & 0xff) / 255, green: CGFloat(rgb >> 8 & 0xff) / 255, blue: CGFloat(rgb & 0xff) / 255, alpha: alpha)
        }
        let day = color(light), night = color(dark)
        // iOS may ask for the color while drawing on another thread, so this closure must not belong to the main actor.
        self.init(uiColor: UIColor { @Sendable traits in traits.userInterfaceStyle == .dark ? night : day })
    }
    static let page = Color(0xfef2f2, 0x341308)
    static let ink = Color(0x7c2d12, 0xfef2f2)
    static let accentOrange = Color(0xf97316, 0xf97316)
    static let onAccent = Color(0x7c2d12, 0x7c2d12)
    /// Main buttons.
    static let action = Color(0xfdd8be, 0x693009)
    /// The accent, dark enough for text.
    static let highlight = Color(0xa84d0d, 0xfbab73)
    static let muted = Color(0x86574a, 0xdac4bd)
    static let hairline = Color(0x7c2d121f, 0xfef2f224)
    static let tint = Color(0xfee6d5, 0x57200d)
    static let soft = Color(0xf9eae8, 0x5a2410)
    static let outline = Color(0xa87261, 0xb08171)
    static let danger = Color(0xc53030, 0xffb4a6)
    static let surface = Color(0xffffff, 0x451a0b)
    static let rule = Color(0x7c2d12, 0xfef2f2a6)
    /// The shade under text on a photo, the same in both appearances.
    static let photoShade = Color(0x1f0b05, 0x1f0b05)
    /// Behind a Discover card without a photo.
    static let plate = Color(0xae510f, 0xae510f)
    static let plateRim = Color(0x57200d, 0x57200d)
    static let onPhoto = Color(0xfef2f2, 0xfef2f2)

    /// The colors people choose for themselves. They mark who bought something.
    static func person(_ name: String) -> Color {
        switch name {
        case "green": Color(0x22553b, 0x22553b)
        case "teal": Color(0x176a70, 0x176a70)
        case "blue": Color(0x2b5c91, 0x2b5c91)
        case "purple": Color(0x6a4791, 0x6a4791)
        case "pink": Color(0xa5316b, 0xa5316b)
        case "red": Color(0xa5352a, 0xa5352a)
        case "gray": Color(0x59625c, 0x59625c)
        default: accentOrange
        }
    }
    static func onPerson(_ name: String) -> Color { ["green", "teal", "blue", "purple", "pink", "red", "gray"].contains(name) ? .white : onAccent }
}

extension CGFloat {
    static let radiusSmall: CGFloat = 10
    static let radius: CGFloat = 16
    static let pagePadding: CGFloat = 21
}
