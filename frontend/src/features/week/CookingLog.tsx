import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {formatTimestamp} from '../../i18n/format';
import {localFood,type CookedBody} from '../../offline/actions';
import {NeedsConnection} from '../../offline/OfflineStatus';
import {projectLots} from '../../offline/projection';
import {useActions,useOperationId} from '../../offline/useActions';
import {useSession} from '../account/SessionContext';
import {Amount,ErrorBox,Form,useAction,useRead,type Lot} from '../shopping/common';
import {QuantityField} from '../shopping/QuantityField';
import {TimestampField} from '../shopping/TimestampField';
import {currentMinute,isFrozen,latest,mealPortions,resumedDeadline,suggestedPortions} from './cookingDefaults';

type Meal=components['schemas']['MealView'];
type Batch=components['schemas']['ProductionSummary'];
export type Food=components['schemas']['FinishedView'];
export type Outcome=components['schemas']['OutcomeView'];
type Inputs=components['schemas']['CookingInputsView'];
type Policy=''|'exclusive'|'not_required';
type Row={lotId:string;quantity:string|null;valid:boolean};
type Access={root:string;csrf:string;onChanged:()=>void};

const reasons=['STORAGE_UNCONFIRMED','DEADLINE_UNKNOWN','INPUT_DEADLINE_EXTENSION','INPUT_NOT_AVAILABLE','INPUT_NOT_THAWED','CONSUMPTION','PREPARATION','DEADLINE_EXTENSION','FREEZING','THAWING'] as const;
function ActualError({error}:{error:unknown}){
 const {t}=useI18n();if(error===null)return null;
 const listed=error instanceof ApiError?[...new Set(error.reasons.map(value=>reasons.find(reason=>reason===value)??'OTHER' as const))]:[];
 return <div role="alert"><p>{errorText(error)}</p>{!!listed.length&&<ul>{listed.map(reason=><li key={reason}>{t(`cooking.reason.${reason}`)}</li>)}</ul>}</div>;
}

function useOperation(){
 const id=useOperationId();return <T extends object>(body:T)=>JSON.stringify({client_operation_id:id(body),...body});
}
function useActual(onChanged:()=>void,onConflict?:()=>void){
 const action=useAction();
 return {...action,submit:(work:()=>Promise<unknown>,done?:()=>void)=>void action.run(async()=>{
  try{return await work();}catch(reason){if(reason instanceof ApiError&&reason.status===409){onConflict?.();onChanged();}throw reason;}
 },()=>{done?.();onChanged();})};
}
function useTimezone(){const {me,selected}=useSession();return me!.households.find(value=>value.id===selected)!.timezone;}

