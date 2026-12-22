"""Independent safety and stock checks for a chronological cooking proposal."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from app.modules.inventory.models import Lot
from . import cooking_models as m, cooking_schemas as s, safety, storage


def validate(db, household_id, groups, meal_times, configured, steps, calculated=None, production_batches=None, *, extra_holds=(), component_capacity=None):
    conflicts = []

    def issue(code, subject, reason, related=''):
        conflicts.append(s.CookingConflict(code=code, subject_id=str(subject), resource_id=str(related), reason=reason))

    requirements = {(str(row.membership_id) if row.membership_id else 'guest:'+row.guest_key): row
                    for row in db.scalars(select(m.DinerRequirement).where(m.DinerRequirement.household_id == household_id))}
    policies = {row.production_id: row for row in configured.handling}
    workflows = {row.recipe_version_id: row for row in db.scalars(select(m.RecipeWorkflow).where(m.RecipeWorkflow.household_id == household_id))}
    storages = tuple(safety.Storage(str(row.id),row.capacity,row.unit,row.confirmed,tuple(row.states),row.capabilities_confirmed,row.capabilities_rule_source) for row in db.scalars(select(m.KitchenStorage).where(m.KitchenStorage.household_id == household_id)))
    histories, consumptions, holds, production_steps = [], [], [], defaultdict(list)
    for step in steps:
        production_steps[step.production_id].append(step)
    from app.modules.plans.service import diners_for
    from .cooking import workflow_basis
    for production_id, meals in groups.items():
        workflow = workflows.get(meals[0].recipe_version_id)
        if workflow is not None and workflow.source_digest != workflow_basis(db, household_id, workflow.recipe_version_id):
            issue('NEEDS_REVIEW', production_id, 'WORKFLOW_SOURCE_CHANGED')
        if workflow is None or not workflow.allergens_reviewed:
            issue('NEEDS_REVIEW', production_id, 'ALLERGENS_UNREVIEWED')
        for meal in meals:
            for diner in diners_for(db, meal):
                identity = str(diner.membership_id) if diner.membership_id else 'guest:'+diner.guest_key
                requirement = requirements.get(identity)
                if requirement is None or not requirement.reviewed:
                    issue('NEEDS_REVIEW', meal.id, 'DINER_REQUIREMENTS_UNKNOWN', identity)
                elif workflow is not None:
                    for allergen_id in sorted(set(workflow.allergens) & set(requirement.excluded_allergens)):
                        issue('NO_MATCH', meal.id, 'ALLERGEN_EXCLUSION', allergen_id)
        policy = policies.get(production_id)
        if policy is None:
            issue('NEEDS_REVIEW', production_id, 'HANDLING_UNKNOWN')
            continue
        actual = production_steps[production_id]
        if not actual or workflow is None:
            continue
        all_keys = frozenset(raw['key'] for raw in workflow.steps)
        batches = (production_batches or {}).get(production_id,())
        if policy.storage_actions and any(meal.id not in policy.meal_ready_steps for meal in meals):
            issue('NEEDS_REVIEW',production_id,'MEAL_READINESS_UNKNOWN')
        for batch in batches:
            batch_id = str(production_id)+':'+str(batch.number)
            by_key = {step.id.rsplit(':',1)[-1]:step for step in actual if step.id.rsplit(':',1)[0] == batch_id}
            prepared = by_key.get(policy.prepared_step)
            if prepared is None:
                issue('NEEDS_REVIEW',production_id,'HANDLING_STEP_MISSING',policy.prepared_step)
                continue
            for field in ('cooled_step','frozen_step','thawed_step'):
                key = getattr(policy,field)
                if key is not None and key not in all_keys:
                    issue('NEEDS_REVIEW',production_id,'HANDLING_STEP_MISSING',key)
            selected = {field:by_key.get(getattr(policy,field)) for field in ('cooled_step','frozen_step','thawed_step')}
            for share in batch.shares:
                ready_key = policy.meal_ready_steps.get(UUID(share.meal_id),policy.prepared_step)
                ready = by_key.get(ready_key)
                if ready is None:
                    issue('NEEDS_REVIEW',share.meal_id,'READINESS_STEP_MISSING',ready_key)
                    continue
                for field in ('frozen_step','thawed_step'):
                    transition = selected[field]
                    if transition is not None and transition.start <= share.at < transition.end:
                        issue('TIME_WINDOW',share.meal_id,'CONSUMPTION_DURING_STORAGE_TRANSITION',transition.id)
                events = {field:(value.end if value is not None and value.end <= share.at else None) for field,value in selected.items()}
                history_id = 'output:'+batch_id+':'+share.meal_id
                first_preparation = min(step.start for step in by_key.values())
                histories.append(safety.History(history_id,max([ready.end,*(value for value in events.values() if value is not None)]),
                    policy.deadline_policy,policy.use_by,policy.rule_source,policy.storage_confirmed,prepared_at=first_preparation,
                    cooled_at=events['cooled_step'],frozen_at=events['frozen_step'],thawed_at=events['thawed_step'],
                    freezing_suitable=policy.freezing_suitable,thawing_confirmed=policy.thawing_confirmed))
                consumptions.append(safety.Consumption(batch_id+':'+share.meal_id,share.at,(history_id,)))
            if policy.storage_actions:
                phases = storage.Phases(policy.prepared_step,all_keys,tuple(storage.Action(str(action.storage_id),Decimal(action.quantity),
                    action.unit,action.state,action.start_step,action.start_boundary,action.end_step,action.end_boundary,action.quantity_mode)
                    for action in policy.storage_actions),policy.cooled_step,policy.frozen_step,policy.thawed_step,
                    policy.cooling_latest_at,policy.cooling_not_required_confirmed)
                assigned,failed = storage.build(batch_id,batch,workflow.batch_servings,
                    {key:storage.Milestone(step.start,step.end) for key,step in by_key.items()},phases)
                holds.extend(assigned)
                for conflict in failed:
                    issue(conflict.code,conflict.subject_id,conflict.reason,conflict.related_id)
            elif selected['frozen_step'] is not None or selected['thawed_step'] is not None:
                issue('NEEDS_REVIEW',production_id,'STORAGE_TRANSITIONS_UNREVIEWED')
            elif not policy.storage_not_required_confirmed:
                if policy.storage_id is None:
                    issue('NEEDS_REVIEW',production_id,'STORAGE_LOCATION_UNKNOWN')
                else:
                    if policy.storage_state is None:
                        issue('NEEDS_REVIEW',production_id,'STORAGE_STATE_UNKNOWN',policy.storage_id)
                    last = max(share.at for share in batch.shares)+timedelta(microseconds=1)
                    if prepared.end < last:
                        holds.append(safety.Hold(batch_id+':legacy',str(policy.storage_id),Decimal(policy.storage_quantity),
                                     policy.storage_unit,prepared.end,last,policy.storage_state))
            if len(holds) > 20000:
                issue('SEARCH_LIMIT',production_id,'STORAGE_HOLD_LIMIT')
                return conflicts,[]
    if calculated is not None:
        for component in calculated.components:
            if Decimal(component.residual_qty) > 0:
                for production_id in component.production_ids:
                    if UUID(str(production_id)) not in groups:
                        continue
                    capacity = (component_capacity or {}).get(str(component.component_version_id))
                    if capacity is None:
                        issue('NEEDS_REVIEW',production_id,'COMPONENT_WORKFLOW_UNREVIEWED',component.component_version_id)
                    elif Decimal(component.residual_qty) > capacity:
                        issue('NEEDS_REVIEW',production_id,'COMPONENT_DEMAND_CHANGED',component.component_version_id)
        unmet = {UUID(id) for group in calculated.groups if group.required.value > 0 for id in group.production_ids}
        for conflict in calculated.conflicts:
            if conflict.production_id and UUID(str(conflict.production_id)) not in groups:
                continue
            if conflict.code.startswith('LOT_') and conflict.production_id and UUID(str(conflict.production_id)) not in unmet:
                # Skipped spare lots do not invalidate an otherwise fully funded
                # production. Allocated histories are checked independently below.
                continue
            issue(conflict.code, conflict.production_id or '', 'STOCK_INPUT', conflict.lot_id or '')
        for group in calculated.groups:
            if group.required.value > 0:
                for production_id in group.production_ids:
                    if UUID(production_id) in groups:
                        issue('NEEDS_REVIEW', production_id, 'PHYSICAL_STOCK_MISSING', group.key.identity)
        # Validate every allocated input through actual consumption; processing
        # and a newly entered output deadline cannot extend that original limit.
        lots = {}
        uses = defaultdict(set)
        for assignment in calculated.allocations:
            id = UUID(assignment.production_id)
            if id in groups:
                lots[assignment.lot_id] = db.get(Lot, UUID(assignment.lot_id))
                uses[id].add(assignment.lot_id)
        for id, row in lots.items():
            from .actual import lot_history
            histories.append(lot_history(row))
        for production_id, ids in uses.items():
            for meal in groups[production_id]:
                if meal.id in meal_times:
                    consumptions.append(safety.Consumption('inputs:'+str(meal.id), meal_times[meal.id], tuple(sorted(ids))))
    for conflict in safety.validate(tuple(histories), tuple(consumptions), storages, (*holds,*extra_holds)):
        issue(conflict.code, conflict.subject_id, conflict.reason, conflict.related_id)
    return conflicts,holds
