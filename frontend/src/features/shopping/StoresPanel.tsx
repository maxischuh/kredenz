import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {CategoryPicker,ErrorBox,Form,UnitPicker,sections,useAction,useRead,type Ingredient,type PanelProps,type Store} from './common';
import {IngredientPicker} from './IngredientPicker';
import {IngredientSettings} from './IngredientSettings';
import {QuantityField} from './QuantityField';
import {randomUUID} from '../../uuid';

type Row=components['schemas']['SectionView']&{key:string};type Patch=components['schemas']['StorePatch'];type Product=components['schemas']['ProductLocationView'];

function StoreRoute({root,csrf,onSaved,value}:{root:string;csrf:string;onSaved:()=>void;value:Store}){
 const {t}=useI18n();const action=useAction();const [name,setName]=useState(value.name);const [rows,setRows]=useState<Row[]>(()=>value.sections.map(section=>({...section,key:section.id!})));
 function label(row:Row){const known=sections.find(code=>code===row.code);return row.label??t(known?`shopping.section.${known}`:'shopping.customSection');}
 function move(index:number,direction:number){setRows(previous=>{const next=[...previous];[next[index],next[index+direction]]=[next[index+direction],next[index]];return next;});}
 return <Form label={t('shopping.route')} onSubmit={()=>void action.run(()=>{
  const body:Patch={expected_revision:value.revision,name,sections:rows.map(row=>({id:row.id,label:row.label?.trim()||null}))};
  return apiRequest<Store>(root+'/stores/'+value.id,{method:'PATCH',body:JSON.stringify(body)},csrf);
 },onSaved)}><ErrorBox error={action.error}/><label>{t('shopping.storeName')}<input value={name} onChange={event=>setName(event.target.value)} required maxLength={300}/></label>
  <h4>{t('shopping.route')}</h4><p>{t('shopping.routeHint')}</p><ol className="store-sections">
   {rows.map((row,index)=><li key={row.key}><label>{label(row)}<input aria-label={t('shopping.aisleName',{label:label(row)})} value={row.label??''} placeholder={label(row)} required={!sections.some(code=>code===row.code)} maxLength={300} onChange={event=>setRows(previous=>previous.map(value=>value.key===row.key?{...value,label:event.target.value}:value))}/></label>
    <div className="route-buttons"><button type="button" className="secondary" disabled={index===0} aria-label={t('shopping.moveUp',{label:label(row)})} onClick={()=>move(index,-1)}>↑</button><button type="button" className="secondary" disabled={index===rows.length-1} aria-label={t('shopping.moveDown',{label:label(row)})} onClick={()=>move(index,1)}>↓</button></div>
   </li>)}
  </ol><button type="button" className="secondary" onClick={()=>setRows(previous=>[...previous,{id:null,key:randomUUID(),code:'custom',label:'',sort_order:previous.length}])}>{t('shopping.newSection')}</button>
  <button disabled={action.busy}>{t('shopping.saveRoute')}</button>
 </Form>;
}

function ProductForm({root,csrf,onSaved,store,ingredient}:{root:string;csrf:string;onSaved:()=>void;store:Store;ingredient:Ingredient}){
 const {t}=useI18n();const action=useAction();const initial=store.products.find(value=>value.ingredient_id===ingredient.id);
 const [sectionId,setSectionId]=useState(initial?.section_id??'');const [quantity,setQuantity]=useState(initial?.package_qty??null);const [unit,setUnit]=useState(initial?.package_unit??ingredient.default_unit);const [invalid,setInvalid]=useState(false);
 return <Form label={t('shopping.packageSettings')} onSubmit={()=>void action.run(async()=>{
  if(invalid)throw new ApiError(422,'INVALID_QUANTITY');
  return apiRequest<Product>(root+'/stores/'+store.id+'/products/'+ingredient.id,{method:'PUT',body:JSON.stringify({expected_revision:initial?.revision??0,section_id:sectionId||null,package_qty:quantity,package_unit:quantity===null?null:unit})},csrf);
 },onSaved)}><ErrorBox error={action.error}/>
  <label>{t('shopping.storeAisle')}<select aria-label={t('shopping.storeAisle')} value={sectionId} onChange={event=>setSectionId(event.target.value)}><option value="">{t('shopping.noOverride')}</option>{store.sections.map(section=>{const known=sections.find(code=>code===section.code);return <option key={section.id} value={section.id!}>{section.label??t(known?`shopping.section.${known}`:'shopping.customSection')}</option>;})}</select></label>
  <QuantityField label={t('shopping.packageOptional')} initial={quantity} positive onChange={(value,valid)=>{setQuantity(value);setInvalid(!valid);}}/>
  <UnitPicker label={t('shopping.packageUnit')} value={unit} onChange={setUnit}/><button disabled={action.busy}>{t('shopping.saveProduct')}</button>
 </Form>;
}

export function StoresPanel({root,csrf,onSaved,values,version}:{root:string;csrf:string;onSaved:()=>void;values:Store[];version:number}){
 const {t}=useI18n();const action=useAction();const [name,setName]=useState('');const [storeId,setStoreId]=useState('');const [ingredientId,setIngredientId]=useState('');
 const ingredient=useRead<Ingredient>(ingredientId?root+'/ingredients/'+ingredientId:null,version);const store=values.find(value=>value.id===storeId);
 useEffect(()=>{if(!storeId&&values.length)setStoreId(values[0].id);},[values,storeId]);
 return <section aria-label={t('shopping.stores')}><h3>{t('shopping.stores')}</h3>
  <details className="shopping-card"><summary>{t('shopping.newStore')}</summary><Form label={t('shopping.newStore')} onSubmit={()=>void action.run(()=>apiRequest<Store>(root+'/stores',{method:'POST',body:JSON.stringify({name})},csrf),value=>{setName('');setStoreId(value.id);onSaved();})}>
   <ErrorBox error={action.error}/><label>{t('shopping.storeName')}<input value={name} onChange={event=>setName(event.target.value)} required maxLength={300}/></label><button disabled={action.busy}>{t('shopping.save')}</button>
  </Form></details>
  {!values.length&&<p>{t('shopping.noStores')}</p>}
  {!!values.length&&<label>{t('shopping.editStore')}<select aria-label={t('shopping.editStore')} value={storeId} onChange={event=>setStoreId(event.target.value)}>{values.map(value=><option key={value.id} value={value.id}>{value.name}</option>)}</select></label>}
  {store&&<><details className="shopping-card"><summary>{t('shopping.route')}</summary><StoreRoute key={store.id+':'+store.revision} root={root} csrf={csrf} onSaved={onSaved} value={store}/></details>
   <div className="shopping-card"><h4>{t('shopping.packageSettings')}</h4><IngredientPicker root={root} value={ingredientId} initialId={ingredientId} onChange={value=>setIngredientId(value?.id??'')}/><ErrorBox error={ingredient.error}/>
    {ingredient.data&&<><ProductForm key={store.id+ingredient.data.id+':'+(store.products.find(value=>value.ingredient_id===ingredient.data!.id)?.revision??0)} root={root} csrf={csrf} onSaved={onSaved} store={store} ingredient={ingredient.data}/>
     <IngredientSettings key={ingredient.data.id+':'+ingredient.data.revision} root={root} csrf={csrf} onSaved={onSaved} ingredient={ingredient.data} version={version}/>
    </>}
   </div>
  </>}
 </section>;
}
