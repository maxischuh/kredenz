import {useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {formatDate,formatTimestamp} from '../../i18n/format';
import {useSession} from '../account/SessionContext';
import {Amount,ErrorBox,Form,UnitPicker,amountText,useAction,type Component,type Lot,type PanelProps} from './common';
import {IngredientPicker} from './IngredientPicker';
import {QuantityField} from './QuantityField';
import {TimestampField} from './TimestampField';

type Body=components['schemas']['LotBody'];type Batch=components['schemas']['ProductionSummary'];
export type PurchaseOption={id:string;ingredientId:string;label:string;unit:string;quantity:string};
const historyFields=['prepared_at','opened_at','cooled_at','frozen_at','thawed_at'] as const;
const timeLabels={available_at:'availableAt',use_by:'useBy',best_before:'bestBefore',prepared_at:'preparedAt',opened_at:'openedAt',cooled_at:'cooledAt',frozen_at:'frozenAt',thawed_at:'thawedAt'} as const;
type TimeKey=keyof typeof timeLabels;

function LotForm({root,csrf,onSaved,initial,definitions,purchases,lotNumber}:{root:string;csrf:string;onSaved:()=>void;initial:Lot|null;definitions:Component[];purchases:PurchaseOption[];lotNumber?:number}){
 const {t,language}=useI18n();const action=useAction();const [kind,setKind]=useState(initial?.component_version_id?'component':'ingredient');
 const [ingredientId,setIngredientId]=useState(initial?.ingredient_id??'');const [componentId,setComponentId]=useState(initial?.component_version_id??'');
 const [quantity,setQuantity]=useState(initial?.quantity??null);const [invalidQty,setInvalidQty]=useState(false);const [unit,setUnit]=useState(initial?.unit??'g');
 const [location,setLocation]=useState(initial?.location??'');const [status,setStatus]=useState<Body['status']>(initial?.status??'available');
 const [policy,setPolicy]=useState<Body['deadline_policy']>(initial?.deadline_policy??'unknown');const [source,setSource]=useState(initial?.rule_source??'');const [confirmed,setConfirmed]=useState(initial?.storage_confirmed??false);
 const [purchaseId,setPurchaseId]=useState(initial?.shopping_item_id??'');const [note,setNote]=useState(initial?.provenance?.note??'');
 const [times,setTimes]=useState<Record<TimeKey,string|null>>(()=>Object.fromEntries(Object.keys(timeLabels).map(key=>[key,key==='available_at'?initial?.available_at??new Date().toISOString():initial?.[key as TimeKey]??null])) as Record<TimeKey,string|null>);
 const [invalidTimes,setInvalidTimes]=useState<Record<string,boolean>>({});
 function timeField(key:TimeKey,required=false){return <TimestampField key={key} label={t(`shopping.${timeLabels[key]}`)} initial={times[key]} required={required} onChange={(value,valid)=>{setTimes(previous=>({...previous,[key]:value}));setInvalidTimes(previous=>({...previous,[key]:!valid}));if(valid&&value!==times[key])setConfirmed(false);}}/>;}
 function save(){void action.run(async()=>{
  if(invalidQty||quantity===null)throw new ApiError(422,'INVALID_QUANTITY');
  if(Object.values(invalidTimes).some(Boolean)||!times.available_at||(policy==='exclusive'&&!times.use_by))throw new ApiError(422,'INVALID_LOCAL_TIME');
  const body:Body={ingredient_id:kind==='ingredient'?ingredientId||null:null,component_version_id:kind==='component'?componentId||null:null,
   shopping_item_id:purchaseId||null,quantity,unit,status,location,provenance:{...initial?.provenance,...(note?{note}:{})},
   ...times,available_at:times.available_at,use_by:policy==='exclusive'?times.use_by:null,deadline_policy:policy,rule_source:source,storage_confirmed:confirmed};
  return apiRequest<Lot>(root+'/lots'+(initial?'/'+initial.id:''),{method:initial?'PUT':'POST',body:JSON.stringify(initial?{...body,expected_revision:initial.revision}:body)},csrf);
 },onSaved);}
 return <Form label={initial?t('shopping.editLotNamed',{label:initial.label,number:lotNumber??1}):t('shopping.newLot')} onSubmit={save}><ErrorBox error={action.error}/>
  {initial?<p>{initial.label}</p>:<>
   <label>{t('shopping.stockKind')}<select aria-label={t('shopping.stockKind')} value={kind} onChange={event=>{setKind(event.target.value);setIngredientId('');setComponentId('');setPurchaseId('');setConfirmed(false);}}><option value="ingredient">{t('shopping.directIngredient')}</option><option value="component">{t('shopping.preparedComponent')}</option></select></label>
   {kind==='ingredient'?<IngredientPicker root={root} value={ingredientId} initialId={ingredientId} onChange={value=>{setIngredientId(value?.id??'');if(value)setUnit(value.default_unit);setPurchaseId('');setConfirmed(false);}}/>:
    <label>{t('shopping.chooseComponent')}<select aria-label={t('shopping.chooseComponent')} value={componentId} onChange={event=>{setComponentId(event.target.value);const value=definitions.find(item=>item.id===event.target.value);if(value)setUnit(value.unit);setConfirmed(false);}}><option value="">{t('shopping.chooseComponent')}</option>{definitions.map(value=><option key={value.id} value={value.id}>{value.name} · {value.preparation_variant} · {amountText(value.output_quantity,value.unit,language)}</option>)}</select></label>}
   {kind==='ingredient'&&purchases.length>0&&<><label>{t('shopping.stockSource')}<select aria-label={t('shopping.stockSource')} value={purchaseId} onChange={event=>{setPurchaseId(event.target.value);const value=purchases.find(item=>item.id===event.target.value);if(value){setIngredientId(value.ingredientId);setUnit(value.unit);}setConfirmed(false);}}><option value="">{t('shopping.externalStock')}</option>{purchases.map(value=><option key={value.id} value={value.id}>{value.label} · {amountText(value.quantity,value.unit,language)}</option>)}</select></label>{purchaseId&&<p>{t('shopping.transferHint')}</p>}</>}
  </>}
  <QuantityField label={t('shopping.quantity')} initial={quantity} required readOnly={!!initial?.shopping_item_id} onChange={(value,valid)=>{setQuantity(value);setInvalidQty(!valid);setConfirmed(false);}}/>
  <UnitPicker value={unit} disabled={!!initial} onChange={value=>{setUnit(value);setConfirmed(false);}}/>
  <label>{t('shopping.location')}<input value={location} onChange={event=>{setLocation(event.target.value);setConfirmed(false);}} maxLength={300}/></label>
  <label>{t('shopping.status')}<select aria-label={t('shopping.status')} value={status} onChange={event=>setStatus(event.target.value as Body['status'])}>{(['available','consumed','discarded','quarantined'] as const).map(value=><option key={value} value={value}>{t(`shopping.status.${value}`)}</option>)}</select></label>
  {timeField('available_at',true)}
  <label>{t('shopping.deadlinePolicy')}<select aria-label={t('shopping.deadlinePolicy')} value={policy} onChange={event=>{setPolicy(event.target.value as Body['deadline_policy']);setConfirmed(false);if(event.target.value!=='exclusive'){setTimes(previous=>({...previous,use_by:null}));setInvalidTimes(previous=>({...previous,use_by:false}));}}}>{(['unknown','exclusive','not_required'] as const).map(value=><option key={value} value={value}>{t(`shopping.deadline.${value}`)}</option>)}</select></label>
  {policy==='exclusive'&&timeField('use_by',true)}{timeField('best_before')}
  <details><summary>{t('shopping.history')}</summary>{historyFields.map(key=>timeField(key))}</details>
  <label>{t('shopping.ruleSource')}<input value={source} onChange={event=>{setSource(event.target.value);setConfirmed(false);}} required={confirmed} maxLength={1000}/></label>
  <label>{t('shopping.stockNote')}<textarea value={note} onChange={event=>setNote(event.target.value)} maxLength={3000}/></label>
  <label className="checkbox-row"><input type="checkbox" checked={confirmed} disabled={Object.values(invalidTimes).some(Boolean)} onChange={event=>setConfirmed(event.target.checked)}/>{t('shopping.confirmStorage')}</label><p className="muted">{t('shopping.deadlineHint')}</p><button disabled={action.busy}>{t('shopping.save')}</button>
 </Form>;
}

function ReservationForm({root,csrf,onSaved,lot,batches,lotNumber}:{root:string;csrf:string;onSaved:()=>void;lot:Lot;batches:Batch[];lotNumber:number}){
 const {t,language}=useI18n();const action=useAction();const [productionId,setProductionId]=useState('');const [quantity,setQuantity]=useState<string|null>(null);const [invalid,setInvalid]=useState(false);
 return <Form label={t('shopping.reserveLotNamed',{label:lot.label,number:lotNumber})} onSubmit={()=>void action.run(async()=>{
  if(invalid||!quantity)throw new ApiError(422,'INVALID_QUANTITY');
  return apiRequest<Lot>(root+'/lots/'+lot.id+'/reservations',{method:'POST',body:JSON.stringify({expected_revision:lot.revision,production_id:productionId,quantity})},csrf);
 },onSaved)}><ErrorBox error={action.error}/>
  <label>{t('shopping.production')}<select aria-label={t('shopping.production')} value={productionId} required onChange={event=>setProductionId(event.target.value)}><option value="">{t('shopping.production')}</option>{batches.map(value=><option key={value.id} value={value.id}>{value.title} · {value.first_consumption?formatDate(value.first_consumption,language):t('values.unknown')}</option>)}</select></label>
  <QuantityField label={t('shopping.reservationAmount')} initial={quantity} required positive onChange={(value,valid)=>{setQuantity(value);setInvalid(!valid);}}/><p>{lot.unit==='count'?t('nutrition.unit.count'):lot.unit}</p><p className="muted">{t('shopping.confirmedReservationHint')}</p><button disabled={action.busy}>{t('shopping.saveReservation')}</button>
 </Form>;
}

export function InventoryPanel({root,csrf,onSaved,values,definitions,batches,purchases}:{root:string;csrf:string;onSaved:()=>void;values:Lot[];definitions:Component[];batches:Batch[];purchases:PurchaseOption[]}){
 const {t,language}=useI18n();const {me,selected}=useSession();const timezone=me!.households.find(value=>value.id===selected)!.timezone;
 const [generation,setGeneration]=useState(0);const action=useAction();
 return <section aria-label={t('shopping.inventory')}><h3>{t('shopping.inventory')}</h3>
  <details className="shopping-card"><summary>{t('shopping.newLot')}</summary><LotForm key={generation} root={root} csrf={csrf} onSaved={()=>{setGeneration(value=>value+1);onSaved();}} initial={null} definitions={definitions} purchases={purchases}/></details><ErrorBox error={action.error}/>
  {!values.length&&<p>{t('shopping.noLots')}</p>}
  {values.map((lot,index)=><details key={lot.id} className="shopping-card"><summary>{lot.label} · <Amount value={lot.quantity} unit={lot.unit}/> · {t(`shopping.status.${lot.status}`)}{(!lot.storage_confirmed||lot.deadline_policy==='unknown')&&<> · {t('shopping.needsReview')}</>}</summary>
   <p>{lot.location}</p><p>{t('shopping.reserved')}: <Amount value={lot.reserved_qty} unit={lot.unit}/></p>
   {lot.use_by&&<p>{t('shopping.useBy')}: {formatTimestamp(lot.use_by,timezone,language)}</p>}
   {!!lot.reservations.length&&<ul className="lot-reservations">{lot.reservations.map(value=><li key={value.id}><p>{value.production_title} · <Amount value={value.quantity} unit={lot.unit}/> · {t(value.manual?'shopping.fixedReservation':'shopping.automaticReservation')}</p>
    {value.manual&&<button type="button" className="secondary" disabled={action.busy} onClick={()=>void action.run(()=>apiRequest<void>(root+'/lots/'+lot.id+'/reservations/'+value.id+'?expected_revision='+value.revision,{method:'DELETE'},csrf),onSaved)}>{t('shopping.releaseReservation')}</button>}
   </li>)}</ul>}
   <details><summary>{t('shopping.editLot')}</summary><LotForm key={lot.id+':'+lot.revision} root={root} csrf={csrf} onSaved={onSaved} initial={lot} lotNumber={index+1} definitions={definitions} purchases={purchases}/></details>
   <details><summary>{t('shopping.reserve')}</summary><ReservationForm key={lot.id+':'+lot.revision} root={root} csrf={csrf} onSaved={onSaved} lot={lot} lotNumber={index+1} batches={batches}/></details>
  </details>)}
 </section>;
}
