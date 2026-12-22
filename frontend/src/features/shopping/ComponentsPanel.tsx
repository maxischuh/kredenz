import {useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {Amount,ErrorBox,Form,UnitPicker,useAction,type Component,type PanelProps} from './common';
import {IngredientPicker} from './IngredientPicker';
import {QuantityField} from './QuantityField';
import {randomUUID} from '../../uuid';

type Body=components['schemas']['ComponentCreate'];
type Input={key:string;ingredient_id:string|null;ingredient_name:string;raw_line:string;purchase_qty:string|null;edible_qty:string|null;unit:string;confirmed:boolean;purchaseInvalid:boolean;edibleInvalid:boolean};
function emptyInput():Input{return {key:randomUUID(),ingredient_id:null,ingredient_name:'',raw_line:'',purchase_qty:null,edible_qty:null,unit:'g',confirmed:false,purchaseInvalid:false,edibleInvalid:false};}

function ComponentForm({root,csrf,onSaved,initial}:{root:string;csrf:string;onSaved:()=>void;initial:Component|null}){
 const {t}=useI18n();const action=useAction();const [name,setName]=useState(initial?.name??'');const [output,setOutput]=useState(initial?.output_quantity??null);const [invalid,setInvalid]=useState(false);
 const [unit,setUnit]=useState(initial?.unit??'g');const [variant,setVariant]=useState(initial?.preparation_variant??'');const [allergens,setAllergens]=useState(initial?.allergens.join(', ')??'');
 const [notes,setNotes]=useState(initial?.storage_notes??'');const [reuse,setReuse]=useState(false);
 const [inputs,setInputs]=useState<Input[]>(()=>initial?initial.inputs.map(input=>({key:input.id,ingredient_id:input.ingredient_id,ingredient_name:input.ingredient_name??'',raw_line:input.raw_line,purchase_qty:input.purchase_qty,edible_qty:input.edible_qty,unit:input.unit??'g',confirmed:input.confirmed,purchaseInvalid:false,edibleInvalid:false})):[emptyInput()]);
 function patch(key:string,values:Partial<Input>){setReuse(false);setInputs(previous=>previous.map(input=>input.key===key?{...input,...values}:input));}
 function save(){void action.run(async()=>{
  if(invalid||!output||inputs.some(input=>input.purchaseInvalid||input.edibleInvalid))throw new ApiError(422,'INVALID_QUANTITY');
  if(inputs.some(input=>input.edible_qty!==null&&input.purchase_qty===null))throw new ApiError(422,'COMPONENT_INPUT_UNRESOLVED');
  const body:Body={component_id:initial?.component_id??null,name,output_quantity:output,unit,preparation_variant:variant,
   allergens:allergens.split(',').map(value=>value.trim()).filter(Boolean),reuse_confirmed:reuse,storage_notes:notes,
   inputs:inputs.map(input=>({ingredient_id:input.ingredient_id,raw_line:input.raw_line,purchase_qty:input.purchase_qty,edible_qty:input.edible_qty,unit:input.purchase_qty===null?null:input.unit,confirmed:input.confirmed}))};
  return apiRequest<Component>(root+'/components',{method:'POST',body:JSON.stringify(body)},csrf);
 },onSaved);}
 return <Form label={t(initial?'shopping.newVersion':'shopping.newComponent')} onSubmit={save}><ErrorBox error={action.error}/>
  <label>{t('shopping.componentName')}<input value={name} onChange={event=>setName(event.target.value)} readOnly={!!initial} required maxLength={300}/></label>
  <QuantityField label={t('shopping.output')} initial={output} required positive onChange={(value,valid)=>{setOutput(value);setInvalid(!valid);setReuse(false);}}/>
  <UnitPicker value={unit} onChange={value=>{setUnit(value);setReuse(false);}}/>
  <label>{t('shopping.variant')}<input value={variant} onChange={event=>{setVariant(event.target.value);setReuse(false);}} required maxLength={200}/></label>
  <label>{t('shopping.allergens')}<input value={allergens} onChange={event=>{setAllergens(event.target.value);setReuse(false);}} maxLength={3000}/></label>
  <label>{t('shopping.storageNotes')}<textarea value={notes} onChange={event=>{setNotes(event.target.value);setReuse(false);}} maxLength={3000}/></label>
  <h4>{t('shopping.componentInputs')}</h4>
  {inputs.map((input,index)=><fieldset key={input.key} className="component-input"><legend>{t('shopping.ingredient')} {index+1}</legend>
   <IngredientPicker root={root} value={input.ingredient_id??''} initialId={input.ingredient_id??''} initialName={input.ingredient_name} onChange={value=>patch(input.key,{ingredient_id:value?.id??null,ingredient_name:value?.canonical_name??'',raw_line:input.raw_line||value?.canonical_name||'',confirmed:false})}/>
   <label>{t('shopping.rawLine')}<input value={input.raw_line} onChange={event=>patch(input.key,{raw_line:event.target.value,confirmed:false})} maxLength={1000}/></label>
   <QuantityField label={t('shopping.quantity')} initial={input.purchase_qty} required={input.confirmed} onChange={(value,valid)=>patch(input.key,{purchase_qty:value,purchaseInvalid:!valid,confirmed:false,...(value===null?{edible_qty:null,edibleInvalid:false}:{})})}/>
   <UnitPicker value={input.unit} onChange={value=>patch(input.key,{unit:value,confirmed:false})}/>
   {input.purchase_qty!==null&&<QuantityField label={t('shopping.edibleOptional')} initial={input.edible_qty} onChange={(value,valid)=>patch(input.key,{edible_qty:value,edibleInvalid:!valid,confirmed:false})}/>}
   <label className="checkbox-row"><input type="checkbox" checked={input.confirmed} onChange={event=>patch(input.key,{confirmed:event.target.checked})}/>{t('shopping.confirmInput')}</label>
   {inputs.length>1&&<button type="button" className="secondary" onClick={()=>{setInputs(previous=>previous.filter(value=>value.key!==input.key));setReuse(false);}}>{t('shopping.removeInput')}</button>}
  </fieldset>)}
  <button type="button" className="secondary" onClick={()=>{setInputs(previous=>[...previous,emptyInput()]);setReuse(false);}}>{t('shopping.addInput')}</button>
  <label className="checkbox-row"><input type="checkbox" checked={reuse} onChange={event=>setReuse(event.target.checked)}/>{t('shopping.confirmReuse')}</label>
  <button disabled={action.busy}>{t('shopping.createComponent')}</button>
 </Form>;
}

export function ComponentsPanel({root,csrf,onSaved,values}:{root:string;csrf:string;onSaved:()=>void;values:Component[]}){
 const {t}=useI18n();const [initial,setInitial]=useState<Component|null>(null);const [generation,setGeneration]=useState(0);
 return <section aria-label={t('shopping.components')}><h3>{t('shopping.components')}</h3><p>{t('shopping.componentHint')}</p>
  <div className="shopping-card"><h4>{t(initial?'shopping.newVersion':'shopping.newComponent')}</h4>
   {initial&&<button type="button" className="secondary" onClick={()=>{setInitial(null);setGeneration(value=>value+1);}}>{t('shopping.cancel')}</button>}
   <ComponentForm key={(initial?.id??'new')+generation} root={root} csrf={csrf} initial={initial} onSaved={()=>{setInitial(null);setGeneration(value=>value+1);onSaved();}}/>
  </div>
  <h4>{t('shopping.savedComponents')}</h4>{!values.length&&<p>{t('shopping.noneComponents')}</p>}
  {values.map(value=><details key={value.id} className="shopping-card"><summary>{value.name} · {value.preparation_variant} · <Amount value={value.output_quantity} unit={value.unit}/></summary>
   <p>{t(value.reuse_confirmed?'shopping.reuseAllowed':'shopping.reuseSeparate')}</p><p>{value.storage_notes}</p>
   {!!value.allergens.length&&<p>{t('shopping.allergens')}: {value.allergens.join(', ')}</p>}
   <ul>{value.inputs.map(input=><li key={input.id}>{input.raw_line} · {input.purchase_qty===null?t('values.unknown'):<Amount value={input.purchase_qty} unit={input.unit??''}/>} · {t(input.confirmed?'shopping.reviewed':'shopping.needsReview')}</li>)}</ul>
   <button type="button" className="secondary" onClick={()=>{setInitial(value);setGeneration(number=>number+1);}}>{t('shopping.newVersion')}</button>
  </details>)}
 </section>;
}
