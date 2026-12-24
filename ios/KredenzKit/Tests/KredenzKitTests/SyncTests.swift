import Foundation
import Testing
@testable import KredenzKit

@MainActor @Suite struct SyncTests {
    @Test func aTickArrivesOnceEvenIfTheAnswerIsLost() async throws {
        let phone = try Phone()
        await phone.exchange()
        #expect(phone.home.status == .online)
        await phone.check(true)
        #expect(phone.home.isChecked(phone.item) && phone.home.waits(phone.item))
        await phone.server.set(loseAnswers: 1)
        await phone.exchange()
        #expect(phone.home.ticks.count == 1 && phone.home.status == .offline)
        await phone.exchange()
        #expect(phone.home.ticks.isEmpty && phone.home.isChecked(phone.item))
        #expect(await phone.server.effects == ["tick true"])
    }
    @Test func quickTapsKeepTheirOrder() async throws {
        let phone = try Phone()
        await phone.exchange()
        for value in [true, false, true] { phone.home.check(phone.item, value) }
        #expect(phone.home.isChecked(phone.item))
        await phone.home.writing["a"]?.value
        #expect(phone.home.ticks.map(\.checked) == [true, false, true])
        await phone.exchange()
        #expect(await phone.server.effects == ["tick true", "tick false", "tick true"])
        #expect(phone.home.ticks.isEmpty)
    }
    @Test func ticksSurviveARestartWithoutTheServer() async throws {
        let store = try Store.open(inMemory: true), server = FakeServer()
        let before = try Phone(server, store: store)
        await before.exchange()
        await server.set(away: true)
        await before.check(true)
        let after = try Phone(server, store: store)
        await after.home.loadLocal()
        await after.exchange()
        #expect(after.home.status == .offline)
        #expect(after.home.isChecked(after.item))
        await server.set(away: false)
        await after.exchange()
        #expect(await server.effects == ["tick true"])
        #expect(await server.checked)
    }
    @Test func aMovedRevisionSettlesItselfButAChangedAmountAsks() async throws {
        let phone = try Phone()
        await phone.exchange()
        await phone.check(true)
        await phone.server.change([:])
        await phone.exchange(2)
        #expect(await phone.server.effects == ["tick true"])
        #expect(phone.home.questions.isEmpty)

        await phone.check(false)
        await phone.server.change(["purchase_qty": "5"])
        await phone.exchange(2)
        #expect(phone.home.questions == ["a"])
        #expect(await phone.server.effects == ["tick true"])
        await phone.home.resolve("a", keepMine: true)
        await phone.exchange()
        #expect(await phone.server.effects == ["tick true", "tick false"])
        #expect(phone.home.questions.isEmpty)
    }
    @Test func takingTheSharedStateDropsTheOwnChoice() async throws {
        let phone = try Phone()
        await phone.exchange()
        await phone.check(true)
        await phone.server.change(["purchase_qty": "5"])
        await phone.exchange()
        await phone.home.resolve("a", keepMine: false)
        #expect(phone.home.ticks.isEmpty && !phone.home.isChecked(phone.item))
    }

