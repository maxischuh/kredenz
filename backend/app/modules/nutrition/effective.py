"""Read effective recipe nutrition without writing or mixing unreviewed sources."""
from decimal import Decimal
import hashlib,json
from sqlalchemy import select
from app.modules.recipes.models import RecipeOverride,RecipeVersion
from app.modules.recipes.nutrition import source_nutrition,decimal_string
from app.modules.inventory.models import ComponentVersion,RecipeComponent
from app.modules.inventory.quantities import Quantity,convert
from app.modules.nutrition.components import component_use,load_batch
from app.modules.nutrition.calculations import METRICS,Profile,Input,calculate,protein_score,fibre_score,protein_band,display_score,rounding_crosses_threshold
from app.modules.nutrition.models import RecipeIngredient,NutrientProfile,RecipeNutritionPreference,NutritionSettings
from app.modules.nutrition.schemas import ComponentNutritionReview,NutritionView,NutrientSource,MetricCoverage,NutritionConflictView,SettingsView


def settings_view(db,household_id):
    row=db.scalar(select(NutritionSettings).where(NutritionSettings.household_id==household_id))
    return SettingsView(revision=row.revision if row else 0,protein_thresholds=row.protein_thresholds if row else ['0.5','0.65','0.8','1'],
        fibre_thresholds=row.fibre_thresholds if row else ['1','1.5','2'],protein_tags=row.protein_tags if row else True,fibre_tags=row.fibre_tags if row else True)


def thresholds(settings):
    return tuple(reversed(list(zip([Decimal('0'),*(Decimal(value) for value in settings.protein_thresholds)],['low','moderate','good','high','very_high']))))


def add_scores(view,settings):
    values={metric:Decimal(getattr(view,metric)) if getattr(view,metric) is not None else None for metric in METRICS}
    valid=lambda metric:view.metric_sources.get(metric) is not None and view.metric_sources[metric].verified
    p_score=protein_score(values['kcal'],values['protein_g']) if valid('kcal') and valid('protein_g') else None
    f_score=fibre_score(values['kcal'],values['fibre_g']) if valid('kcal') and valid('fibre_g') else None
    view.protein_score=decimal_string(p_score);view.fibre_score=decimal_string(f_score)
    view.protein_score_display=display_score(p_score);view.fibre_score_display=display_score(f_score)
    bands=thresholds(settings)
    view.protein_band=protein_band(p_score,bands)
    view.protein_rounding_crosses_threshold=rounding_crosses_threshold(p_score,bands)
    if f_score is not None:
        view.fibre_band=next(label for threshold,label in reversed(list(zip([Decimal(0),*(Decimal(value) for value in settings.fibre_thresholds)],['low','moderate','good','high']))) if f_score>=threshold)
    view.protein_tags_enabled=settings.protein_tags;view.fibre_tags_enabled=settings.fibre_tags
    return view


class RecipeSources:
    """Everything recipe nutrition reads, loaded once for a whole page of recipes.

    ``pairs`` are ``(recipe, version)`` rows of one household. The number of queries
    does not grow with the number of recipes; only distinct components add reads.
    """

    def __init__(self,db,household_id,pairs):
        self.db=db
        recipe_ids=[recipe.id for recipe,_ in pairs];versions={version.id:version for _,version in pairs}
        self.settings=settings_view(db,household_id)
        self.overrides={row.recipe_id:row for row in db.scalars(select(RecipeOverride).where(RecipeOverride.household_id==household_id,RecipeOverride.recipe_id.in_(recipe_ids),RecipeOverride.field=='servings'))}
        self.preferences={row.recipe_id:row for row in db.scalars(select(RecipeNutritionPreference).where(RecipeNutritionPreference.household_id==household_id,RecipeNutritionPreference.recipe_id.in_(recipe_ids)))}
        self.lines={}
        for line in db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id==household_id,RecipeIngredient.recipe_version_id.in_(versions)).order_by(RecipeIngredient.position)):
            self.lines.setdefault(line.recipe_version_id,[]).append(line)
        profile_ids={line.profile_id for lines in self.lines.values() for line in lines if line.profile_id}
        self.profiles={row.id:row for row in db.scalars(select(NutrientProfile).where(NutrientProfile.household_id==household_id,NutrientProfile.id.in_(profile_ids)))} if profile_ids else {}
        self.uses={}
        for use in db.scalars(select(RecipeComponent).where(RecipeComponent.household_id==household_id,RecipeComponent.recipe_version_id.in_(versions))):
            self.uses.setdefault(use.recipe_version_id,{})[use.source_line_id]=use
        baseline_ids={row.based_on_version_id for row in self.preferences.values() if row.based_on_version_id}
        missing=baseline_ids-set(versions)
        self.baselines={**versions,**({row.id:row for row in db.scalars(select(RecipeVersion).where(RecipeVersion.household_id==household_id,RecipeVersion.id.in_(missing)))} if missing else {})}
        self._batches={}

    def component(self,version_id):
        if version_id not in self._batches:
            source=self.db.get(ComponentVersion,version_id)
            batch,fingerprint,_=load_batch(self.db,source)
            self._batches[version_id]=(source,batch,fingerprint)
        return self._batches[version_id]

    def parts(self,recipe,version):
        override=self.overrides.get(recipe.id)
        amount=Decimal(override.value_json) if override else version.servings
        reviewed_amount=None if override and override.needs_review else amount
        lines=self.lines.get(version.id,[])
        profiles={line.profile_id:self.profiles[line.profile_id] for line in lines if line.profile_id in self.profiles}
        return override,amount,reviewed_amount,lines,profiles,self.preferences.get(recipe.id)


