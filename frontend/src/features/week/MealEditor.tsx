import {useEffect,useId,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {formatDate} from '../../i18n/format';
import {PortionField} from './PortionField';
import {randomUUID} from '../../uuid';
import {leftoverFor} from './arrange';

type Member=components['schemas']['MemberResult'];
type Meal=components['schemas']['MealView'];
type Body=components['schemas']['MealInput'];
type Card=components['schemas']['RecipeCard'];
type Detail=components['schemas']['RecipeDetail'];
type Batch=components['schemas']['ProductionSummary'];
type DinerDraft={key:string;membership_id:string|null;guest_key:string|null;portions:string|null};
const slots=['breakfast','lunch','dinner','snack'] as const;
/** Meals in the order they are eaten; custom slots follow. */
export function slotOrder(value:string){const index=slots.findIndex(item=>item===value);return index<0?slots.length:index;}
export function slotKey(value:string){const slot=slots.find(item=>item===value);return slot?`week.slot.${slot}` as const:null;}

export function MealEditor({household,week,initialDay,members,recipes,batches,meals,initial,selfId,busy,onSave,onCancel,onMore,hasMore}:{
  household:string;week:string;initialDay:string;members:Member[];recipes:Card[];batches:Batch[];meals:Meal[];initial:Meal|null;selfId:string|null;busy:boolean;
  onSave:(body:Body)=>Promise<void>;onCancel:()=>void;onMore:()=>void;hasMore:boolean;
}){
  const {t,language}=useI18n();const id=useId();
  const [day,setDay]=useState(initial?.local_date??initialDay);const [slot,setSlot]=useState(initial?.slot??'dinner');
  const [mode,setMode]=useState<'recipe'|'existing'|'manual'>(initial?'existing':'recipe');
  const [recipe,setRecipe]=useState('');const [version,setVersion]=useState<string|null>(initial?.recipe_version_id??null);
  const [batch,setBatch]=useState(initial?.production_id??'');const [manual,setManual]=useState(initial?.manual_title??'');
  const [locked,setLocked]=useState(initial?.locked??false);const [sourceLoading,setSourceLoading]=useState(false);
  const [error,setError]=useState<unknown>(null);
  const [diners,setDiners]=useState<DinerDraft[]>(()=>initial?initial.diners.map((diner,index)=>({key:String(index),membership_id:diner.membership_id??null,guest_key:diner.guest_key??null,portions:diner.portions??'1'})):
    selfId?[{key:'self',membership_id:selfId,guest_key:null,portions:'1'}]:[]);
  // Lunch starts with what an earlier dinner leaves, until someone picks something else.
  const chosen=useRef(!!initial);
  useEffect(()=>{
    if(chosen.current)return;
    const source=slot==='lunch'?leftoverFor(day,meals):undefined;const known=source&&batches.find(value=>value.id===source.production_id);
    setMode(known?'existing':'recipe');setBatch(known?.id??'');
  },[slot,day]);
  const productionKey=useRef('meal-'+randomUUID());
  useEffect(()=>{
    if(mode!=='recipe'||!recipe){setSourceLoading(false);return;}
    const controller=new AbortController();setSourceLoading(true);setVersion(null);setError(null);
    apiRequest<Detail>(`/households/${household}/recipes/${recipe}`,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setVersion(value.recipe_version_id);},reason=>{if(!controller.signal.aborted)setError(reason);}).finally(()=>{if(!controller.signal.aborted)setSourceLoading(false);});
    return()=>controller.abort();
  },[mode,recipe,household]);
  function update(key:string,value:Partial<DinerDraft>){setDiners(previous=>previous.map(diner=>diner.key===key?{...diner,...value}:diner));}
  async function submit(event:FormEvent){
    event.preventDefault();setError(null);
    try{
      if(diners.some(diner=>diner.portions===null))throw new ApiError(422,'INVALID_PORTIONS');
      const existing=mode==='existing'?batches.find(item=>item.id===batch):null;
      if(mode==='existing'&&!existing)throw new ApiError(422,'INVALID_INPUT');
      const body:Body={...(initial?{id:initial.id}:{}),local_date:day,slot,locked,
        production_id:existing?.id??null,production_key:existing?null:productionKey.current,
        recipe_version_id:existing?existing.recipe_version_id:mode==='recipe'?version:null,
        manual_title:existing?existing.manual_title:mode==='manual'?manual:null,
        diners:diners.map(diner=>({membership_id:diner.membership_id,guest_key:diner.guest_key,portions:diner.portions!}))};
      await onSave(body);
    }catch(reason){setError(reason);}
  }
  const days=Array.from({length:7},(_,offset)=>{const date=new Date(week+'T12:00:00Z');date.setUTCDate(date.getUTCDate()+offset);return date.toISOString().slice(0,10);});
  return <section className="meal-editor" aria-labelledby={id+'-title'}><h3 id={id+'-title'}>{t(initial?'week.editMeal':'week.addMeal')}</h3>
    {error!==null && <p role="alert">{errorText(error)}</p>}
    <form onSubmit={submit} onInvalid={event=>{const target=event.target as HTMLInputElement;if(target.validity.valueMissing)target.setCustomValidity(t('validation.required'));}} onInput={event=>(event.target as HTMLInputElement).setCustomValidity('')}>
      <label htmlFor={id+'-day'}>{t('week.date')}</label><select id={id+'-day'} value={day} onChange={event=>setDay(event.target.value)}>{days.map(date=><option key={date} value={date}>{formatDate(date,language)}</option>)}</select>
      <label htmlFor={id+'-slot'}>{t('week.slot')}</label><select id={id+'-slot'} value={slotKey(slot)?slot:'custom'} onChange={event=>setSlot(event.target.value==='custom'?'':event.target.value)}>{slots.map(value=><option key={value} value={value}>{t(`week.slot.${value}`)}</option>)}<option value="custom">{t('week.customSlot')}</option></select>
      {!slotKey(slot)&&<label>{t('week.customSlotLabel')}<input value={slot} onChange={event=>setSlot(event.target.value)} required maxLength={80}/></label>}
      <label htmlFor={id+'-source'}>{t('week.source')}</label><select id={id+'-source'} value={mode} onChange={event=>{chosen.current=true;setMode(event.target.value as typeof mode);}}>
        <option value="recipe">{t('week.sourceRecipe')}</option><option value="existing">{t('week.sourceExisting')}</option><option value="manual">{t('week.sourceManual')}</option></select>
      {mode==='recipe'&&<><label htmlFor={id+'-recipe'}>{t('week.chooseRecipe')}</label><select id={id+'-recipe'} value={recipe} required onChange={event=>{chosen.current=true;setRecipe(event.target.value);}}><option value="">{t('week.chooseRecipe')}</option>{recipes.map(value=><option key={value.id} value={value.id}>{value.title}</option>)}</select>{hasMore&&<button type="button" className="secondary" disabled={busy} onClick={onMore}>{t('week.moreRecipes')}</button>}</>}
      {mode==='existing'&&<><label htmlFor={id+'-batch'}>{t('week.chooseBatch')}</label><select id={id+'-batch'} value={batch} required onChange={event=>setBatch(event.target.value)}><option value="">{t('week.chooseBatch')}</option>{batches.map(value=><option key={value.id} value={value.id}>{value.remaining_portions!=null?t('week.batchOptionLeft',{date:formatDate(value.first_consumption,language),title:value.title,servings:t('servings',{count:Number(value.yield_portions)}),left:t('servings',{count:Number(value.remaining_portions)})}):t('week.batchOption',{date:formatDate(value.first_consumption,language),title:value.title,servings:t('servings',{count:Number(value.yield_portions)})})}</option>)}</select></>}
      {mode==='manual'&&<label>{t('week.manualTitle')}<input value={manual} onChange={event=>setManual(event.target.value)} required maxLength={300}/></label>}
      <fieldset><legend>{t('week.diners')}</legend>{members.map(member=><label key={member.membership_id}><input type="checkbox" checked={diners.some(diner=>diner.membership_id===member.membership_id)} onChange={event=>setDiners(previous=>event.target.checked?[...previous,{key:randomUUID(),membership_id:member.membership_id,guest_key:null,portions:'1'}]:previous.filter(diner=>diner.membership_id!==member.membership_id))}/>{t('week.includeMember',{login:member.login})}</label>)}</fieldset>
      <div className="diner-fields">{diners.map(diner=><div key={diner.key} className="diner-field">
        {diner.membership_id?<p>{members.find(member=>member.membership_id===diner.membership_id)?.login??t('week.formerMember')}</p>:<label>{t('week.guestName')}<input value={diner.guest_key??''} required maxLength={100} onChange={event=>update(diner.key,{guest_key:event.target.value})}/></label>}
        <PortionField initial={diner.portions??''} label={t('week.portionsFor',{name:diner.membership_id?members.find(member=>member.membership_id===diner.membership_id)?.login??t('week.formerMember'):diner.guest_key||t('week.guestName')})} onChange={value=>update(diner.key,{portions:value})}/>
        {!diner.membership_id&&<button type="button" className="secondary" onClick={()=>setDiners(previous=>previous.filter(value=>value.key!==diner.key))}>{t('week.removeGuest')}</button>}
      </div>)}</div>
      <button type="button" className="secondary" onClick={()=>setDiners(previous=>[...previous,{key:randomUUID(),membership_id:null,guest_key:'',portions:'1'}])}>{t('week.addGuest')}</button>
      <p className="muted">{t('week.noDiners')}</p><label className="checkbox-row"><input type="checkbox" checked={locked} onChange={event=>setLocked(event.target.checked)}/>{t('week.lockEditor')}</label>
      <button disabled={busy||sourceLoading||(mode==='recipe'&&!version)}>{t('week.saveMeal')}</button><button type="button" className="secondary" disabled={busy} onClick={onCancel}>{t('week.cancel')}</button>
    </form>
  </section>;
}
