/// Namespace the generated types extend.
public enum Components {}

public typealias Schemas = Components.Schemas
public typealias RecipeCard = Schemas.RecipeCard
public typealias RecipeDetail = Schemas.RecipeDetail
public typealias Nutrition = Schemas.NutritionView
public typealias Plan = Schemas.PlanView
public typealias Meal = Schemas.MealView
public typealias MealBody = Schemas.MealInput
public typealias Member = Schemas.MemberResult
public typealias Batch = Schemas.ProductionSummary
public typealias Food = Schemas.FinishedView
public typealias Outcome = Schemas.OutcomeView
public typealias Lot = Schemas.LotView
public typealias Round = Schemas.RoundView
public typealias Shopping = Schemas.ShoppingView
public typealias ShoppingItem = Schemas.ShoppingItemView
public typealias Me = Schemas.MeResult

/// What a list row and a recipe page show alike.
public protocol RecipeFacts {
    var id: String { get }
    var title: String { get }
    var servings: String? { get }
    var totalMin: Int? { get }
    var activeMin: Int? { get }
    var thumbnailUrl: String? { get }
    var tags: [String] { get }
    var manualTags: [String]? { get }
    var emojis: [String]? { get }
    var dishTypes: [String] { get }
    var cuisine: String? { get }
    var nutrition: Nutrition { get }
}
extension RecipeCard: RecipeFacts, Identifiable {}
extension RecipeDetail: RecipeFacts, Identifiable {}
extension Meal: Identifiable {}
extension ShoppingItem: Identifiable {}
extension Batch: Identifiable {}
extension Food: Identifiable {}
extension Lot: Identifiable {}
extension Schemas.PlanSummary: Identifiable {}
extension Schemas.StoreView: Identifiable {}
extension Member: Identifiable { public var id: String { membershipId } }

public enum Choices {
    public static let dishTypes = ["main", "breakfast", "snack", "dessert", "side", "sauce", "drink"]
    /// The dishes a week has a place for.
    public static let plannable = ["main", "side", "breakfast", "snack", "dessert"]
    public static let cuisines = ["asian", "indian", "middle_eastern", "mediterranean", "italian", "european", "mexican", "american"]
    public static let sections = ["produce", "bakery", "dry_goods", "canned_goods", "refrigerated", "meat_fish", "miscellaneous", "frozen"]
    public static let states = ["unknown", "raw", "cooked", "dry", "drained", "as_sold", "frozen"]
    public static let units = ["g", "kg", "ml", "l", "count"]
    public static let slots = ["breakfast", "lunch", "dinner", "snack"]
    public static let avatarColors = ["orange", "green", "teal", "blue", "purple", "pink", "red", "gray"]
    public static let minutes = [20, 30, 45, 60]
}
public extension RecipeFacts {
    var plannable: Bool { dishTypes.contains(where: Choices.plannable.contains) }
}
