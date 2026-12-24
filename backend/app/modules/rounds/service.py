from dataclasses import dataclass, field
from decimal import Decimal
from sqlalchemy import select
from app.core.errors import fail
from app.modules.accounts.models import Membership
from app.modules.plans import needs as week_needs, service as plans
from app.modules.plans.models import Plan
from app.modules.recipes import facts
from app.modules.recipes.models import Recipe, RecipeVersion
from app.modules.recipes.service import cards
from app.modules.demo import partner
from app.modules.rounds import dealing, deck
from app.modules.rounds.matching import evaluate
from app.modules.rounds.models import Round, RoundMember, RoundRecipe, Vote
from app.modules.rounds.schemas import (DealtCard, OwnChoice, Progress, RecipeResult, RoundGroup, RoundResults, RoundView, SwipeRange, VoteView, VotingWeek,
                                        WeekGoal, WeekPlan)

AHEAD = 3


def get_round(db, household_id, round_id):
    record = db.scalar(select(Round).where(Round.household_id==household_id, Round.id==round_id))
    if record is None:
        fail(404,'NOT_FOUND','The round was not found.')
    return record


def editable(record, expected_revision=None):
    if record.state!='open':
        fail(409,'ROUND_CLOSED','This round cannot be changed.')
    if expected_revision is not None and record.revision!=expected_revision:
        fail(409,'STALE_REVISION','Reload the round before applying changes.',params={'current_revision':record.revision})


def validate_members(db, household_id, membership_ids):
    actual=set(db.scalars(select(Membership.id).where(Membership.household_id==household_id, Membership.id.in_(membership_ids), Membership.left_at.is_(None))))
    if actual!=set(membership_ids):
        fail(404,'NOT_FOUND','A selected household member was not found.')


def voters(db, record):
    query=select(RoundMember.membership_id).join(Membership, (Membership.household_id==RoundMember.household_id)&(Membership.id==RoundMember.membership_id)).where(RoundMember.household_id==record.household_id,RoundMember.round_id==record.id,RoundMember.active.is_(True))
    # Closed rounds preserve the participation snapshot, including later departures.
    if record.state!='closed':
        query=query.where(Membership.left_at.is_(None))
    return set(db.scalars(query))


@dataclass(frozen=True)
class Table:
    """One round as the dealing rules see it."""
    voters: frozenset
    groups: dict  # dish type -> recipe IDs in dealing order
    needed: dict
    votes: dict  # recipe ID -> {membership ID: choice}
    wished: frozenset = field(default_factory=frozenset)

    def due(self, voter):
        return [(kind,card) for kind,cards in self.groups.items() for card in dealing.due(cards,self.votes,self.voters,voter,self.needed.get(kind,0),self.wished)]

    def remaining(self, voter):
        parts=[dealing.remaining(cards,self.votes,self.voters,voter,self.needed.get(kind,0),self.wished) for kind,cards in self.groups.items()]
        return SwipeRange(least=sum(part.least for part in parts),most=sum(part.most for part in parts))

    def found(self, kind):
        return dealing.found(self.groups.get(kind,()),self.votes,self.voters)

    def places(self, kind, amount):
        """Dishes the week takes: the normal amount, or more when more wishes than that were agreed."""
        return max(amount,min(7,len(self.wished.intersection(self.found(kind)))))

    def missing(self):
        return {kind:needed-len(self.found(kind)) for kind,needed in self.needed.items() if needed>len(self.found(kind))}

    def progress(self):
        waiting=sorted(voter for voter in self.voters if self.due(voter))
        return Progress(complete=not waiting,waiting_for=waiting)


def table(db,record):
    eligible=voters(db,record)
    needed=week_needs.read(db,record.household_id).by_type()
    groups,wished={kind:[] for kind in needed},set()
    for recipe_id,kind,wish in db.execute(select(RoundRecipe.recipe_id,RoundRecipe.dish_type,RoundRecipe.wished).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id).order_by(RoundRecipe.position,RoundRecipe.recipe_id)):
        groups.setdefault(kind,[]).append(recipe_id)
        if wish:
            wished.add(recipe_id)
    votes={}
    for vote in db.scalars(select(Vote).where(Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.membership_id.in_(eligible))):
        votes.setdefault(vote.recipe_id,{})[vote.membership_id]=vote.choice
    # A closed round is history: later changes of the weekly amounts never ask for more votes.
    return Table(frozenset(eligible),groups,{} if record.state=='closed' else needed,votes,frozenset(wished))


