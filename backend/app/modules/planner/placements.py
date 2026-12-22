"""Reviewed physical placement for canonical batch outputs, never provenance guesses."""
from decimal import Decimal
from sqlalchemy import select,or_,and_
from app.core.errors import fail
from app.modules.inventory.models import Lot
from app.modules.inventory.service import scoped,touch
from app.modules.recipes.nutrition import decimal_string as ds
from . import actual_models as m,placement_schemas as s,actual_storage as domain,safety
from .cooking_models import KitchenStorage


def physical(db,batch):
    model,id = (m.FinishedFood,batch.output_food_id) if batch.output_food_id else (Lot,batch.output_lot_id)
    if id is None:
        return None
    return scoped(db,model,batch.household_id,id)


def history_for(db,batch,row):
    from .actual import lot_history
    from .actual_schemas import FoodHistory
    return FoodHistory.model_validate(row.history).as_history(str(row.id)) if batch.output_food_id else lot_history(row)


def row_for(db,household_id,batch_id):
    return db.scalar(select(m.OutputPlacement).where(m.OutputPlacement.household_id == household_id,m.OutputPlacement.batch_id == batch_id))


def review_problem(db,batch,output,placement):
    if placement is None or not placement.reviewed or not placement.rule_source.strip():
        return 'ACTUAL_STORAGE_UNREVIEWED'
    history = history_for(db,batch,output)
    frozen = history.frozen_at is not None and history.thawed_at is None
    if placement.not_required_confirmed:
        return 'FREEZER_SPACE_UNCONFIRMED' if frozen else None
    if not placement.storage_id:
        return 'ACTUAL_STORAGE_UNKNOWN'
    space = scoped(db,KitchenStorage,batch.household_id,placement.storage_id)
    if not space.confirmed or space.capacity is None:
        return 'STORAGE_CAPACITY_UNKNOWN'
    if not space.capabilities_confirmed or not space.capabilities_rule_source.strip() or placement.state not in space.states:
        return 'STORAGE_CAPABILITY_UNCONFIRMED'
    if safety.storage_amount(placement.space_quantity,placement.unit,space.unit) is None:
        return 'STORAGE_UNIT_UNCONFIRMED'
    if frozen != (placement.state == 'frozen'):
        return 'ACTUAL_STORAGE_STATE_UNREVIEWED'
    latest = max(value for value in (history.prepared_at,history.cooled_at,history.frozen_at,history.thawed_at) if value is not None)
    if placement.since < latest:
        return 'ACTUAL_STORAGE_TRANSITION_UNREVIEWED'
    if placement.quantity_mode == 'linear_remaining' and output.quantity > placement.reviewed_quantity:
        return 'ACTUAL_STORAGE_RECOUNT_REVIEW'
    return None


def save_fact(db,household_id,batch,body,expected,now,actor_membership_id):
    from .actual import no_future
    output = physical(db,batch)
    if output is None or output.quantity == 0 or output.status in ('consumed','discarded'):
        fail(409,'ACTUAL_FOOD_TERMINAL','Only remaining physical output can receive storage review.')
    no_future(body.since,now)
    if body.since < batch.completed_at:
        fail(422,'INVALID_STOCK_HISTORY','An output location cannot precede actual completion.')
    if body.storage_id:
        scoped(db,KitchenStorage,household_id,body.storage_id)
    row = row_for(db,household_id,batch.id)
    if (row.revision if row else 0) != expected:
        fail(409,'REVISION_CONFLICT','Review the current physical output location before replacing it.')
    if row and body.since < row.since:
        fail(409,'LOT_PROVENANCE_IMMUTABLE','Retain the latest actual location transition.')
    before = view(db,batch,row,output).model_dump(mode='json') if row else None
    if row is None:
        row = m.OutputPlacement(household_id=household_id,batch_id=batch.id,updated_at=now)
        db.add(row)
    else:
        touch(row,now)
    fields = body.model_dump(exclude={'client_operation_id','expected_revision'})
    fields['space_quantity'] = Decimal(body.space_quantity) if body.space_quantity is not None else None
    for key,value in fields.items():
        setattr(row,key,value)
    row.reviewed_quantity = output.quantity
    db.flush()
    if body.reviewed:
        problem = review_problem(db,batch,output,row)
        if problem:
            fail(409,'ACTUAL_STORAGE_CONFLICT','Review the actual food state and quantitative storage configuration.',params={'reason':problem})
    result = view(db,batch,row,output)
    db.add(m.PlacementChange(household_id=household_id,placement_id=row.id,actor_membership_id=actor_membership_id,
        placement_revision=row.revision,before_snapshot=before,after_snapshot=result.model_dump(mode='json'),updated_at=now))
    db.flush()
    return result


