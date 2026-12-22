import {useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {CategoryPicker,ErrorBox,Form,UnitPicker,sections,useAction,useRead,type Ingredient,type PanelProps} from './common';
import {QuantityField} from './QuantityField';

type Conversion=components['schemas']['ConversionView'];type Body=components['schemas']['ConversionBody'];type ShelfLife=components['schemas']['PerishabilityView'];

function ConversionForm({root,csrf,onSaved,ingredient,value}:{root:string;csrf:string;onSaved:()=>void;ingredient:Ingredient;value:Conversion|null}){
 const {t}=useI18n();const action=useAction();const [source,setSource]=useState(value?.source_qty??null);const [target,setTarget]=useState(value?.target_qty??null);
 const [sourceUnit,setSourceUnit]=useState(value?.source_unit??'count');const [targetUnit,setTargetUnit]=useState(value?.target_unit??'g');const [confirmed,setConfirmed]=useState(value?.confirmed??false);const [invalid,setInvalid]=useState<Record<string,boolean>>({});
 return <Form onSubmit={()=>void action.run(async()=>{
  if(!source||!target||Object.values(invalid).some(Boolean))throw new ApiError(422,'INVALID_QUANTITY');
  const body:Body={expected_revision:value?.revision??0,source_qty:source,source_unit:sourceUnit,target_qty:target,target_unit:targetUnit,confirmed};
  return apiRequest<Conversion>(root+'/ingredients/'+ingredient.id+'/conversion',{method:'PUT',body:JSON.stringify(body)},csrf);
 },onSaved)}><ErrorBox error={action.error}/>
  <QuantityField label={t('shopping.conversionSource')} initial={source} positive required onChange={(value,valid)=>{setSource(value);setInvalid(previous=>({...previous,source:!valid}));setConfirmed(false);}}/>
  <UnitPicker value={sourceUnit} onChange={value=>{setSourceUnit(value);setConfirmed(false);}}/>
  <QuantityField label={t('shopping.conversionTarget')} initial={target} positive required onChange={(value,valid)=>{setTarget(value);setInvalid(previous=>({...previous,target:!valid}));setConfirmed(false);}}/>
  <UnitPicker value={targetUnit} onChange={value=>{setTargetUnit(value);setConfirmed(false);}}/>
  <label className="checkbox-row"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>{t('shopping.confirmConversion')}</label><button disabled={action.busy}>{t('shopping.saveConversion')}</button>
 </Form>;
}

function ShelfLifeForm({root,csrf,onSaved,ingredient,value}:{root:string;csrf:string;onSaved:()=>void;ingredient:Ingredient;value:ShelfLife|null}){
 const {t}=useI18n();const action=useAction();const [perishable,setPerishable]=useState(value?value.perishable?'yes':'no':'');
 const [days,setDays]=useState(value?.shelf_life_days?.toString()??'');const [source,setSource]=useState(()=>value?.rule_source??t('cooking.ownAssessment'));
 return <Form label={t('shopping.shelfLife')} onSubmit={()=>void action.run(async()=>{
  const count=Number(days);if(perishable==='yes'&&(!/^\d+$/.test(days)||count<1||count>3650))throw new ApiError(422,'INVALID_SHELF_LIFE');
  return apiRequest<ShelfLife>(root+'/ingredients/'+ingredient.id+'/perishability',{method:'PUT',body:JSON.stringify({expected_revision:value?.revision??0,perishable:perishable==='yes',shelf_life_days:perishable==='yes'?count:null,rule_source:source})},csrf);
 },onSaved)}><ErrorBox error={action.error}/>{!value&&<p>{t('shopping.shelfLifeUnknown')}</p>}
  <label>{t('shopping.perishable')}<select aria-label={t('shopping.perishable')} value={perishable} required onChange={event=>setPerishable(event.target.value)}><option value="">{t('shopping.perishableChoose')}</option><option value="yes">{t('shopping.perishableYes')}</option><option value="no">{t('shopping.perishableNo')}</option></select></label>
  {perishable==='yes'&&<label>{t('shopping.shelfLifeDays')}<input inputMode="numeric" value={days} required maxLength={4} onChange={event=>setDays(event.target.value.trim())}/></label>}
  <label>{t('shopping.shelfLifeSource')}<input value={source} required maxLength={1000} onChange={event=>setSource(event.target.value)}/></label>
  <button disabled={action.busy}>{t('shopping.saveShelfLife')}</button>
 </Form>;
}

export function IngredientSettings({root,csrf,onSaved,ingredient,version}:{root:string;csrf:string;onSaved:()=>void;ingredient:Ingredient;version:number}){
 const {t}=useI18n();const action=useAction();const [category,setCategory]=useState(()=>sections.find(value=>value===ingredient.category)??'miscellaneous');const [unit,setUnit]=useState(ingredient.default_unit);
 const conversion=useRead<Conversion|null>(root+'/ingredients/'+ingredient.id+'/conversion',version);
 const shelfLife=useRead<ShelfLife|null>(root+'/ingredients/'+ingredient.id+'/perishability',version);
 return <div className="ingredient-settings"><Form onSubmit={()=>void action.run(()=>apiRequest<Ingredient>(root+'/ingredients/'+ingredient.id,{method:'PATCH',body:JSON.stringify({expected_revision:ingredient.revision,category,default_unit:unit})},csrf),onSaved)}>
  <ErrorBox error={action.error}/><CategoryPicker value={category} onChange={setCategory}/><UnitPicker label={t('shopping.defaultUnit')} value={unit} onChange={setUnit}/><button disabled={action.busy}>{t('shopping.save')}</button>
 </Form><details><summary>{t('shopping.conversion')}</summary><p>{t('shopping.conversionHint')}</p><ErrorBox error={conversion.error}/>
  {!conversion.loaded?conversion.loading&&<p role="status">{t('shopping.loading')}</p>:<ConversionForm key={conversion.data?.revision??0} root={root} csrf={csrf} onSaved={onSaved} ingredient={ingredient} value={conversion.data}/>}
 </details><details><summary>{t('shopping.shelfLife')}</summary><p>{t('shopping.shelfLifeHint')}</p><ErrorBox error={shelfLife.error}/>
  {!shelfLife.loaded?shelfLife.loading&&<p role="status">{t('shopping.loading')}</p>:<ShelfLifeForm key={shelfLife.data?.revision??0} root={root} csrf={csrf} onSaved={onSaved} ingredient={ingredient} value={shelfLife.data}/>}
 </details></div>;
}
