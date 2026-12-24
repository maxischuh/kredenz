import CryptoKit
import ImageIO
import KredenzKit
import SwiftUI

/// Loads pictures with the session of the current user and keeps them on the device, so they also show offline.
@MainActor final class Pictures {
    static let shared = Pictures()
    private let memory = NSCache<NSString, UIImage>()
    private var running: [String: Task<UIImage?, Never>] = [:]
    nonisolated private static let folder = URL.cachesDirectory.appending(path: "pictures")
    nonisolated private static let limit = 250_000_000

    private init() {
        memory.totalCostLimit = 80_000_000
        try? FileManager.default.createDirectory(at: Self.folder, withIntermediateDirectories: true)
        Task.detached(priority: .background) { Self.trim() }
    }
    /// What is already in memory can show without a moment of emptiness.
    func ready(_ url: String?, _ pixels: Int) -> UIImage? { url.flatMap { memory.object(forKey: "\($0)@\(pixels)" as NSString) } }

    func load(_ url: String, pixels: Int, from api: API) async -> UIImage? {
        let key = "\(url)@\(pixels)"
        if let image = memory.object(forKey: key as NSString) { return image }
        if let task = running[key] { return await task.value }
        let task = Task<UIImage?, Never> {
            let name = SHA256.hash(data: Data((api.server.origin + url).utf8)).map { String(format: "%02x", $0) }.joined()
            let file = Self.folder.appending(path: name)
            if let image = await Self.read(file, pixels) { return image }
            guard let data = try? await api.picture(url) else { return nil }
            try? data.write(to: file, options: .atomic)
            return await Self.read(file, pixels)
        }
        running[key] = task
        let image = await task.value
        running[key] = nil
        if let image { memory.setObject(image, forKey: key as NSString, cost: Int(image.size.width * image.size.height * image.scale * image.scale * 4)) }
        return image
    }
    /// Pictures belong to a household; another person on this phone should not find them.
    func erase() {
        memory.removeAllObjects()
        try? FileManager.default.removeItem(at: Self.folder)
        try? FileManager.default.createDirectory(at: Self.folder, withIntermediateDirectories: true)
    }

    /// Decodes no more pixels than are shown.
    @concurrent nonisolated private static func read(_ file: URL, _ pixels: Int) async -> UIImage? {
        guard let source = CGImageSourceCreateWithURL(file as CFURL, nil) else { return nil }
        let options = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceShouldCacheImmediately: true, kCGImageSourceThumbnailMaxPixelSize: pixels] as [CFString: Any]
        return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary).map { UIImage(cgImage: $0) }
    }
    nonisolated private static func trim() {
        let keys: Set<URLResourceKey> = [.fileSizeKey, .contentModificationDateKey]
        guard let files = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: Array(keys)) else { return }
        let known = files.compactMap { file in (try? file.resourceValues(forKeys: keys)).map { (file, $0.fileSize ?? 0, $0.contentModificationDate ?? .distantPast) } }.sorted { $0.2 > $1.2 }
        var size = 0
        for (file, bytes, _) in known { size += bytes; if size > limit { try? FileManager.default.removeItem(at: file) } }
    }
}

/// A picture that fills its frame, or a quiet placeholder.
struct Photo: View {
    var url: String?, pixels: Int, label: String?, empty: Color
    @Environment(Session.self) private var session
    @State private var image: UIImage?
    /// `small` is for rows; `large` for the edge-to-edge picture of a recipe.
    static let small = 300, large = 1600
    init(_ url: String?, pixels: Int = Photo.small, label: String? = nil, empty: Color = .soft) { self.url = url; self.pixels = pixels; self.label = label; self.empty = empty }

    var body: some View {
        // The empty color gives the frame; the picture itself never pushes it wider.
        empty
            .overlay {
                if let image = image ?? Pictures.shared.ready(url, pixels) { Image(uiImage: image).resizable().scaledToFill().transition(.opacity) }
                else { IconView(.bowl, size: pixels == Photo.small ? 26 : 54).foregroundStyle(Color.outline.opacity(0.7)) }
            }
            .clipped()
            .task(id: url) {
                image = Pictures.shared.ready(url, pixels)
                guard image == nil, let url, let api = session.api else { return }
                let loaded = await Pictures.shared.load(url, pixels: pixels, from: api)
                withAnimation(.easeOut(duration: 0.2)) { image = loaded }
            }
            .accessibilityElement().accessibilityLabel(label ?? "").accessibilityAddTraits(.isImage).accessibilityHidden(label == nil)
    }
}

/// The initial on the person's color, or their picture.
struct Avatar: View {
    var login: String, color: String, picture: String?, size: CGFloat = 36
    @Environment(Session.self) private var session
    @State private var image: UIImage?
    var body: some View {
        Circle().fill(Color.person(color))
            .overlay {
                if let image { Image(uiImage: image).resizable().scaledToFill() }
                else { Text(login.prefix(1).uppercased()).font(.custom("Figtree-Bold", fixedSize: size * 0.42)).foregroundStyle(Color.onPerson(color)) }
            }
            .clipShape(.circle).frame(width: size, height: size)
            .task(id: picture) {
                guard let picture, let api = session.api else { image = nil; return }
                image = await Pictures.shared.load(picture, pixels: Photo.small, from: api)
            }
            .accessibilityHidden(true)
    }
}
extension Avatar {
    init(me: Me, size: CGFloat = 36) {
        self.init(login: me.login, color: me.avatar.color, picture: me.avatar.pictureId.map { "/api/v1/me/avatar/picture?v=" + $0 }, size: size)
    }
    init(member: Member, household: String, size: CGFloat = 36) {
        self.init(login: member.login, color: member.avatar.color, picture: member.avatar.pictureId.map { "/api/v1/households/\(household)/members/\(member.membershipId)/picture?v=\($0)" }, size: size)
    }
}
