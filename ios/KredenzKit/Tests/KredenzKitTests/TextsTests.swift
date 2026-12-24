import Foundation
import Testing
@testable import KredenzKit

@Suite struct TextsTests {
    @Test func ownTextsExistInBothLanguagesWithTheSamePlaceholders() {
        let german = Texts.read("ios.de"), english = Texts.read("ios.en")
        #expect(!english.isEmpty && Set(german.keys) == Set(english.keys))
        func names(_ text: String) -> [String] { text.matches(of: /\{\{(.*?)\}\}/).map { String($0.1) }.sorted() }
        for (key, text) in english { #expect(names(text) == names(german[key]!), "\(key)") }
        let shared = Texts.read("en")
        #expect(shared.count > 500)
        #expect(english.keys.allSatisfy { shared[$0] == nil })
    }
    /// Every key named in the app's code exists. Keys built from a server value are checked by their prefix.
    @Test func everyUsedKeyExists() throws {
        let known = Set(Texts.catalogs[.en]!.keys)
        let folders = ["ios/Kredenz", "ios/KredenzKit/Sources"].map { Fixtures.repository.appending(path: $0) }
        for folder in folders {
            guard let files = FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil) else { continue }
            for case let file as URL in files where file.pathExtension == "swift" {
                for match in try String(contentsOf: file, encoding: .utf8).matches(of: /\b(?:text|t|key:|T)\(?\s?"([a-z][A-Za-z]*\.[A-Za-z0-9_.]+)"( \+)?/) {
                    let key = String(match.1), prefix = match.2 != nil
                    #expect(prefix ? known.contains { $0.hasPrefix(key) } : known.contains(key) || known.contains(key + "_one"), "\(key) in \(file.lastPathComponent)")
                }
            }
        }
    }
    @Test func pluralsAndNumbersFollowTheLanguage() {
        #expect(Texts.text("servings", ["count": 1], .en) != Texts.text("servings", ["count": 2], .en))
        #expect(Texts.text("servings", ["count": 1.5.value], .de).contains("1,5"))
        #expect(Texts.text("no.such.key", [:], .de) == Texts.text("errors.unknown", [:], .de))
        #expect(Texts.error(APIError(409, "REVISION_CONFLICT"), .de) == Texts.text("errors.REVISION_CONFLICT", [:], .de))
        #expect(Texts.error(APIError(500, "NEVER_HEARD"), .en) == Texts.text("errors.unknown", [:], .en))
    }
    @Test func numbers() {
        #expect(Format.number(1234.5, .de) == "1.234,5")
        #expect(Format.number(0.125, .en) == "0.13")
        #expect(Format.exact("1.50", .de) == "1,50")
        #expect(Format.amount("133.3333", unit: "g", .de) == "133")
        #expect(Format.amount("1.3333", unit: "count", .de) == "1,33")
        #expect(Format.parse("1,50", .de) == "1.5")
        #expect(Format.parse("0,0", .de) == "0")
        #expect(Format.parse("1.000", .de) == nil)
        #expect(Format.parse("-1", .en) == nil)
        #expect(Format.validQuantity("0.12345") == false)
        #expect(Format.validQuantity("0", positive: true) == false)
    }
    @Test func days() {
        #expect(Format.adding(1, to: "2026-12-31") == "2027-01-01")
        #expect(Format.week("2027-01-04").last == "2027-01-10")
        #expect(Format.weekRange("2027-01-04", .en) == "4–10 Jan")
        #expect(Format.weekRange("2027-01-04", .de).hasPrefix("4.–10."))
        #expect(Format.weekRange("2026-12-28", .en) == "28 Dec – 3 Jan")
        // Sunday evening in UTC is Monday in Berlin.
        let night = Format.instant("2027-01-03T23:30:00Z")!
        #expect(Format.monday(night, zone: "Europe/Berlin") == "2027-01-04")
        #expect(Format.monday(night, zone: "UTC") == "2026-12-28")
        #expect(Format.weekdayName("2027-01-04", .de) == "Mo")
        #expect(Format.timestamp("2027-01-04T17:05:00Z", zone: "Europe/Berlin", .de) == "4. Jan. 2027, 18:05")
    }
}
private extension Double { var value: TextValue { .number(self) } }