def view(db,batch,row,output=None):
    output = output or physical(db,batch)
    return s.PlacementView(id=row.id,revision=row.revision,batch_id=batch.id,food_id=batch.output_food_id,lot_id=batch.output_lot_id,
        storage_id=row.storage_id,space_quantity=ds(row.space_quantity),unit=row.unit,state=row.state,since=row.since,
        quantity_mode=row.quantity_mode,not_required_confirmed=row.not_required_confirmed,reviewed=row.reviewed,rule_source=row.rule_source,
        reviewed_quantity=ds(row.reviewed_quantity),remaining_quantity=ds(output.quantity),output_unit=batch.unit,status=output.status)


def save(db,context,batch_id,body,now):
    from .actual import retry,remember
    previous,digest = retry(db,context,body,'output_placement',batch_id)
    if previous:
        return s.PlacementView.model_validate(previous)
    batch = scoped(db,m.CookingBatch,context.household.id,batch_id)
    result = save_fact(db,context.household.id,batch,body,body.expected_revision,now,context.membership.id)
    return remember(db,context,body,'output_placement',digest,result,now)


def listing(db,household_id):
    return [view(db,scoped(db,m.CookingBatch,household_id,row.batch_id),row) for row in db.scalars(select(m.OutputPlacement).where(
        m.OutputPlacement.household_id == household_id).order_by(m.OutputPlacement.updated_at.desc(),m.OutputPlacement.id))]


def physical_facts(db,household_id):
    facts,problems = [],[]
    query = select(m.CookingBatch).outerjoin(m.FinishedFood,m.FinishedFood.id == m.CookingBatch.output_food_id).outerjoin(Lot,Lot.id == m.CookingBatch.output_lot_id).where(
        m.CookingBatch.household_id == household_id,m.CookingBatch.actual_quantity > 0,or_(
            and_(m.FinishedFood.quantity > 0,m.FinishedFood.status.in_(('available','quarantined'))),
            and_(Lot.quantity > 0,Lot.status.in_(('available','quarantined'))),
            and_(m.CookingBatch.output_food_id.is_(None),m.CookingBatch.output_lot_id.is_(None)))).limit(20001)
    rows = db.scalars(query).all()
    if len(rows) > 20000:
        return (), (safety.SafetyConflict('SEARCH_LIMIT','','ACTUAL_STORAGE_WORK_LIMIT'),)
    for batch in rows:
        output = physical(db,batch)
        if output is None:
            problems.append(safety.SafetyConflict('NEEDS_REVIEW',str(batch.id),'ACTUAL_OUTPUT_MISSING'))
            continue
        placement = row_for(db,household_id,batch.id)
        problem = review_problem(db,batch,output,placement) if output.quantity > 0 and output.status not in ('consumed','discarded') else None
        if problem:
            problems.append(safety.SafetyConflict('NEEDS_REVIEW',str(batch.id),problem))
        facts.append(domain.PhysicalOutput(str(output.id),output.quantity,output.status,
            str(placement.storage_id) if placement and placement.storage_id else None,
            placement.space_quantity if placement else None,placement.unit if placement else None,placement.state if placement else None,
            placement.since if placement else batch.completed_at,placement.reviewed_quantity if placement else None,
            placement.quantity_mode if placement else 'fixed',placement.not_required_confirmed if placement else False,
            placement.reviewed if placement and problem not in {'ACTUAL_STORAGE_UNREVIEWED','ACTUAL_STORAGE_UNKNOWN','FREEZER_SPACE_UNCONFIRMED','ACTUAL_STORAGE_STATE_UNREVIEWED','ACTUAL_STORAGE_TRANSITION_UNREVIEWED','ACTUAL_STORAGE_RECOUNT_REVIEW'} else False,placement.rule_source if placement else ''))
    return tuple(facts),tuple(problems)


def canonical_lot_batch(db,household_id,lot_id):
    return db.scalar(select(m.CookingBatch).where(m.CookingBatch.household_id == household_id,m.CookingBatch.output_lot_id == lot_id))


def history(db,household_id,batch_id):
    scoped(db,m.CookingBatch,household_id,batch_id)
    row = row_for(db,household_id,batch_id)
    if row is None:
        return []
    return [s.PlacementChangeView(id=entry.id,at=entry.updated_at,before=entry.before_snapshot,after=entry.after_snapshot)
        for entry in db.scalars(select(m.PlacementChange).where(m.PlacementChange.household_id == household_id,
            m.PlacementChange.placement_id == row.id).order_by(m.PlacementChange.placement_revision))]
