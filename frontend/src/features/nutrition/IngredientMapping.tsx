import {useEffect,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {apiRequest,ApiError} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {formatExactDecimal,withUnit} from '../../i18n/format';
import {DecimalField} from './DecimalField';

type Line=components['schemas']['IngredientLineView'];type Result=components['schemas']['RecipeNutrition'];type Food=components['schemas']['FoodView'];type Ingredient=components['schemas']['IngredientView'];type Search=components['schemas']['FoodSearch'];type Patch=components['schemas']['MappingPatch'];
const metrics=['kcal','protein_g','fibre_g','carbs_g','fat_g'] as const;
const states=['unknown','raw','cooked','dry','drained','as_sold','frozen'] as const;
export function IngredientMapping({line,household,csrf,onSaved}:{line:Line;household:string;csrf:string;onSaved:(value:Result)=>void}){
 const {t,language}=useI18n();const [mode,setMode]=useState<'bls'|'custom'|'existing'>(line.profile_source==='bls'?'bls':line.profile_id?'custom':'bls');
 const [query,setQuery]=useState('');const [foods,setFoods]=useState<Food[]>([]);const [cursor,setCursor]=useState<string|null>(null);const [food,setFood]=useState<Food|null>(null);
 const [ingredients,setIngredients]=useState<Ingredient[]>(line.candidates);const [ingredientId,setIngredientId]=useState('');
 const [state,setState]=useState<Patch['state']>(line.state as Patch['state']);const [confirmed,setConfirmed]=useState(line.confirmed);
 const [name,setName]=useState(line.ingredient_name??'');const [sourceLabel,setSourceLabel]=useState(line.source_label??'');const [kind,setKind]=useState<'label'|'custom'>(line.profile_source==='label'?'label':'custom');
 const [values,setValues]=useState<Record<string,string|null>>({...line.profile_values,basis_g:line.profile_basis_g??'100',edible_g:line.edible_g??line.suggested_edible_g,purchase_qty:line.purchase_qty});
 const [invalid,setInvalid]=useState<Record<string,boolean>>({});const [unit,setUnit]=useState(line.purchase_unit??'g');
 const [busy,setBusy]=useState(false);const busyRef=useRef(false);const alive=useRef(true);const [error,setError]=useState<unknown>(null);
 useEffect(()=>{alive.current=true;const controller=new AbortController();if(line.food_entry_id)apiRequest<Food>(`/households/${household}/foods/${line.food_entry_id}`,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setFood(value);},reason=>{if(!controller.signal.aborted)setError(reason);});return()=>{alive.current=false;controller.abort();};},[]);
 function field(key:string,value:string|null,valid:boolean){setConfirmed(false);setValues(previous=>({...previous,[key]:value}));setInvalid(previous=>({...previous,[key]:!valid}));}
 async function search(more=false){
  if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);
  try{
   if(mode==='existing'){
    const result=await apiRequest<Ingredient[]>(`/households/${household}/ingredients?q=${encodeURIComponent(query)}`);if(alive.current)setIngredients(result);
   }else{
    const result=await apiRequest<Search>(`/households/${household}/foods?q=${encodeURIComponent(query)}${more&&cursor?'&cursor='+encodeURIComponent(cursor):''}`);
    if(alive.current){setFoods(previous=>more?[...previous,...result.items]:result.items);setCursor(result.next_cursor);}
   }
  }catch(reason){if(alive.current)setError(reason);}finally{busyRef.current=false;if(alive.current)setBusy(false);}
 }
 async function save(event:FormEvent){
  event.preventDefault();if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);
  try{
   if(Object.values(invalid).some(Boolean))throw new ApiError(422,'INVALID_NUTRIENT');
   if((mode==='bls'&&!food)||(mode==='existing'&&!ingredientId))throw new ApiError(422,'NUTRITION_SOURCE_UNAVAILABLE');
   if(confirmed&&(state==='unknown'||values.edible_g===null))throw new ApiError(422,'INGREDIENT_CONFIRMATION_REQUIRED');
   const body:Patch={expected_revision:line.revision,state,confirmed,edible_g:values.edible_g,purchase_qty:values.purchase_qty,purchase_unit:values.purchase_qty===null?null:unit,
    ...(mode==='bls'?{food_entry_id:food!.id}:mode==='existing'?{ingredient_id:ingredientId}:{custom_profile:{name,source:kind,source_label:sourceLabel,basis_g:values.basis_g!,...Object.fromEntries(metrics.map(metric=>[metric,values[metric]]))}})};
   const result=await apiRequest<Result>(`/households/${household}/recipe-ingredients/${line.id}`,{method:'PUT',body:JSON.stringify(body)},csrf);
   if(alive.current)onSaved(result);
  }catch(reason){if(alive.current)setError(reason);}finally{busyRef.current=false;if(alive.current)setBusy(false);}
 }
 return <details className="ingredient-mapping"><summary>{t('nutrition.editLine',{line:line.raw_line})} · {t(line.profile_source==='estimate'?'nutrition.estimate':line.confirmed?'nutrition.confirmed':'nutrition.unconfirmed')}</summary>
  <form onSubmit={save} onInvalid={event=>{const target=event.target as HTMLInputElement;if(target.validity.valueMissing)target.setCustomValidity(t('validation.required'));}} onInput={event=>(event.target as HTMLInputElement).setCustomValidity('')}>
   {error!==null&&<p role="alert">{errorText(error)}</p>}
   <label>{t('nutrition.mode')}<select aria-label={t('nutrition.mode')} value={mode} onChange={event=>{setMode(event.target.value as typeof mode);setConfirmed(false);}}><option value="bls">{t('nutrition.blsMode')}</option><option value="existing">{t('nutrition.existingMode')}</option><option value="custom">{t('nutrition.customMode')}</option></select></label>
   {mode!=='custom'&&<><label>{t('nutrition.search')}<input value={query} onChange={event=>{setQuery(event.target.value);setCursor(null);}} maxLength={200} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();void search();}}}/></label><p className="muted">{t('nutrition.searchHint')}</p><button type="button" className="secondary" disabled={busy} onClick={()=>void search()}>{t('nutrition.searchButton')}</button>
    {mode==='bls'?<><label>{t('nutrition.chooseFood')}<select aria-label={t('nutrition.chooseFood')} value={food?.id??''} onChange={event=>{setFood(foods.find(value=>value.id===event.target.value)??null);setConfirmed(false);}}><option value="">{t('nutrition.chooseFood')}</option>{food&&!foods.some(value=>value.id===food.id)&&<option value={food.id}>{language==='en'?food.name_en:food.name_de}</option>}{foods.map(value=><option key={value.id} value={value.id}>{language==='en'?value.name_en:value.name_de}</option>)}</select></label>{!foods.length&&!food&&<p>{t('nutrition.noFoods')}</p>}{cursor&&<button type="button" className="secondary" disabled={busy} onClick={()=>void search(true)}>{t('nutrition.moreFoods')}</button>}
     {food&&<div className="profile-preview"><p>{food.name_de} · {food.name_en}</p><p>{t('nutrition.sourceVersion',{version:food.dataset.version+' · '+food.dataset.release})}</p><dl>{metrics.map(metric=><div key={metric}><dt>{t(`nutrition.${metric}`)}</dt><dd>{food.values[metric]===null?t('values.unknown'):withUnit(formatExactDecimal(food.values[metric]!,language),metric==='kcal'?'kcal':'g')} / 100{'\u00a0'}g {food.provenance[metric]?.qualifier}</dd></div>)}</dl><p className="muted">{food.dataset.attribution}</p><a href={food.dataset.license_url} target="_blank" rel="noopener noreferrer">CC BY 4.0</a></div>}
    </>:<label>{t('nutrition.chooseIngredient')}<select aria-label={t('nutrition.chooseIngredient')} value={ingredientId} onChange={event=>{const value=ingredients.find(item=>item.id===event.target.value);setIngredientId(event.target.value);setConfirmed(false);if(value)setState(value.state as Patch['state']);}}><option value="">{t('nutrition.chooseIngredient')}</option>{ingredients.map(value=><option key={value.id} value={value.id}>{value.canonical_name} · {states.includes(value.state as typeof states[number])?t(`nutrition.state.${value.state as typeof states[number]}`):value.state} · {value.source_label}</option>)}</select></label>}
   </>}
   {mode==='custom'&&<><label>{t('nutrition.foodName')}<input value={name} onChange={event=>{setName(event.target.value);setConfirmed(false);}} required maxLength={300}/></label><label>{t('nutrition.sourceKind')}<select aria-label={t('nutrition.sourceKind')} value={kind} onChange={event=>{setKind(event.target.value as typeof kind);setConfirmed(false);}}><option value="custom">{t('nutrition.custom')}</option><option value="label">{t('nutrition.label')}</option></select></label><label>{t('nutrition.sourceLabel')}<input value={sourceLabel} onChange={event=>{setSourceLabel(event.target.value);setConfirmed(false);}} required maxLength={300}/></label>
    <DecimalField label={t('nutrition.basis')} initial={values.basis_g} places={4} positive required onChange={(value,valid)=>field('basis_g',value,valid)}/>
    <div className="nutrient-fields">{metrics.map(metric=><DecimalField key={metric} label={`${t(`nutrition.${metric}`)} (${metric==='kcal'?'kcal':'g'})`} initial={values[metric]} onChange={(value,valid)=>field(metric,value,valid)}/>)}</div>
   </>}
   <label>{t('nutrition.state')}<select aria-label={t('nutrition.state')} value={state} onChange={event=>{setState(event.target.value as Patch['state']);setConfirmed(false);}}>{states.map(value=><option key={value} value={value}>{t(`nutrition.state.${value}`)}</option>)}</select></label>
   <DecimalField label={t('nutrition.edible')} initial={values.edible_g} places={4} required={confirmed} onChange={(value,valid)=>field('edible_g',value,valid)}/>
   <DecimalField label={t('nutrition.purchase')} initial={values.purchase_qty} places={4} onChange={(value,valid)=>field('purchase_qty',value,valid)}/>
   <label>{t('nutrition.purchaseUnit')}<select aria-label={t('nutrition.purchaseUnit')} value={unit} onChange={event=>{setUnit(event.target.value);setConfirmed(false);}}><option value="g">g</option><option value="ml">ml</option><option value="count">{t('nutrition.unit.count')}</option></select></label>
   <label className="checkbox-row"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>{t('nutrition.confirmMapping')}</label><button disabled={busy}>{t('nutrition.saveMapping')}</button>
  </form>
 </details>;
}
