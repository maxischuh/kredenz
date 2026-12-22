import {useEffect,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {apiRequest,ApiError} from '../../api/client';
import {useI18n,errorText} from '../../i18n';
import {formatDate,formatNumber,formatPercent,withUnit} from '../../i18n/format';
import {DecimalField} from './DecimalField';
import {NutritionSummary} from '../library/NutritionSummary';

type Result=components['schemas']['PersonalWeekNutrition'];type Target=components['schemas']['TargetView'];type TargetBody=components['schemas']['TargetPatch'];
const metrics=['kcal','protein_g','fibre_g','carbs_g','fat_g'] as const;
function Targets({value,busy,onSave}:{value:Target;busy:boolean;onSave:(body:TargetBody)=>Promise<void>}){
 const {t}=useI18n();const [values,setValues]=useState({...value});const [invalid,setInvalid]=useState<Record<string,boolean>>({});const [error,setError]=useState<unknown>(null);
 async function save(event:FormEvent){event.preventDefault();setError(null);try{if(Object.values(invalid).some(Boolean))throw new ApiError(422,'INVALID_NUTRIENT');await onSave({expected_revision:value.revision,kcal:values.kcal,protein_g:values.protein_g,fibre_g:values.fibre_g,share_with_planner:values.share_with_planner});}catch(reason){setError(reason);}}
 return <form onSubmit={event=>void save(event)}><p className="muted">{t('nutrition.targetHint')}</p>{error!==null&&<p role="alert">{errorText(error)}</p>}
  {(['kcal','protein_g','fibre_g'] as const).map(metric=><DecimalField key={metric} label={`${t(`nutrition.${metric}`)} (${metric==='kcal'?'kcal':'g'})`} initial={values[metric]} places={4} positive onChange={(amount,valid)=>{setValues(previous=>({...previous,[metric]:amount}));setInvalid(previous=>({...previous,[metric]:!valid}));}}/>)}
  <label className="checkbox-row"><input type="checkbox" checked={values.share_with_planner} onChange={event=>{const share=event.target.checked;setValues(previous=>({...previous,share_with_planner:share}));}}/>{t('nutrition.shareTargets')}</label><p className="muted">{t('nutrition.shareTargetsHint')}</p><button disabled={busy}>{t('nutrition.saveTargets')}</button>
 </form>;
}
export function PersonalNutrition({household,planId,revision,csrf}:{household:string;planId:string;revision:number;csrf:string}){
 const {t,language}=useI18n();const [open,setOpen]=useState(false);const [version,setVersion]=useState(0);const [data,setData]=useState<Result|null>(null);const [error,setError]=useState<unknown>(null);
 const [busy,setBusy]=useState(false);const alive=useRef(true);const busyRef=useRef(false);const route=`/households/${household}/plans/${planId}/nutrition/me`;
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{
  if(!open)return;const controller=new AbortController();setError(null);
  apiRequest<Result>(route,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setData(value);},reason=>{if(!controller.signal.aborted)setError(reason);});return()=>controller.abort();
 },[open,version,household,planId,revision]);
 return <details className="personal-nutrition" onToggle={event=>setOpen(event.currentTarget.open)}><summary>{t('nutrition.weekly')}</summary>
  {error!==null&&<p role="alert">{errorText(error)}</p>}
  <button className="secondary" disabled={busy} onClick={()=>setVersion(value=>value+1)}>{t('week.reload')}</button>
  {open&&!data&&!error&&<p role="status">{t('nutrition.loading')}</p>}
  {data&&<>
   <p>{t('nutrition.sourcePlanned')}</p><p>{t('nutrition.weekCoverage',{planned:t('nutrition.dayCount',{count:data.planned_days}),complete:t('nutrition.dayCount',{count:data.complete_days})})}</p>
   <NutritionSummary value={data.totals} details/>
   {metrics.map(metric=><div key={metric}><p className="muted">{t('nutrition.mealCoverage',{metric:t(`nutrition.${metric}`),known:data.coverage[metric].known_meals,total:t('nutrition.mealCount',{count:data.coverage[metric].total_meals})})}</p>
    {data.totals[metric]===null&&data.known_totals[metric]!==null&&<p>{t('nutrition.knownPartial',{value:withUnit(formatNumber(data.known_totals[metric]!,language),metric==='kcal'?'kcal':'g')})}</p>}
    {data.target_progress[metric]!==null&&<p>{t('nutrition.targetProgress',{metric:t(`nutrition.${metric}`),percent:formatPercent(Number(data.target_progress[metric]),language)})}</p>}
   </div>)}
   <details><summary>{t('nutrition.targets')}</summary><Targets key={data.targets.revision} value={data.targets} busy={busy} onSave={async body=>{
    if(busyRef.current)return;busyRef.current=true;setBusy(true);try{await apiRequest(`/households/${household}/nutrition-targets/me`,{method:'PATCH',body:JSON.stringify(body)},csrf);const result=await apiRequest<Result>(route);if(alive.current)setData(result);}finally{busyRef.current=false;if(alive.current)setBusy(false);}
   }}/></details>
   <div className="nutrition-days">{data.days.map(day=><details key={day.local_date} className="nutrition-day"><summary>{formatDate(day.local_date,language)} · {t(day.status==='empty'?'nutrition.emptyDay':day.status==='complete'?'nutrition.completeDay':'nutrition.partialDay')}</summary>
    {day.status!=='empty'&&<><NutritionSummary value={day.totals} details/>{metrics.map(metric=><p className="muted" key={metric}>{t('nutrition.mealCoverage',{metric:t(`nutrition.${metric}`),known:day.coverage[metric].known_meals,total:t('nutrition.mealCount',{count:day.coverage[metric].total_meals})})}</p>)}<ul>{day.meals.map(meal=><li key={meal.meal_id}><strong>{meal.title}</strong><p>{t('servings',{count:Number(meal.portions)})}</p>{meal.warnings.map(code=><p className="notice" key={code}>{errorText({code})}</p>)}</li>)}</ul></>}
   </details>)}</div>
  </>}
 </details>;
}