function CookedForm({root,onChanged,plan,batch,title,onClose}:Omit<Access,'csrf'>&{plan:string;batch:Batch;title:string;onClose:()=>void}){
 const {t,language}=useI18n();const timezone=useTimezone();const [version,setVersion]=useState(0);
 const action=useActual(onChanged,()=>setVersion(value=>value+1));const operation=useOperationId();const {rows:saved,record}=useActions();
 const stock=useRead<Lot[]>(root+'/lots',version);const lots={...stock,data:stock.data&&projectLots(stock.data,saved)};const suggestion=useRead<Inputs>(root+'/productions/'+batch.id+'/cooking-inputs');
 const [rows,setRows]=useState<Row[]|null>(null);const [made,setMade]=useState<{value:string|null;valid:boolean}|null>(null);
 const [start]=useState(currentMinute);const [finished,setFinished]=useState<string|null>(start);
 const [policy,setPolicy]=useState<Policy>('');const [useBy,setUseBy]=useState<string|null>(null);const [useByValid,setUseByValid]=useState(false);
 const [source,setSource]=useState(()=>t('cooking.ownAssessment'));const [stored,setStored]=useState(false);const [setAside,setSetAside]=useState(false);const [withoutStock,setWithoutStock]=useState(false);
 useEffect(()=>{if(!suggestion.data||rows)return;
  setRows(suggestion.data.inputs.map(value=>({lotId:value.lot_id,quantity:value.quantity,valid:true})));setMade({value:suggestion.data.servings,valid:true});
 },[suggestion.data]);
 const known=new Map((lots.data??[]).map(lot=>[lot.id,lot]));
 const unused=(lots.data??[]).filter(lot=>lot.status==='available'&&Number(lot.quantity)>0&&!rows?.some(row=>row.lotId===lot.id));
 const deadline=(rows??[]).map(row=>known.get(row.lotId)?.use_by).filter(value=>!!value).sort((a,b)=>Date.parse(a!)-Date.parse(b!))[0];
 const nothing=made?.valid&&made.value!==null&&Number(made.value)===0;
 function update(lotId:string,changes:Partial<Row>){setRows(previous=>previous!.map(row=>row.lotId===lotId?{...row,...changes}:row));}
 function save(){action.submit(async()=>{
  if(!rows||(!rows.length&&!withoutStock))throw new ApiError(422,'COOKING_INPUTS_REQUIRED');
  if(!made?.valid||made.value===null||rows.some(row=>!row.valid||!row.quantity||Number(row.quantity)===0||!known.has(row.lotId)))throw new ApiError(422,'INVALID_QUANTITY');
  const open=nothing||setAside;
  if(!finished||(!open&&policy==='exclusive'&&(!useBy||!useByValid)))throw new ApiError(422,'INVALID_LOCAL_TIME');
  const body:CookedBody={production_id:batch.id,expected_revision:batch.revision,prepared_at:finished,completed_at:finished,actual_quantity:made.value,unit:'count',
   inputs:rows.map(row=>({lot_id:row.lotId,expected_revision:known.get(row.lotId)!.revision,quantity:row.quantity!})),inputs_unrecorded:!rows.length,
   status:setAside&&!nothing?'quarantined':'available',
   output:{prepared_at:finished,available_at:finished,thawing_confirmed:false,location:'',deadline_policy:'unknown',rule_source:'',storage_confirmed:false,...(open?{}:{deadline_policy:policy as Exclude<Policy,''>,use_by:policy==='exclusive'?useBy:null,rule_source:source,storage_confirmed:stored})},
   storage:open?null:{since:finished,quantity_mode:'fixed',not_required_confirmed:true,reviewed:true,rule_source:source}};
  const id=operation(body);return record({kind:'cooked',id,label:title,plan,body,touches:['production:'+batch.id,'food:'+localFood(id),...rows.map(row=>'lot:'+row.lotId)]});
 },onClose);}
 const failure=suggestion.error??lots.error;
 return <Form label={t('cooking.cookedNamed',{title})} onSubmit={save}>
  {failure!==null&&<ErrorBox error={failure}/>}
  {(!rows||!lots.data)&&failure===null&&<p role="status">{t('shopping.loading')}</p>}
  {rows&&lots.data&&<>
   <fieldset><legend>{t('cooking.used')}</legend><p className="muted">{t('cooking.usedHint')}</p>
    {!rows.length&&<><p className="notice">{t(unused.length?'cooking.noSuggestion':'cooking.noStock')}</p>
     <label className="checkbox-row"><input type="checkbox" checked={withoutStock} required onChange={event=>setWithoutStock(event.target.checked)}/>{t('cooking.withoutStock')}</label><p className="muted">{t('cooking.withoutStockHint')}</p></>}
    {rows.map(row=>{const lot=known.get(row.lotId);return <div key={row.lotId} className="cooking-input">
     <QuantityField label={t('cooking.usedOf',{item:lot?.label??t('values.unknown'),unit:!lot||lot.unit==='count'?t('nutrition.unit.count'):lot.unit})} initial={row.quantity} positive required onChange={(quantity,valid)=>update(row.lotId,{quantity,valid})}/>
     {lot&&<p className="muted">{t('cooking.inStock')} <Amount value={lot.quantity} unit={lot.unit}/>{lot.use_by&&<> · {t('cooking.useByAt',{at:formatTimestamp(lot.use_by,timezone,language)})}</>}</p>}
     {lot&&(!lot.storage_confirmed||lot.deadline_policy==='unknown')&&<p className="notice">{t('cooking.unreviewedLot')}</p>}
     <button type="button" className="secondary" onClick={()=>setRows(previous=>previous!.filter(value=>value.lotId!==row.lotId))}>{t('cooking.removeInput',{item:lot?.label??t('values.unknown')})}</button>
    </div>;})}
    {!!suggestion.data?.missing.length&&<div className="notice"><p>{t('cooking.missing')}</p><ul>{suggestion.data.missing.map(value=><li key={value.source_id}>{value.raw_line}{value.quantity!==null&&value.unit!==null&&<> · {t('cooking.short')} <Amount value={value.quantity} unit={value.unit}/></>}</li>)}</ul></div>}
    {!!unused.length&&<label>{t('cooking.addInput')}<select aria-label={t('cooking.addInput')} value="" onChange={event=>{const lotId=event.target.value;if(lotId)setRows(previous=>[...previous!,{lotId,quantity:null,valid:false}]);}}><option value="">{t('cooking.chooseInput')}</option>{unused.map(lot=><option key={lot.id} value={lot.id}>{lot.label} · {lot.quantity} {lot.unit==='count'?t('nutrition.unit.count'):lot.unit}</option>)}</select></label>}
   </fieldset>
   <QuantityField label={t('cooking.made')} initial={made!.value} required onChange={(value,valid)=>setMade({value,valid})}/>
   <TimestampField label={t('cooking.finishedAt')} initial={start} required onChange={value=>setFinished(value)}/>
   {nothing?<p className="notice">{t('cooking.nothingMade')}</p>:<>
    <label className="checkbox-row"><input type="checkbox" checked={setAside} onChange={event=>setSetAside(event.target.checked)}/>{t('cooking.setAside')}</label>
    {setAside?<p className="muted">{t('cooking.setAsideHint')}</p>:<>
     <label>{t('cooking.deadline')}<select aria-label={t('cooking.deadline')} value={policy} required onChange={event=>setPolicy(event.target.value as Policy)}><option value="">{t('cooking.deadlineChoose')}</option><option value="exclusive">{t('cooking.deadlineDate')}</option><option value="not_required">{t('cooking.deadlineNone')}</option></select></label>
     {deadline&&<p className="notice">{t('cooking.inputDeadline',{at:formatTimestamp(deadline,timezone,language)})}</p>}
     {policy==='exclusive'&&<TimestampField label={t('cooking.useBy')} initial={useBy} required onChange={(value,valid)=>{setUseBy(value);setUseByValid(valid);}}/>}
     <label>{t('cooking.source')}<input value={source} required maxLength={1000} onChange={event=>setSource(event.target.value)}/></label>
     <label className="checkbox-row"><input type="checkbox" checked={stored} required onChange={event=>setStored(event.target.checked)}/>{t('cooking.stored')}</label>
    </>}
   </>}
   <ActualError error={action.error}/>
   <div className="meal-controls"><button disabled={action.busy}>{t('cooking.saveCooked')}</button><button type="button" className="secondary" disabled={action.busy} onClick={onClose}>{t('week.cancel')}</button></div>
  </>}
 </Form>;
}

