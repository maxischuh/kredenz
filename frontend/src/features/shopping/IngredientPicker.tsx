import {useEffect,useState} from 'react';
import {apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {ErrorBox,StateName,useAction,type Ingredient} from './common';

export function IngredientPicker({root,initialId='',initialName='',value,onChange,label}:{root:string;initialId?:string;initialName?:string;value:string;onChange:(ingredient:Ingredient|null)=>void;label?:string}){
 const {t}=useI18n();const [query,setQuery]=useState('');const [items,setItems]=useState<Ingredient[]>([]);const [selected,setSelected]=useState<Ingredient|null>(null);const action=useAction();
 useEffect(()=>{
  if(!initialId)return;const controller=new AbortController();
  apiRequest<Ingredient>(root+'/ingredients/'+initialId,{signal:controller.signal}).then(result=>{if(!controller.signal.aborted)setSelected(result);},()=>{});
  return()=>controller.abort();
 },[root,initialId]);
 return <div className="ingredient-picker"><label>{t('shopping.searchIngredients')}<input value={query} onChange={event=>setQuery(event.target.value)} maxLength={200} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();void action.run(()=>apiRequest<Ingredient[]>(root+'/ingredients?q='+encodeURIComponent(query)),setItems);}}}/></label>
  <button type="button" className="secondary" disabled={action.busy} onClick={()=>void action.run(()=>apiRequest<Ingredient[]>(root+'/ingredients?q='+encodeURIComponent(query)),setItems)}>{t('shopping.search')}</button><ErrorBox error={action.error}/>
  <label>{label??t('shopping.ingredient')}<select aria-label={label??t('shopping.ingredient')} value={value} onChange={event=>{const ingredient=items.find(item=>item.id===event.target.value)??(selected?.id===event.target.value?selected:null);setSelected(ingredient);onChange(ingredient);}}>
   <option value="">{t('shopping.chooseIngredient')}</option>{value&&!items.some(item=>item.id===value)&&<option value={value}>{selected?.canonical_name??initialName}</option>}
   {items.map(item=><option key={item.id} value={item.id}>{item.canonical_name} · <StateName value={item.state}/></option>)}
  </select></label>
 </div>;
}