def results(db,record):
    current=table(db,record)
    progress=current.progress()
    items=[]
    for recipe_id in sorted((card for cards in current.groups.values() for card in cards),key=str):
        choices=current.votes.get(recipe_id,{})
        evaluation=evaluate(current.voters,choices)
        # A match is known to everyone at once. A veto shows only after everyone judged the dish; otherwise it would name who said no.
        visible=evaluation.status=='matched' or progress.complete and (evaluation.status!='rejected' or len(choices)==len(current.voters))
        items.append(RecipeResult(recipe_id=recipe_id,status=evaluation.status if visible else None,
                                  score=format(evaluation.score,'f') if visible and evaluation.score is not None else None))
    items.sort(key=lambda item:(item.status!='matched',-Decimal(item.score or '0'),str(item.recipe_id)))
    return RoundResults(progress=progress,items=items)


def view(db,record,actor_id):
    current=table(db,record)
    progress,due=current.progress(),current.due(actor_id)
    missing=current.missing()
    own=db.execute(select(Vote,RoundRecipe.dish_type).join(RoundRecipe,(RoundRecipe.household_id==Vote.household_id)&(RoundRecipe.round_id==Vote.round_id)&(RoundRecipe.recipe_id==Vote.recipe_id)).where(
        Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.membership_id==actor_id).order_by(Vote.updated_at.desc(),Vote.recipe_id)).all()
    needed=week_needs.read(db,record.household_id).by_type()
    found={kind:current.found(kind) for kind in needed}
    # Only the next cards travel: the app shows one, keeps one behind it and stays small in a large vote.
    wanted={card for _,card in due[:AHEAD]}|{vote.recipe_id for vote,_ in own}|{card for cards in found.values() for card in cards}
    rows=db.execute(select(Recipe,RecipeVersion).join(RoundRecipe,(RoundRecipe.household_id==Recipe.household_id)&(RoundRecipe.recipe_id==Recipe.id)).join(RecipeVersion,(RecipeVersion.household_id==RoundRecipe.household_id)&(RecipeVersion.id==RoundRecipe.version_id)).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id,Recipe.id.in_(wanted))).all()
    by_id={item.id:item for item in cards(db,record.household_id,[(recipe,version) for recipe,version in rows])}
    status='vote' if due else 'waiting' if not progress.complete else 'short' if missing else 'ready'
    return RoundView(id=record.id,revision=record.revision,week_start=record.week_start,state=record.state,
        membership_ids=sorted(current.voters),eligible=actor_id in current.voters,status=status,remaining=current.remaining(actor_id),
        queue=[DealtCard(dish_type=kind,recipe=by_id[card]) for kind,card in due[:AHEAD]],
        groups=[RoundGroup(dish_type=kind,needed=current.places(kind,amount),found=[by_id[card] for card in found[kind]]) for kind,amount in needed.items() if amount or found[kind]],
        own_choices=[OwnChoice(dish_type=kind,recipe=by_id[vote.recipe_id],choice=vote.choice) for vote,kind in own],
        progress=progress,more_available=status=='short' and record.state=='open' and bool(extra(db,record,current)))


def extra(db,record,current):
    """New recipes for the dish types that are still missing."""
    used={card for cards in current.groups.values() for card in cards}
    sizes={kind:dealing.deal_size(amount,len(current.voters)) for kind,amount in current.missing().items()}
    return deck.Library(db,record.household_id).deal(db,record.week_start,sizes,used)


def place(db,record,dealt,now,start=0):
    for position,(recipe,kind) in enumerate(dealt,start):
        db.add(RoundRecipe(household_id=record.household_id,round_id=record.id,recipe_id=recipe.id,version_id=recipe.current_version_id,dish_type=kind,position=position,updated_at=now))
    db.flush()


def more(db,context,record,now):
    editable(record)
    current=table(db,record)
    if current.progress().complete and current.missing():
        dealt=extra(db,record,current)
        if not dealt:
            fail(409,'NO_MORE_RECIPES','The library has no further recipes for this week.')
        place(db,record,dealt,now,sum(len(cards) for cards in current.groups.values()))
        record.revision+=1;record.updated_at=now;db.flush()
        partner.answer(db,context.household,record,now)
    return view(db,record,context.membership.id)