    @Test func aTickedNewItemBecomesATick() async throws {
        let phone = try Phone()
        await phone.exchange()
        await phone.server.set(away: true)
        let entry = Entry(scope: "u:h", label: "Milk", content: .manualItem(.init(label: "Milk", quantity: "1", unit: "l"), checked: false))
        try await phone.home.record(entry)
        #expect(phone.home.entries.count == 1)
        try await phone.home.tickWaiting(phone.home.entries[0], checked: true)
        await phone.server.set(away: false)
        await phone.exchange()
        #expect(await phone.server.effects == ["add Milk", "tick true"])
        #expect(phone.home.entries.isEmpty && phone.home.ticks.isEmpty)
    }
    static func cooked() -> Entry {
        let at = "2027-01-04T17:00:00Z"
        return Entry(scope: "u:h", label: "A", touches: ["production:A"], content: .cooked(plan: "p", .init(clientOperationId: "", productionId: "A", expectedRevision: 1, preparedAt: at, completedAt: at, actualQuantity: "4",
            unit: "count", inputs: [], inputsUnrecorded: true, output: .init(availableAt: at, preparedAt: at))))
    }
    @Test func eatenFoodFollowsItsCookedEntry() async throws {
        let phone = try Phone()
        await phone.exchange()
        await phone.server.set(away: true)
        let cooked = Self.cooked()
        try await phone.home.record(cooked)
        let local = Entry.localFood(cooked.ref)
        let foods = Projection.foods([], phone.home.entries(since: 0))
        #expect(foods.map(\.id) == [local] && foods[0].quantity == "4")
        let body = Schemas.ConsumptionBody(clientOperationId: "", foodId: local, expectedRevision: 1, expectedOutcomeRevision: 1, quantity: "2", at: "2027-01-04T18:00:00Z")
        try await phone.home.record(Entry(scope: "u:h", label: "A", touches: ["event:e", "food:" + local], content: .eaten(plan: "p", event: "e", body)))
        await phone.server.set(away: false, loseAnswers: 1)
        await phone.exchange(3)
        #expect(await phone.server.effects == ["cook", "eat food-1"])
        #expect(phone.home.entries.isEmpty)
        // What was read before the entries were sent still shows them.
        #expect(Projection.foods([], phone.home.entries(since: 0)).first?.quantity == "2")
        #expect(phone.home.entries(since: phone.home.stamp).isEmpty)
    }
    @Test func aVoteNeverOverwritesANewerOneFromElsewhere() async throws {
        let phone = try Phone()
        await phone.exchange()
        await phone.server.set(away: true)
        try await phone.home.record(Entry(scope: "u:h", label: "A", touches: ["vote:r:x"], content: .vote(round: "r", recipe: "x", choice: "yes", known: [""])))
        await phone.server.set(away: false)
        await phone.server.vote("no", for: "x")
        await phone.exchange()
        #expect(phone.home.conflicts.map(\.error) == ["VOTE_CHANGED"])
        try await phone.home.keepMine(phone.home.conflicts[0])
        await phone.exchange()
        #expect(await phone.server.effects == ["vote yes"])
        #expect(phone.home.entries.isEmpty)
    }
    @Test func discardingACookedEntryTakesItsMealsAlong() async throws {
        let phone = try Phone()
        await phone.server.set(away: true)
        let cooked = Self.cooked()
        try await phone.home.save(cooked)
        let body = Schemas.ConsumptionBody(clientOperationId: "", foodId: Entry.localFood(cooked.ref), expectedRevision: 1, expectedOutcomeRevision: 1, quantity: "2", at: "2027-01-04T18:00:00Z")
        try await phone.home.save(Entry(scope: "u:h", label: "A", touches: ["food:" + Entry.localFood(cooked.ref)], content: .eaten(plan: "p", event: "e", body)))
        try await phone.home.discard(phone.home.entries[0])
        #expect(phone.home.entries.isEmpty)
    }
}

@MainActor @Suite struct ConnectionTests {
    @Test func savedCopiesAnswerOnlyWithoutTheServer() async throws {
        let phone = try Phone()
        let plans = Reader<[Schemas.PlanSummary]>()
        await plans.load("/plans", from: phone.home)
        #expect(plans.value?.count == 1 && phone.api.connection.copies.isEmpty)
        await phone.server.set(away: true)
        await plans.load("/plans", from: phone.home)
        #expect(plans.value?.count == 1 && plans.error == nil && phone.api.connection.offline)
        #expect(phone.api.connection.oldestCopy(["/plans"]) != nil)
        let members = Reader<[Member]>()
        await members.load("/members", from: phone.home)
        #expect((members.error as? APIError)?.code == "OFFLINE_NOT_SAVED")
        await phone.server.set(away: false)
        await phone.exchange()
        #expect(phone.api.connection.epoch == 1)
    }
    @Test func aProxyWithoutKredenzIsNoConnection() async throws {
        let phone = try Phone()
        await phone.server.set(proxyError: true)
        await #expect(throws: APIError.network) { let _: Me = try await phone.api.get("/me") }
        #expect(phone.api.connection.offline)
    }
    @Test func serverAddresses() {
        #expect(Server("nas.local:8080")?.origin == "http://nas.local:8080")
        #expect(Server(" HTTP://NAS.local:80/?user=alex ")?.origin == "http://nas.local")
        #expect(Server("https://kredenz.example:443/week")?.origin == "https://kredenz.example")
        #expect(Server("http://192.168.1.5:8080")?.origin == "http://192.168.1.5:8080")
        #expect(Server("ftp://nas") == nil && Server("") == nil)
        #expect(Server.user(in: "http://nas.local:8080/?user=alex") == "alex")
    }
    @Test func aSessionOpensFromThisPhoneAndSignsInAgain() async throws {
        let defaults = UserDefaults(suiteName: newID())!, store = try Store.open(inMemory: true), server = FakeServer()
        let first = Session(store: store, defaults: defaults, transport: server)
        await first.open()
        #expect(first.phase == .server)
        try await first.connect("nas.local:8080/?user=alex")
        #expect(first.phase == .ready && first.household?.id == "h" && first.language == .de)

        await server.set(away: true)
        let offline = Session(store: store, defaults: defaults, transport: server)
        await offline.open()
        #expect(offline.phase == .ready && offline.me?.login == "alex")

        await server.set(away: false, unknownUser: true)
        let again = Session(store: store, defaults: defaults, transport: server)
        await again.open()
        #expect(again.phase == .ready)
        try await again.leaveUser()
        #expect(again.phase == .users && again.household == nil)
    }
}
