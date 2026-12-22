from decimal import Decimal
from sqlalchemy import select
from app.core.errors import fail
from app.modules.accounts.models import Membership
from app.modules.recipes.models import Recipe, RecipeVersion
from app.modules.recipes.service import cards
from app.modules.rounds.matching import evaluate, order_recipe_ids
from app.modules.rounds.models import Round, RoundMember, RoundRecipe, Vote
from app.modules.rounds.schemas import Progress, RecipeResult, RoundResults, RoundSummary, RoundView, VoteView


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


def round_data(db,record):
    eligible=voters(db,record)
    recipe_ids=list(db.scalars(select(RoundRecipe.recipe_id).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id).order_by(RoundRecipe.recipe_id)))
    votes=db.scalars(select(Vote).where(Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.membership_id.in_(eligible))).all()
    total=len(eligible)*len(recipe_ids)
    return eligible,recipe_ids,votes,Progress(cast=len(votes),total=total,complete=len(votes)==total)


def results(db,record):
    eligible,recipe_ids,votes,progress=round_data(db,record)
    items=[]
    for recipe_id in recipe_ids:
        evaluation=evaluate(eligible,{vote.membership_id:vote.choice for vote in votes if vote.recipe_id==recipe_id})
        # Do not leak a veto, maybe or ranking through an incomplete result.
        items.append(RecipeResult(recipe_id=recipe_id,status=evaluation.status if progress.complete else None,
                                  score=format(evaluation.score,'f') if progress.complete and evaluation.score is not None else None))
    if progress.complete:
        items.sort(key=lambda item:(item.status!='matched',-Decimal(item.score or '0'),str(item.recipe_id)))
    return RoundResults(progress=progress,items=items)


def view(db,record,actor_id):
    eligible,_,votes,progress=round_data(db,record)
    rows=db.execute(select(Recipe,RecipeVersion).join(RoundRecipe,(RoundRecipe.household_id==Recipe.household_id)&(RoundRecipe.recipe_id==Recipe.id)).join(RecipeVersion,(RecipeVersion.household_id==RoundRecipe.household_id)&(RecipeVersion.id==RoundRecipe.version_id)).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id).order_by(RecipeVersion.title,Recipe.id)).all()
    by_id={item.id:item for item in cards(db,record.household_id,[(recipe,version) for recipe,version in rows])}
    ordered=order_recipe_ids(record.id,actor_id,by_id)
    return RoundView(id=record.id,revision=record.revision,week_start=record.week_start,state=record.state,
        membership_ids=sorted(eligible),recipes=[by_id[recipe_id] for recipe_id in ordered],
        own_votes={str(vote.recipe_id):vote.choice for vote in votes if vote.membership_id==actor_id},
        eligible=actor_id in eligible,progress=progress)


def create(db,context,body,now):
    hh=context.household.id
    validate_members(db,hh,body.membership_ids)
    if db.scalar(select(Round.id).where(Round.household_id==hh,Round.week_start==body.week_start)):
        fail(409,'ROUND_EXISTS','A round already exists for this week.')
    recipes=db.scalars(select(Recipe).where(Recipe.household_id==hh,Recipe.id.in_(body.recipe_ids),Recipe.archived_at.is_(None))).all()
    if len(recipes)!=len(body.recipe_ids):
        fail(404,'NOT_FOUND','A selected recipe was not found.')
    record=Round(household_id=hh,week_start=body.week_start,state='open',updated_at=now)
    db.add(record);db.flush()
    for member_id in body.membership_ids:
        db.add(RoundMember(household_id=hh,round_id=record.id,membership_id=member_id,active=True,updated_at=now))
    for recipe in recipes:
        db.add(RoundRecipe(household_id=hh,round_id=record.id,recipe_id=recipe.id,version_id=recipe.current_version_id,updated_at=now))
    db.flush()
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
    return view(db,record,context.membership.id)


def vote(db,context,record,recipe_id,choice,now):
    editable(record)
    if context.membership.id not in voters(db,record):
        fail(403,'VOTER_REQUIRED','You are not participating in this round.')
    if not db.scalar(select(RoundRecipe.id).where(RoundRecipe.household_id==record.household_id,RoundRecipe.round_id==record.id,RoundRecipe.recipe_id==recipe_id)):
        fail(404,'NOT_FOUND','The round recipe was not found.')
    existing=db.scalar(select(Vote).where(Vote.household_id==record.household_id,Vote.round_id==record.id,Vote.recipe_id==recipe_id,Vote.membership_id==context.membership.id))
    if choice is None:
        if existing:
            db.delete(existing);record.revision+=1;record.updated_at=now
        db.flush();return None
    if existing is None:
        existing=Vote(household_id=record.household_id,round_id=record.id,membership_id=context.membership.id,recipe_id=recipe_id,choice=choice,updated_at=now)
        db.add(existing);record.revision+=1;record.updated_at=now
    elif existing.choice!=choice:
        existing.choice=choice;existing.revision+=1;existing.updated_at=now;record.revision+=1;record.updated_at=now
    db.flush()
    return VoteView(recipe_id=recipe_id,choice=existing.choice,revision=existing.revision)


def close(db,context,record,body,now):
    editable(record,body.expected_revision)
    eligible,_,_,progress=round_data(db,record)
    if not progress.complete:
        fail(409,'ROUND_INCOMPLETE','Wait for the remaining votes before closing the round.')
    # Freeze departures in the active set before transitioning to immutable history.
    for member in db.scalars(select(RoundMember).where(RoundMember.household_id==record.household_id,RoundMember.round_id==record.id)):
        if member.active and member.membership_id not in eligible:
            member.active=False;member.revision+=1;member.updated_at=now
    record.state='closed';record.revision+=1;record.updated_at=now;db.flush()
    return view(db,record,context.membership.id)