function EatenForm({onChanged,plan,meal,foods,outcome,onClose}:Pick<Access,'onChanged'>&{plan:string;meal:Meal;foods:Food[];outcome:Outcome;onClose:()=>void}){
 const {t,language}=useI18n();const timezone=useTimezone();const action=useActual(onChanged);const operation=useOperationId();const {record}=useActions();
 const [foodId,setFoodId]=useState(foods[0].id);const food=foods.find(value=>value.id===foodId)??foods[0];
 const planned=mealPortions(meal);const [quantity,setQuantity]=useState<{value:string|null;valid:boolean}>({value:suggestedPortions(planned,food.quantity),valid:true});
 const [start]=useState(currentMinute);const [at,setAt]=useState<string|null>(start);const [close,setClose]=useState(true);
 return <Form label={t('cooking.eatenNamed',{title:meal.title})} onSubmit={()=>action.submit(async()=>{
  if(!quantity.valid||!quantity.value)throw new ApiError(422,'INVALID_QUANTITY');if(!at)throw new ApiError(422,'INVALID_LOCAL_TIME');
  const body={food_id:food.id,expected_revision:food.revision,expected_outcome_revision:outcome.revision,quantity:quantity.value,at,close_meal:close};
  return record({kind:'eaten',id:operation(body),label:meal.title,plan,event:meal.event_id,body,touches:['event:'+meal.event_id,'food:'+food.id]});
 },onClose)}>
  {foods.length>1&&<label>{t('cooking.chooseFood')}<select aria-label={t('cooking.chooseFood')} value={food.id} onChange={event=>setFoodId(event.target.value)}>{foods.map(value=><option key={value.id} value={value.id}>{formatTimestamp(value.history.prepared_at,timezone,language)} · {t('servings',{count:Number(value.quantity)})}</option>)}</select></label>}
  <QuantityField label={t('cooking.portionsEaten')} initial={quantity.value} positive required onChange={(value,valid)=>setQuantity({value,valid})}/>
  <p className="muted">{t('cooking.left',{servings:t('servings',{count:Number(food.quantity)})})}</p>
  <TimestampField label={t('cooking.eatenAt')} initial={start} required onChange={value=>setAt(value)}/>
  <label className="checkbox-row"><input type="checkbox" checked={close} onChange={event=>setClose(event.target.checked)}/>{t('cooking.mealFinished')}</label>
  <ActualError error={action.error}/>
  <div className="meal-controls"><button disabled={action.busy}>{t('cooking.saveEaten')}</button><button type="button" className="secondary" disabled={action.busy} onClick={onClose}>{t('week.cancel')}</button></div>
 </Form>;
}

