import {useEffect,useRef,useState} from 'react';
import type {components} from '../../../api/schema';
import {ApiError,apiRequest} from '../../../api/client';
import {errorText,translate,useI18n} from '../../../i18n';
import {formatDate,formatExactDecimal,formatNumber} from '../../../i18n/format';
import {destinationHref} from '../../../navigation';
import {ErrorBox,Form,useAction} from '../../shopping/common';
import {slotKey} from '../MealEditor';

type Plan=components['schemas']['PlanView'];type Result=components['schemas']['VariantResult'];type Request=components['schemas']['VariantRequest'];type Mode=components['schemas']['VariantView']['mode'];
const metrics=['preference','nutrition','time','reuse','variety','waste'] as const;
const modes=['balanced','diverse','efficient','quick'] as const;

export function VariantsPanel({household,csrf,plan,onApplied}:{household:string;csrf:string;plan:Plan;onApplied:(value:Plan)=>Promise<void>}){
 const {t,language}=useI18n();const action=useAction();const [selected,setSelected]=useState<Mode[]>(['balanced','diverse','efficient']);
 const [weights,setWeights]=useState<Record<string,string>>({});const [budget,setBudget]=useState('');const [result,setResult]=useState<Result|null>(null);
 const current=useRef(plan);current.current=plan;
 useEffect(()=>{setResult(null);},[plan.id,plan.revision]);
 const path=`/households/${household}/plans/${plan.id}`;
 function compare(){
  const expected=plan.revision;
  void action.run(async()=>{
   if(!selected.length)throw new ApiError(422,'INVALID_PLANNING_MODES');
   const custom:Record<string,number>={};
   for(const [key,value] of Object.entries(weights)){if(!value.trim())continue;if(!/^\d{1,4}$/.test(value)||Number(value)>1000)throw new ApiError(422,'INVALID_PLANNING_WEIGHTS');custom[key]=Number(value);}
   if(budget&&(!/^\d{1,5}$/.test(budget)||Number(budget)<1||Number(budget)>10000))throw new ApiError(422,'INVALID_SEARCH_BUDGET');
   const body:Request={expected_revision:expected,modes:modes.filter(mode=>selected.includes(mode)),weights:custom,node_limit:budget?Number(budget):2000};
   return apiRequest<Result>(path+'/variants',{method:'POST',body:JSON.stringify(body)},csrf);
  },value=>{if(current.current.id===plan.id&&current.current.revision===expected)setResult(value);});
 }
 const stale=action.error instanceof ApiError&&['STALE_REVISION','VARIANT_INPUT_CHANGED'].includes(action.error.code);
 return <section className="variants-panel" aria-labelledby="variants-title"><h3 id="variants-title">{t('variants.title')}</h3>
  <p>{t('variants.intro')}</p><p className="notice">{t('variants.uncheckedHint')}</p><ErrorBox error={action.error}/>
  <Form label={t('variants.compare')} onSubmit={compare}><fieldset><legend>{t('variants.modes')}</legend><div className="variant-modes">{modes.map(mode=><label className="checkbox-row" key={mode}><input type="checkbox" checked={selected.includes(mode)} onChange={event=>setSelected(previous=>event.target.checked?[...previous,mode]:previous.filter(value=>value!==mode))}/><span>{t(`variants.mode.${mode}`)}</span></label>)}</div></fieldset>
   <details><summary>{t('variants.settings')}</summary><p className="muted">{t('variants.weightsHint')}</p><div className="variant-weights">{metrics.map(metric=><label key={metric}>{t(`variants.metric.${metric}`)}<input aria-label={t('variants.weightFor',{metric:t(`variants.metric.${metric}`)})} inputMode="numeric" value={weights[metric]??''} maxLength={4} pattern="[0-9]{1,4}" onChange={event=>setWeights(previous=>({...previous,[metric]:event.target.value}))} onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_PLANNING_WEIGHTS'))} onInput={event=>event.currentTarget.setCustomValidity('')}/></label>)}</div>
    <label>{t('variants.budget')}<input inputMode="numeric" value={budget} maxLength={5} pattern="[0-9]{1,5}" onChange={event=>setBudget(event.target.value)} onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_SEARCH_BUDGET'))} onInput={event=>event.currentTarget.setCustomValidity('')}/></label>
   </details><button disabled={action.busy||plan.state==='superseded'||plan.meals.length===0}>{t(action.busy?'variants.comparing':'variants.compare')}</button>
  </Form>
  {result&&<div className="variant-results" aria-live="polite"><p>{t('variants.found',{count:result.assignments_count})}</p>
   {!result.search_complete&&<p className="notice">{t('variants.incomplete')}</p>}
   {!!result.conflicts.length&&<div className="variant-conflicts"><h4>{t('variants.conflicts')}</h4>{result.conflicts.map((conflict,index)=><p key={index}>{errorText(conflict)}{conflict.params?.reason==='ROUND_REQUIRED'&&<> <a href={destinationHref('discover',household)}>{t('variants.openVoting')}</a></>}</p>)}</div>}
   {!result.alternatives.length&&<p>{t('variants.noAlternatives')}</p>}
   {result.alternatives.map((variant,index)=><article className="variant-card" key={variant.id} aria-label={t('variants.named',{number:index+1,mode:t(`variants.mode.${variant.mode}`)})}>
    <div className="section-heading"><h4>{t(`variants.mode.${variant.mode}`)}</h4><span className="item-status">{t('variants.unchecked')}</span></div>
    <p className="variant-score">{variant.score===null?t('variants.scoreUnknown'):t('variants.score',{score:formatNumber(variant.score,language,2)})}</p>
    <ul className="variant-meals">{variant.meals.map(meal=><li key={meal.meal_id}><p className="eyebrow">{formatDate(meal.local_date,language)} · {slotKey(meal.slot)?t(slotKey(meal.slot)!):meal.slot}</p><p>{meal.title}{meal.locked&&<span className="meal-lock"> · {t('week.locked')}</span>}</p></li>)}</ul>
    <details><summary>{t('variants.metrics')}</summary><p>{t('variants.coverageHint')}</p><dl className="variant-metrics">{metrics.map(metric=><div key={metric}><dt>{t(`variants.metric.${metric}`)}</dt><dd>{variant.metrics[metric]===null?t('variants.unknown'):formatNumber(variant.metrics[metric]!,language,2)}{variant.omitted_metrics.includes(metric)&&<p className="muted">{translate('variants.reason.'+variant.metric_reasons[metric])}</p>}</dd></div>)}</dl></details>
    <details><summary>{t('variants.purchases')}</summary><p className="muted">{t('variants.purchaseHint')}</p>{variant.purchase_deltas===null?<p>{t('variants.purchaseUnknown')}</p>:variant.purchase_deltas.length===0?<p>{t('variants.noPurchaseDelta')}</p>:<ul className="variant-deltas">{variant.purchase_deltas.map(delta=><li key={delta.ingredient_id+':'+delta.unit}><strong>{delta.label}</strong><p>{t('variants.purchaseChange',{before:formatExactDecimal(delta.before,language),after:formatExactDecimal(delta.after,language),unit:delta.unit==='count'?t('shopping.unit.count'):delta.unit})}</p></li>)}</ul>}</details>
    {!!variant.conflicts.length&&<details className="variant-warnings"><summary>{t('variants.reviewBeforeRelease')}</summary><ul>{variant.conflicts.map((conflict,index)=><li key={index}>{errorText(conflict)}</li>)}</ul></details>}
    <button disabled={action.busy||stale} onClick={()=>void action.run(async()=>{const value=await apiRequest<Plan>(path+'/variants/'+variant.id+'/apply',{method:'POST',body:JSON.stringify({expected_revision:result.plan_revision})},csrf);await onApplied(value);})}>{t('variants.useDraft')}</button>
   </article>)}
  </div>}
 </section>;
}