def week(db,context,week_start):
    """Whether a week still needs votes, and how many."""
    household_id=context.household.id
    needs=week_needs.read(db,household_id)
    library=deck.Library(db,household_id)
    available=library.available(needs.by_type())
    swipes=dealing.estimate(needs.by_type(),len(needs.members),available)
    record=db.scalar(select(Round).where(Round.household_id==household_id,Round.week_start==week_start))
    plans=db.scalars(select(Plan).where(Plan.household_id==household_id,Plan.week_start==week_start,Plan.state!='superseded').order_by(Plan.updated_at.desc(),Plan.id)).all()
    # A draft only settles the week when it was filled from this vote; an empty manual draft does not.
    settled=next((plan for plan in plans if plan.state=='confirmed'),None) or next((plan for plan in plans if record is not None and plan.round_id==record.id),None)
    return VotingWeek(week_start=week_start,goals=[WeekGoal(dish_type=kind,needed=amount,available=available[kind]) for kind,amount in needs.by_type().items() if amount],
        swipes=SwipeRange(least=swipes.least,most=swipes.most),without_servings=library.without_servings,
        plan=WeekPlan(id=settled.id,state=settled.state) if settled else None,round=view(db,record,context.membership.id) if record else None)


def begin(db,household_id,week_start,members,now):
    record=Round(household_id=household_id,week_start=week_start,state='open',updated_at=now)
    db.add(record);db.flush()
    for member_id in members:
        db.add(RoundMember(household_id=household_id,round_id=record.id,membership_id=member_id,active=True,updated_at=now))
    db.flush()
    return record


def wish(db,context,body,now):
    """Put a dish somebody has in mind into the vote of a week, starting the vote if necessary."""
    hh=context.household.id
    pair=db.execute(select(Recipe,RecipeVersion).join(RecipeVersion,(RecipeVersion.household_id==Recipe.household_id)&(RecipeVersion.id==Recipe.current_version_id)).where(
        Recipe.household_id==hh,Recipe.id==body.recipe_id,Recipe.archived_at.is_(None))).first()
    if pair is None:
        fail(404,'NOT_FOUND','The recipe was not found.')
    recipe,version=pair
    if db.scalar(select(Plan.id).where(Plan.household_id==hh,Plan.week_start==body.week_start,Plan.state=='confirmed')):
        fail(409,'WEEK_CONFIRMED','The plan of this week is already confirmed.')
    needs=week_needs.read(db,hh)
    kind=deck.type_for(facts.for_recipes(db,hh,[pair])[recipe.id].dish_types,needs.by_type())
    if kind not in needs.by_type():
        fail(409,'RECIPE_NOT_PLANNABLE','Sauces and drinks have no place in the week.')
    if plans.effective_base(db,version) is None:
        fail(409,'SERVINGS_REQUIRED','Set the serving count of the recipe first.')
    record=db.scalar(select(Round).where(Round.household_id==hh,Round.week_start==body.week_start))
    if record is None:
        record=begin(db,hh,body.week_start,needs.members,now)
        place(db,record,[(recipe,kind)],now)
        sizes={dish_type:dealing.deal_size(amount,len(needs.members)) for dish_type,amount in needs.by_type().items()}
        place(db,record,deck.Library(db,hh).deal(db,body.week_start,sizes,(recipe.id,)),now,1)
    editable(record)
    dealt=select(RoundRecipe).where(RoundRecipe.household_id==hh,RoundRecipe.round_id==record.id)
    card=db.scalar(dealt.where(RoundRecipe.recipe_id==recipe.id))
    if card is None:
        place(db,record,[(recipe,kind)],now,len(db.scalars(dealt).all()))
        card=db.scalar(dealt.where(RoundRecipe.recipe_id==recipe.id))
    if not card.wished:
        card.wished=True;card.revision+=1;card.updated_at=now
        record.revision+=1;record.updated_at=now
    vote(db,context,record,recipe.id,'favorite',now)
    return view(db,record,context.membership.id)