export function MealLog({root,onChanged,plan,meal,batch,foods,outcome,expanded}:Omit<Access,'csrf'>&{plan:string;expanded:boolean;meal:Meal;batch:Batch|undefined;foods:Food[];outcome:Outcome}){
 const {t}=useI18n();const [open,setOpen]=useState<'cooked'|'eaten'|null>(null);const action=useActual(onChanged);const operation=useOperationId();const {rows:saved,record}=useActions();
 // Joins the line it belongs to, so it can come and go without changing the height.
 const waiting=saved.some(action=>action.status!=='conflict'&&['event:'+meal.event_id,'production:'+meal.production_id].some(key=>action.touches.includes(key)));
 const now=Date.now();const ready=foods.filter(food=>food.production_id===meal.production_id&&food.status==='available'&&Number(food.quantity)>0&&!isFrozen(food.history)&&(!food.history.use_by||Date.parse(food.history.use_by)>now));
 const frozen=foods.some(food=>food.production_id===meal.production_id&&food.status==='available'&&Number(food.quantity)>0&&isFrozen(food.history));
 const thaw=frozen&&!outcome.closed&&ready.reduce((sum,food)=>sum+Number(food.quantity),0)+Number(outcome.consumed_quantity)<Number(mealPortions(meal));
 const note=waiting&&<span className="muted"> · {t('offline.pending')}</span>;
 const cooked=batch?.actual_portions??null;const eaten=Number(outcome.consumed_quantity);
 function setClosed(closed:boolean){const body={expected_revision:outcome.revision,closed};action.submit(()=>record({kind:'outcome',id:operation(body),label:meal.title,plan,event:meal.event_id,body,touches:['event:'+meal.event_id]}));}
 return <div className="meal-log" role="group" aria-label={t('cooking.logNamed',{title:meal.title})}>
  <p hidden={!expanded&&cooked===null}>{cooked===null?t('cooking.notCooked'):t('cooking.cooked',{servings:t('servings',{count:Number(cooked)})})}{!eaten&&!outcome.closed&&note}</p>
  {eaten>0?<p>{t(outcome.closed?'cooking.eaten':'cooking.eatenOpen',{servings:t('servings',{count:eaten})})}{note}</p>:outcome.closed&&<p>{t('cooking.skipped')}{note}</p>}
  {thaw&&<p className="notice">{t('cooking.thawReminder')}</p>}
  <ActualError error={action.error}/>
  <div hidden={!expanded}>
  {open==='cooked'&&batch?<CookedForm root={root} onChanged={onChanged} plan={plan} batch={batch} title={meal.title} onClose={()=>setOpen(null)}/>:
   open==='eaten'&&ready.length&&!outcome.closed?<EatenForm onChanged={onChanged} plan={plan} meal={meal} foods={ready} outcome={outcome} onClose={()=>setOpen(null)}/>:
   <div className="meal-controls">
    {batch&&!outcome.closed&&<button className={cooked===null?undefined:'secondary'} onClick={()=>setOpen('cooked')}>{t(cooked===null?'cooking.recordCooked':'cooking.recordAnother')}</button>}
    {!!ready.length&&!outcome.closed&&<button onClick={()=>setOpen('eaten')}>{t('cooking.recordEaten')}</button>}
    {outcome.closed?<button className="secondary" disabled={action.busy} onClick={()=>setClosed(false)}>{t('cooking.reopen')}</button>:
     <button className="secondary" disabled={action.busy} onClick={()=>setClosed(true)}>{t(eaten>0?'cooking.finish':'cooking.skip')}</button>}
   </div>}
  </div>
 </div>;
}