def recipe_parts(db,recipe,version):
    return RecipeSources(db,recipe.household_id,[(recipe,version)]).parts(recipe,version)


def recipe_nutrition(db,recipe,version,sources=None):
    sources=sources or RecipeSources(db,recipe.household_id,[(recipe,version)])
    override,amount,yield_amount,lines,profiles,preference=sources.parts(recipe,version)
    settings=sources.settings
    choices=preference.source_choices if preference else {}
    mela=source_nutrition(version.nutrition_raw,override is not None and amount!=version.servings,thresholds(settings))
    mela.source_version=version.digest
    for metric in METRICS:
        known=getattr(mela,metric) is not None
        verified=known and mela.status!='needs_review' and not (override and override.needs_review)
        mela.metric_sources[metric]=NutrientSource(source='mela' if known else 'unknown',source_version=version.digest,basis=mela.basis,verified=verified)
        mela.coverage[metric]=MetricCoverage(known_inputs=1 if verified else 0,total_inputs=1,known_edible_g='0',total_edible_g=None,complete=verified)
    mela=add_scores(mela,settings)
    inputs=[];reviews=[];component_marks=[]
    uses=sources.uses.get(version.id,{})
    for line in lines:
        use=uses.get(line.id)
        if use is not None:
            # An explicitly replaced source line contributes only through its component, never twice.
            source,batch,batch_print=sources.component(use.component_version_id)
            quantity=convert(Quantity(use.output_quantity,use.unit),source.unit)
            inputs.append(component_use(str(line.id),quantity.value if quantity else None,batch if quantity else None,use.confirmed))
            component_marks.append((str(line.id),use.revision,str(use.component_version_id),batch_print))
            missing=[metric for metric in METRICS if batch.totals[metric] is None]
            unreviewed=[metric for metric in METRICS if not batch.retention_reviewed[metric]]
            if not use.confirmed or quantity is None or missing:
                reviews.append(ComponentNutritionReview(source_line_id=line.id,component_version_id=use.component_version_id,
                    unconfirmed=not use.confirmed or quantity is None,missing_metrics=missing,retention_unreviewed=unreviewed))
            continue
        profile=profiles.get(line.profile_id)
        values={metric:getattr(profile,metric) for metric in METRICS} if profile else None
        inputs.append(Input(str(line.id),line.edible_g,Profile(values,profile.basis_g,profile.source,profile.source_version) if profile else None,line.confirmed and (line.edible_g==0 or profile is not None and profile.confirmed)))
    calculated=calculate(inputs,yield_amount or Decimal(1))
    fingerprint=hashlib.sha256(json.dumps({'version':version.digest,'yield':decimal_string(yield_amount),
        'lines':[(str(line.id),line.revision,str(line.profile_id)) for line in lines if line.id not in uses],'components':component_marks,
        'profiles':[(str(profile.id),profile.revision,profile.source_version) for profile in sorted(profiles.values(),key=lambda value:value.id)]},sort_keys=True).encode()).hexdigest()
    estimated=any(line.id not in uses and line.edible_g and line.profile_id in profiles and profiles[line.profile_id].source=='estimate' for line in lines)
    derived=NutritionView(source='calculated',source_version=fingerprint,component_reviews=reviews,estimated=estimated)
    for metric,result in calculated.items():
        value=result.value if yield_amount is not None else None
        setattr(derived,metric,decimal_string(value))
        derived.coverage[metric]=MetricCoverage(known_inputs=result.coverage.known_inputs,total_inputs=result.coverage.total_inputs,
            known_edible_g=decimal_string(result.coverage.known_edible_g),total_edible_g=decimal_string(result.coverage.total_edible_g),complete=result.coverage.complete and yield_amount is not None)
        derived.metric_sources[metric]=NutrientSource(source='calculated' if value is not None else 'unknown',source_version=fingerprint,basis='serving',verified=value is not None)
    derived.status='complete' if all(getattr(derived,metric) is not None for metric in METRICS) else 'partial' if any(getattr(derived,metric) is not None for metric in METRICS) else 'unknown'
    derived=add_scores(derived,settings)
    effective=NutritionView(source_version=version.digest,component_reviews=reviews)
    baseline=sources.baselines.get(preference.based_on_version_id) if preference and preference.based_on_version_id else None
    conflicts=[];unverified=False
    for metric in METRICS:
        left,right=getattr(mela,metric),getattr(derived,metric)
        selected=choices.get(metric)
        if selected is None:
            selected='mela' if left is not None and mela.metric_sources[metric].verified else 'calculated' if right is not None else 'mela' if left is not None else 'calculated'
        source=mela if selected=='mela' else derived
        value=getattr(source,metric)
        verified=source.metric_sources[metric].verified
        if left is not None and right is not None and Decimal(left)!=Decimal(right) and mela.metric_sources[metric].verified and metric not in choices and not derived.estimated:
            conflicts.append(NutritionConflictView(code='NUTRITION_SOURCE_CONFLICT',metric=metric,params={'mela':left,'calculated':right}))
            verified=False
        changed=baseline is not None and baseline.id!=version.id and (baseline.servings!=version.servings or (selected=='mela' and baseline.nutrition_raw!=version.nutrition_raw) or (selected=='calculated' and baseline.ingredients_raw!=version.ingredients_raw))
        if metric in choices and changed:
            conflicts.append(NutritionConflictView(code='NUTRITION_SOURCE_CHANGED',metric=metric));verified=False
        if metric in choices and value is None:
            conflicts.append(NutritionConflictView(code='NUTRITION_SOURCE_UNAVAILABLE',metric=metric))
        setattr(effective,metric,value)
        effective.metric_sources[metric]=source.metric_sources[metric].model_copy(update={'verified':verified})
        effective.coverage[metric]=source.coverage[metric].model_copy(update={'complete':verified})
        if value is not None:
            if not verified:unverified=True
    bases={source.basis for metric,source in effective.metric_sources.items() if getattr(effective,metric) is not None}
    if len(bases)>1:
        for metric,source in effective.metric_sources.items():
            if getattr(effective,metric) is not None and source.basis!='serving':
                setattr(effective,metric,None)
                conflicts.append(NutritionConflictView(code='SERVING_BASIS_CONFLICT',metric=metric))
    names={source.source for metric,source in effective.metric_sources.items() if getattr(effective,metric) is not None}
    if any(source.source=='mela' and source.basis!='serving' and not source.verified for source in effective.metric_sources.values()):
        conflicts.append(NutritionConflictView(code='NUTRITION_UNREVIEWED_BASIS'))
    if unverified or conflicts:
        effective.status='needs_review'
    else:
        known=sum(getattr(effective,metric) is not None for metric in METRICS)
        effective.status='complete' if known==len(METRICS) else 'partial' if known else 'unknown'
    effective.source=next(iter(names)) if len(names)==1 else 'mixed' if names else 'unknown'
    effective.estimated=derived.estimated and 'calculated' in names
    if effective.source=='calculated':effective.source_version=fingerprint
    if any(source.basis!='serving' for metric,source in effective.metric_sources.items() if getattr(effective,metric) is not None):effective.basis='source_serving'
    effective=add_scores(effective,settings)
    return effective,mela,derived,conflicts