def create(db,context,body,now):
    hh=context.household.id
    if db.scalar(select(Round.id).where(Round.household_id==hh,Round.week_start==body.week_start)):
        fail(409,'ROUND_EXISTS','A round already exists for this week.')
    needs=week_needs.read(db,hh)
    members=list(needs.members) if body.membership_ids is None else body.membership_ids
    validate_members(db,hh,members)
    if body.recipe_ids is None:
        sizes={kind:dealing.deal_size(amount,len(members)) for kind,amount in needs.by_type().items()}
        dealt=deck.Library(db,hh).deal(db,body.week_start,sizes)
        if not dealt:
            fail(409,'NO_MORE_RECIPES','The library has no recipes for this week.')
    else:
        pairs=[(recipe,version) for recipe,version in db.execute(select(Recipe,RecipeVersion).join(RecipeVersion,(RecipeVersion.household_id==Recipe.household_id)&(RecipeVersion.id==Recipe.current_version_id)).where(
            Recipe.household_id==hh,Recipe.id.in_(body.recipe_ids),Recipe.archived_at.is_(None)))]
        if len(pairs)!=len(body.recipe_ids):
            fail(404,'NOT_FOUND','A selected recipe was not found.')
        known=facts.for_recipes(db,hh,pairs)
        order={recipe_id:position for position,recipe_id in enumerate(body.recipe_ids)}
        dealt=[(recipe,deck.type_for(known[recipe.id].dish_types,needs.by_type())) for recipe,_ in sorted(pairs,key=lambda pair:order[pair[0].id])]
    record=begin(db,hh,body.week_start,members,now)
    place(db,record,dealt,now)
    partner.answer(db,context.household,record,now)
    return view(db,record,context.membership.id)


def patch(db,context,record,body,now):
    editable(record,body.expected_revision)
    validate_members(db,record.household_id,body.membership_ids)
    requested=set(body.membership_ids)
    members=db.scalars(select(RoundMember).where(RoundMember.household_id==record.household_id,RoundMember.round_id==record.id)).all()
    existing={member.membership_id for member in members}
    for member in members:
        active=member.membership_id in requested
        if member.active!=active:
            member.active=active;member.revision+=1;member.updated_at=now
    for member_id in requested-existing:
        db.add(RoundMember(household_id=record.household_id,round_id=record.id,membership_id=member_id,active=True,updated_at=now))
    record.revision+=1;record.updated_at=now;db.flush()
    partner.answer(db,context.household,record,now)
    return view(db,record,context.membership.id)


def vote(db,context,record,recipe_id,choice,now):
    editable(record)
    if context.membership.id not in voters(db,record):
        fail(403,'VOTER_REQUIRED','You are not participating in this round.')
    card=db.scalar(select(RoundRecipe).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id,RoundRecipe.recipe_id==recipe_id))
    if card is None:
        fail(404,'NOT_FOUND','The round recipe was not found.')
    existing=db.scalar(select(Vote).where(Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.recipe_id==recipe_id,Vote.membership_id==context.membership.id))
    if choice is None:
        if existing:
            db.delete(existing);record.revision+=1;record.updated_at=now
            db.flush()
            # Once nobody has an opinion on it any more, a wish is an ordinary card again.
            if card.wished and not db.scalar(select(Vote.id).where(Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.recipe_id==recipe_id).limit(1)):
                card.wished=False;card.revision+=1;card.updated_at=now
        db.flush();return None
    if existing is None:
        existing=Vote(household_id=record.household_id,round_id=record.id,membership_id=context.membership.id,recipe_id=recipe_id,choice=choice,updated_at=now)
        db.add(existing);record.revision+=1;record.updated_at=now
    elif existing.choice!=choice:
        existing.choice=choice;existing.revision+=1;existing.updated_at=now;record.revision+=1;record.updated_at=now
    db.flush()
    partner.answer(db,context.household,record,now)
    return VoteView(recipe_id=recipe_id,choice=existing.choice,revision=existing.revision)


def close(db,context,record,body,now):
    editable(record,body.expected_revision)
    current=table(db,record)
    if not current.progress().complete:
        fail(409,'ROUND_INCOMPLETE','Wait for the remaining votes before closing the round.')
    # Freeze departures in the active set before transitioning to immutable history.
    for member in db.scalars(select(RoundMember).where(RoundMember.household_id==record.household_id,RoundMember.round_id==record.id)):
        if member.active and member.membership_id not in current.voters:
            member.active=False;member.revision+=1;member.updated_at=now
    record.state='closed';record.revision+=1;record.updated_at=now;db.flush()
    return view(db,record,context.membership.id)
