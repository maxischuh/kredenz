import {useEffect,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {IngredientMapping} from './IngredientMapping';
import {NutritionSettings} from './NutritionSettings';
import {NutritionSummary} from '../library/NutritionSummary';

type Result=components['schemas']['RecipeNutrition'];type Settings=components['schemas']['SettingsView'];type Patch=components['schemas']['SourcePreferencePatch'];
const metrics=['kcal','protein_g','fibre_g','carbs_g','fat_g'] as const;
export function RecipeNutritionEditor({household,recipeId,csrf,onChanged}:{household:string;recipeId:string;csrf:string;onChanged:(value:Result)=>void}){
 const {t}=useI18n();const [open,setOpen]=useState(false);const [version,setVersion]=useState(0);const [data,setData]=useState<Result|null>(null);const [settings,setSettings]=useState<Settings|null>(null);
 const [error,setError]=useState<unknown>(null);const [busy,setBusy]=useState(false);const busyRef=useRef(false);const alive=useRef(true);
 const [choices,setChoices]=useState<NonNullable<Patch['source_choices']>>({});const [tags,setTags]=useState<NonNullable<Patch['manual_tags']>>([]);
 const prefix=`/households/${household}`;
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{
  if(!open)return;const controller=new AbortController();setError(null);
  Promise.all([apiRequest<Result>(prefix+'/recipes/'+recipeId+'/nutrition',{signal:controller.signal}),apiRequest<Settings>(prefix+'/nutrition-settings',{signal:controller.signal})]).then(([result,config])=>{
   if(controller.signal.aborted)return;setData(result);setSettings(config);setChoices(result.source_choices);setTags(result.manual_tags as typeof tags);
  },reason=>{if(!controller.signal.aborted)setError(reason);});return()=>controller.abort();
 },[open,version,household,recipeId]);
 function saved(value:Result){if(alive.current){setData(value);onChanged(value);}}
 async function action(run:()=>Promise<void>){if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);try{await run();}catch(reason){if(alive.current)setError(reason);}finally{busyRef.current=false;if(alive.current)setBusy(false);}}
 function saveSources(event:FormEvent){event.preventDefault();void action(async()=>{if(!data)return;const value=await apiRequest<Result>(prefix+'/recipes/'+recipeId+'/nutrition',{method:'PATCH',body:JSON.stringify({expected_revision:data.revision,source_choices:choices,manual_tags:tags})},csrf);saved(value);});}
 return <details className="nutrition-editor" onToggle={event=>setOpen(event.currentTarget.open)}><summary>{t('nutrition.edit')}</summary>
  {error!==null&&<p role="alert">{errorText(error)} <button onClick={()=>setVersion(value=>value+1)}>{t('actions.retry')}</button></p>}
  {open&&!data&&!error&&<p role="status">{t('nutrition.loading')}</p>}
  {data&&<>
   <h3>{t('nutrition.effective')}</h3><NutritionSummary value={data.effective} details/>
   <details><summary>{t('nutrition.mela')}</summary><NutritionSummary value={data.mela} details/></details>
   <details><summary>{t('nutrition.calculated')}</summary><NutritionSummary value={data.calculated} details/>{metrics.map(metric=>{const value=data.calculated.coverage?.[metric];return value&&<p key={metric}>{t('nutrition.coverage',{metric:t(`nutrition.${metric}`),known:value.known_inputs,total:t('nutrition.inputCount',{count:value.total_inputs})})}</p>;})}</details>
   {data.conflicts.map((conflict,index)=><p className="notice" key={index}>{conflict.metric&&<strong>{t(`nutrition.${conflict.metric}`)}: </strong>}{errorText(conflict)}</p>)}
   <form onSubmit={saveSources}><fieldset><legend>{t('nutrition.sources')}</legend>{metrics.map(metric=><label key={metric}>{t(`nutrition.${metric}`)}<select aria-label={t(`nutrition.${metric}`)} value={choices[metric]??''} onChange={event=>setChoices(previous=>{const next={...previous};if(event.target.value)next[metric]=event.target.value as 'mela'|'calculated';else delete next[metric];return next;})}><option value="">{t('nutrition.automatic')}</option><option value="mela" disabled={!data.mela.metric_sources?.[metric]?.verified}>{t('nutrition.chooseMela')}</option><option value="calculated" disabled={!data.calculated.metric_sources?.[metric]?.verified}>{t('nutrition.chooseCalculated')}</option></select></label>)}</fieldset>
    {(['high_carbohydrate','guilty_pleasure'] as const).map(tag=><label key={tag} className="checkbox-row"><input type="checkbox" checked={tags.includes(tag)} onChange={event=>setTags(previous=>event.target.checked?[...previous,tag]:previous.filter(value=>value!==tag))}/>{t(`nutrition.manual.${tag}`)}</label>)}<button disabled={busy}>{t('nutrition.saveSources')}</button>
   </form>
   <h3>{t('nutrition.inputs')}</h3>{data.ingredients.map(line=><IngredientMapping key={line.id+':'+line.revision} line={line} household={household} csrf={csrf} onSaved={saved}/>)}
   {!!data.attribution.length&&<details><summary>{t('nutrition.attribution')}</summary>{data.attribution.map(source=><div key={source.id}><p>{source.attribution}</p><p>{t('nutrition.blsModifications')}</p><a href={source.license_url} target="_blank" rel="noopener noreferrer">CC BY 4.0</a></div>)}</details>}
   {settings&&<details><summary>{t('nutrition.settings')}</summary><NutritionSettings key={settings.revision} value={settings} busy={busy} onSave={body=>action(async()=>{const result=await apiRequest<Settings>(prefix+'/nutrition-settings',{method:'PATCH',body:JSON.stringify(body)},csrf);if(alive.current)setSettings(result);const updated=await apiRequest<Result>(prefix+'/recipes/'+recipeId+'/nutrition');saved(updated);})}/></details>}
  </>}
 </details>;
}