type Change='discard'|'freeze'|'thaw'|'move'|'quarantine'|'release';
function changesFor(food:Food):Change[]{
 const storage:Change[]=isFrozen(food.history)?['thaw']:food.history.frozen_at?[]:['freeze'];
 return ['discard',...storage,'move',food.status==='available'?'quarantine':'release'];
}
function LeftoverForm({root,csrf,onChanged,food,title}:Access&{food:Food;title:string}){
 const {t}=useI18n();const action=useActual(onChanged);const operation=useOperation();const history=food.history;
 const [kind,setKind]=useState<Change>('discard');const [quantity,setQuantity]=useState<{value:string|null;valid:boolean}>({value:food.quantity,valid:true});const [reason,setReason]=useState('');
 const [start]=useState(currentMinute);const [at,setAt]=useState<string|null>(start);const [place,setPlace]=useState(history.location??'');const [confirmed,setConfirmed]=useState(false);
 const [thawedAt,setThawedAt]=useState(start);const [useBy,setUseBy]=useState<{value:string|null;valid:boolean}>({value:null,valid:false});
 const changesStorage=kind==='freeze'||kind==='thaw'||kind==='move';
 function choose(next:Change){setKind(next);setAt(start);setThawedAt(start);setConfirmed(false);setUseBy({value:null,valid:false});}
 function changed(){
  if(kind==='move')return {...history,location:place};
  if(!at||(kind==='thaw'&&history.use_by&&(!useBy.value||!useBy.valid)))throw new ApiError(422,'INVALID_LOCAL_TIME');
  if(kind==='thaw')return {...history,location:place,thawed_at:at,available_at:latest(history.available_at,at),thawing_confirmed:true,use_by:history.use_by?useBy.value:null};
  const cooled=history.cooled_at??at;return {...history,location:place,cooled_at:cooled,frozen_at:at,available_at:latest(history.available_at,cooled),freezing_suitable:true};
 }
 return <Form label={t('cooking.changeNamed',{title})} onSubmit={()=>action.submit(async()=>{
  if(kind==='discard'&&(!quantity.valid||!quantity.value))throw new ApiError(422,'INVALID_QUANTITY');
  const body=changesStorage?{action:'storage',reason:t(`cooking.${kind}`),history:changed()}:{action:kind,reason,...(kind==='discard'?{quantity:quantity.value}:{})};
  return apiRequest(root+'/cooking/finished-food/'+food.id,{method:'PUT',body:operation({expected_revision:food.revision,...body})},csrf);
 })}>
  <label>{t('cooking.action')}<select aria-label={t('cooking.action')} value={kind} onChange={event=>choose(event.target.value as Change)}>{changesFor(food).map(value=><option key={value} value={value}>{t(`cooking.${value}`)}</option>)}</select></label>
  {kind==='discard'&&<QuantityField label={t('cooking.discardPortions')} initial={quantity.value} positive required onChange={(value,valid)=>setQuantity({value,valid})}/>}
  {(kind==='freeze'||kind==='thaw')&&<TimestampField key={kind} label={t(kind==='freeze'?'cooking.frozenAt':'cooking.thawedAt')} initial={start} required onChange={value=>{setAt(value);if(value)setThawedAt(value);}}/>}
  {kind==='freeze'&&history.use_by&&<p className="muted">{t('cooking.freezeHint')}</p>}
  {kind==='thaw'&&history.use_by&&history.frozen_at&&<><TimestampField key={'use-by:'+thawedAt} label={t('cooking.useBy')} initial={resumedDeadline(history.use_by,history.frozen_at,thawedAt)} required onChange={(value,valid)=>setUseBy({value,valid})}/><p className="muted">{t('cooking.thawHint')}</p></>}
  {changesStorage&&<label>{t('cooking.place')}<input value={place} required={kind==='move'} maxLength={300} onChange={event=>setPlace(event.target.value)}/></label>}
  {(kind==='freeze'||kind==='thaw')&&<label className="checkbox-row"><input type="checkbox" checked={confirmed} required onChange={event=>setConfirmed(event.target.checked)}/>{t(kind==='freeze'?'cooking.freezeConfirm':'cooking.thawConfirm')}</label>}
  {!changesStorage&&<label>{t('cooking.why')}<input value={reason} required maxLength={1000} onChange={event=>setReason(event.target.value)}/></label>}
  <ActualError error={action.error}/><button disabled={action.busy}>{t('shopping.save')}</button>
 </Form>;
}

