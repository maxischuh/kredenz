"""Read-only actual occupancy feedback for candidate preparation placements."""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select,func
from fastapi import HTTPException
from app.modules.inventory.models import Lot,ComponentInput,RecipeComponent
from app.modules.inventory.quantities import scaled_shares
from app.modules.nutrition.models import RecipeIngredient
from app.modules.shopping import engine
from . import actual_storage as domain,safety


class Occupancy:
    def __init__(self,db,household,facts,fulfillment,meals,meal_times,batches,policies,proposed,now,end,work_limit):
        self.db,self.household,self.facts = db,household,facts
        self.meals = {str(meal.event_id):meal for meal in meals}
        self.by_id = {str(meal.id):meal for meal in meals}
        self.times,self.batches,self.policies = meal_times,batches,policies
        self.proposed,self.now,self.end = proposed,now,end
        self.remaining_work,self.cached = work_limit,None
        self.food_uses = tuple(domain.PlannedUse('meal:'+row.need_id+':'+row.lot_id,row.lot_id,
            meal_times[self.meals[row.need_id].id],row.lot_quantity.value) for row in fulfillment.allocations
            if row.need_id in self.meals and self.meals[row.need_id].id in meal_times)
        component_ids = set(str(id) for id in db.scalars(select(Lot.id).where(Lot.household_id == household.id,Lot.component_version_id.is_not(None),Lot.id.in_([UUID(row.id) for row in facts]))))
        self.component_ids = {row.id for row in facts if row.id in component_ids and row.remaining > 0 and row.status == 'available'}
        # Bound actual stock-allocation work before constructing another candidate.
        lots = db.scalar(select(func.count()).select_from(Lot).where(Lot.household_id == household.id,Lot.quantity > 0))
        versions = {row.recipe_version_id for row in proposed.productions.values() if row.recipe_version_id}
        lines = db.scalar(select(func.count()).select_from(RecipeIngredient).where(RecipeIngredient.household_id == household.id,RecipeIngredient.recipe_version_id.in_(versions)))
        components = db.scalar(select(func.count()).select_from(ComponentInput).where(ComponentInput.household_id == household.id,ComponentInput.component_version_id.in_(select(RecipeComponent.component_version_id).where(RecipeComponent.household_id == household.id,RecipeComponent.recipe_version_id.in_(versions)))))
        self.estimate = len(facts)+len(meals)+(lines+components)*max(1,len(meals))*max(1,lots)

    def project(self,milestones):
        key = tuple(sorted((id,row.start,row.end) for id,row in milestones.items()))
        if self.cached and self.cached[0] == key:
            return self.cached[1:]
        if self.remaining_work < len(self.facts)+len(self.food_uses):
            return self.limit(),None
        self.remaining_work -= len(self.facts)+len(self.food_uses)
        uses,problems,calculated = list(self.food_uses),[],None
        if self.component_ids:
            if self.remaining_work < self.estimate:
                return self.limit(),None
            self.remaining_work -= self.estimate
            windows = {}
            for id,entries in self.batches.items():
                starts = [row.start for key,row in milestones.items() if key.startswith(str(id)+':')]
                meal_at = [self.times[meal.id] for meal in self.meals.values() if meal.production_id == id and meal.id in self.times]
                if starts and meal_at:
                    windows[id] = min(starts),max(meal_at)+timedelta(microseconds=1)
            try:
                calculated = engine.calculate(self.db,self.household,self.proposed,consumption_windows=windows)
            except HTTPException as error:
                if error.status_code != 409:
                    raise
                problems.append(safety.SafetyConflict('NEEDS_REVIEW','','ACTUAL_COMPONENT_ALLOCATION_REVIEW'))
            except engine.stock.InventoryConflict:
                problems.append(safety.SafetyConflict('NEEDS_REVIEW','','ACTUAL_COMPONENT_ALLOCATION_REVIEW'))
            if calculated:
                needs = {row.id:row for row in calculated.needs}
                for assignment in calculated.allocations:
                    if assignment.lot_id not in self.component_ids:
                        continue
                    need = needs[assignment.need_id]
                    meal = self.meals.get(need.event_id)
                    policy = self.policies.get(UUID(need.production_id))
                    entries = []
                    for batch in self.batches.get(UUID(need.production_id),()):
                        shares = [share.servings for share in batch.shares if self.by_id[share.meal_id].event_id == meal.event_id] if meal else []
                        if shares:
                            milestone = milestones.get(str(need.production_id)+':'+str(batch.number)+':'+policy.prepared_step) if policy else None
                            entries.append((batch.number,sum(shares,Decimal(0)),milestone))
                    if not entries or any(row[2] is None for row in entries):
                        problems.append(safety.SafetyConflict('NEEDS_REVIEW',assignment.lot_id,'ACTUAL_COMPONENT_USE_UNKNOWN'))
                        continue
                    portions = tuple(row[1] for row in entries)
                    amounts = scaled_shares(assignment.lot_quantity.value,portions,sum(portions,Decimal(0)))
                    for (number,_,milestone),quantity in zip(entries,amounts,strict=True):
                        if quantity:
                            uses.append(domain.PlannedUse('component:'+assignment.lot_id+':'+assignment.need_id+':'+str(number),
                                assignment.lot_id,milestone.end,quantity,'end'))
        result = domain.project(self.facts,tuple(uses),now=self.now,start=self.now,end=self.end)
        result = domain.Projection(result.holds,tuple(sorted(set(result.conflicts)|set(problems))))
        self.cached = key,result,calculated
        return result,calculated

    def limit(self):
        return domain.Projection((),(safety.SafetyConflict('SEARCH_LIMIT','','ACTUAL_STORAGE_WORK_LIMIT'),))
