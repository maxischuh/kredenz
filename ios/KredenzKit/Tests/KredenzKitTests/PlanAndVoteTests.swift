import Foundation
import Testing
@testable import KredenzKit

@MainActor @Suite struct PlanAndVoteTests {
    private static let soup = Fixtures.meal("dinner", 0, "soup"), curry = Fixtures.meal("dinner", 3, "curry")
    private func editing() async throws -> (Phone, PlanEditor) {
        let phone = try Phone(), editor = PlanEditor()
        await phone.server.set(draft: Fixtures.plan([Self.soup, Self.curry]))
        await editor.load("plan", from: phone.home)
        return (phone, editor)
    }
    private func day(_ meal: Meal, in plan: Plan?) -> String? { plan?.meals.first { $0.id == meal.id }?.localDate }

    @Test func aMoveShowsAtOnceTradesPlacesAndCanBeTakenBack() async throws {
        let (phone, editor) = try await editing()
        editor.move(Self.curry, to: Self.soup.localDate, in: phone.home)
        #expect(day(Self.curry, in: editor.plan) == Self.soup.localDate && day(Self.soup, in: editor.plan) == Self.curry.localDate)
        #expect(await phone.server.draft.revision == 1)
        await editor.saving?.value
        #expect(day(Self.curry, in: await phone.server.draft) == Self.soup.localDate)
        editor.undoMove(in: phone.home)
        await editor.saving?.value
        #expect(editor.error == nil && editor.lastMove == nil)
        #expect(await phone.server.draft.meals == [Self.soup, Self.curry])
    }
    @Test func quickMovesAreSavedInOrder() async throws {
        let (phone, editor) = try await editing()
        for offset in [4, 5, 6] { editor.move(editor.plan!.meals[1], to: Format.adding(offset, to: "2027-01-04"), in: phone.home) }
        await editor.saving?.value
        #expect(await phone.server.effects == ["plan 2", "plan 3", "plan 4"])
        #expect(day(Self.curry, in: editor.stored) == "2027-01-10")
    }
    @Test func aMoveStillFitsWhenSomebodyElseMovedAnotherMeal() async throws {
        let (phone, editor) = try await editing()
        var other = await phone.server.draft
        other.revision = 7
        await phone.server.set(draft: other)
        editor.move(Self.curry, to: "2027-01-09", in: phone.home)
        await editor.saving?.value
        #expect(editor.error == nil && editor.stored?.revision == 8)

        // The same meal went elsewhere: nobody's change is overwritten.
        other = await phone.server.draft
        other.revision = 9
        other.meals[1].localDate = "2027-01-05"
        await phone.server.set(draft: other)
        editor.move(editor.plan!.meals[1], to: "2027-01-10", in: phone.home)
        await editor.saving?.value
        #expect((editor.error as? APIError)?.code == "PLAN_CHANGED")
        #expect(day(Self.curry, in: editor.plan) == "2027-01-05" && editor.lastMove == nil)
    }
    @Test func aChoiceCountsAtOnceAndArrivesOnce() async throws {
        let phone = try Phone(), ballot = Ballot()
        await phone.exchange()
        await ballot.load("2027-01-04", from: phone.home)
        await phone.server.vote("no", for: "soup")
        await ballot.load("2027-01-04", from: phone.home)
        ballot.vote("soup", "yes", in: phone.home)
        #expect(ballot.round(phone.home)?.ownChoices.map(\.choice) == ["yes"])
        await ballot.saving?.value
        #expect(!ballot.isSaving && ballot.error == nil)
        #expect(await phone.server.effects == ["vote yes"])
        #expect(ballot.round(phone.home)?.ownChoices.map(\.choice) == ["yes"])
    }
    @Test func aChoiceWithoutTheServerWaits() async throws {
        let phone = try Phone(), ballot = Ballot()
        await phone.exchange()
        await phone.server.vote("no", for: "soup")
        await ballot.load("2027-01-04", from: phone.home)
        await phone.server.set(away: true)
        ballot.vote("soup", "favorite", in: phone.home)
        await ballot.saving?.value
        #expect(ballot.error == nil && phone.home.entries.count == 1)
        #expect(ballot.round(phone.home)?.ownChoices.map(\.choice) == ["favorite"])
        await phone.server.set(away: false)
        await phone.exchange(2)
        #expect(await phone.server.effects == ["vote favorite"])
        #expect(phone.home.entries.isEmpty)
    }
}