function pastDeadline(food:Food){
 return !isFrozen(food.history)&&!!food.history.use_by&&Date.parse(food.history.use_by)<=Date.now();
}

export function LeftoverWarnings({foods,batches}:{foods:Food[];batches:Batch[]}){
 const {t,language}=useI18n();const timezone=useTimezone();
 const unsafe=foods.filter(food=>Number(food.quantity)>0&&(food.status==='quarantined'||(food.status==='available'&&pastDeadline(food))));
 if(!unsafe.length)return null;
 return <div className="notice leftover-warnings" role="status">
  {unsafe.map(food=><p key={food.id}>
   <strong>{batches.find(batch=>batch.id===food.production_id)?.title??t('values.unknown')}</strong>
   {pastDeadline(food)&&<> · {t('cooking.expired',{at:formatTimestamp(food.history.use_by!,timezone,language)})}</>}
   {food.status==='quarantined'&&<> · {t('cooking.quarantined')}</>}
  </p>)}
  <button className="secondary" onClick={()=>document.getElementById('leftovers-title')?.focus()}>{t('cooking.leftovers')}</button>
 </div>;
}

export function Leftovers({root,csrf,onChanged,foods,batches}:Access&{foods:Food[];batches:Batch[]}){
 const {t,language}=useI18n();const timezone=useTimezone();
 const left=foods.filter(food=>Number(food.quantity)>0&&(food.status==='available'||food.status==='quarantined'))
  .sort((a,b)=>Number(isFrozen(a.history))-Number(isFrozen(b.history))||(a.history.use_by?Date.parse(a.history.use_by):Infinity)-(b.history.use_by?Date.parse(b.history.use_by):Infinity)||Date.parse(a.history.prepared_at)-Date.parse(b.history.prepared_at));
 if(!left.length)return null;
 return <section className="leftovers" aria-labelledby="leftovers-title"><h3 id="leftovers-title" tabIndex={-1}>{t('cooking.leftovers')}</h3><p className="muted">{t('cooking.leftoversHint')}</p>
  {left.map(food=>{const title=batches.find(batch=>batch.id===food.production_id)?.title??t('values.unknown');const frozen=isFrozen(food.history);const expired=pastDeadline(food);
   return <article key={food.id} className="leftover"><h4>{title}</h4><p>{t('cooking.left',{servings:t('servings',{count:Number(food.quantity)})})}</p>
    <p className="muted">{t('cooking.preparedAt',{at:formatTimestamp(food.history.prepared_at,timezone,language)})}</p>
    {food.history.location&&<p className="muted">{t('cooking.storedAt',{place:food.history.location})}</p>}
    {frozen?<><p>{t('cooking.frozenSince',{at:formatTimestamp(food.history.frozen_at!,timezone,language)})}</p><p className="muted">{t(food.history.use_by?'cooking.frozenPaused':'cooking.frozenHint')}</p></>:food.history.use_by?<p className={expired?'notice':undefined}>{t(expired?'cooking.expired':'cooking.useByAt',{at:formatTimestamp(food.history.use_by,timezone,language)})}</p>:food.status==='available'&&<p>{t('cooking.noDeadline')}</p>}
    {food.status==='quarantined'&&<p className="notice">{t('cooking.quarantined')}</p>}
    {!food.id.startsWith(localFood(''))&&<details><summary>{t('cooking.change',{title})}</summary><NeedsConnection><LeftoverForm key={food.revision} root={root} csrf={csrf} onChanged={onChanged} food={food} title={title}/></NeedsConnection></details>}
   </article>;})}
 </section>;
}
