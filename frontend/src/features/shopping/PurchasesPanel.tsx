import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {apiRequest,ApiError} from '../../api/client';
import {useI18n} from '../../i18n';
import {destinationHref} from '../../navigation';
import {useSession} from '../account/SessionContext';
import {Amount,CategoryPicker,ErrorBox,Form,UnitPicker,amountText,states,useAction,useRead,type Component,type Ingredient,type PanelProps} from './common';
import {IngredientPicker} from './IngredientPicker';
import {QuantityField} from './QuantityField';

type Body=components['schemas']['PurchaseMapping'];type View=components['schemas']['RecipePurchaseView'];type Line=components['schemas']['PurchaseLineView'];
type Card=components['schemas']['RecipeCard'];type Listing=components['schemas']['RecipeList'];type IngredientBody=components['schemas']['IngredientCreate'];

function IngredientForm({root,csrf,onSaved}:{root:string;csrf:string;onSaved:()=>void}){
 const {t}=useI18n();const [name,setName]=useState('');const [state,setState]=useState<IngredientBody['state']>('unknown');
 const [unit,setUnit]=useState('g');const [category,setCategory]=useState<IngredientBody['category']>('miscellaneous');const action=useAction();
 return <Form label={t('shopping.newIngredient')} onSubmit={()=>void action.run(()=>apiRequest<Ingredient>(root+'/ingredients',{method:'POST',body:JSON.stringify({name,state,default_unit:unit,category})},csrf),onSaved)}>
  <ErrorBox error={action.error}/><label>{t('shopping.ingredientName')}<input value={name} onChange={event=>setName(event.target.value)} required maxLength={300}/></label>
  <label>{t('shopping.state')}<select aria-label={t('shopping.state')} value={state} onChange={event=>setState(event.target.value as IngredientBody['state'])}>{states.map(value=><option key={value} value={value}>{t(`nutrition.state.${value}`)}</option>)}</select></label>
  <UnitPicker value={unit} onChange={setUnit} label={t('shopping.defaultUnit')}/><CategoryPicker value={category??'miscellaneous'} onChange={setCategory}/>
  <button disabled={action.busy}>{t('shopping.save')}</button>
 </Form>;
}

export function NewIngredient(props:PanelProps){
 const {t}=useI18n();const [generation,setGeneration]=useState(0);
 return <details className="shopping-card"><summary>{t('shopping.newIngredient')}</summary><p>{t('shopping.noNutrientsNeeded')}</p>
  <IngredientForm key={generation} {...props} onSaved={()=>{setGeneration(value=>value+1);props.onSaved();}}/>
 </details>;
}

function PurchaseLine({line,components,root,csrf,onSaved,lineNumber}:{line:Line;components:Component[];root:string;csrf:string;onSaved:(view:View)=>void;lineNumber:number}){
 const {t,language}=useI18n();const action=useAction();const [mode,setMode]=useState<'ingredient'|'component'>(line.component_version_id?'component':'ingredient');
 const [ingredientId,setIngredientId]=useState(line.ingredient_id??'');const [componentId,setComponentId]=useState(line.component_version_id??'');
 const [quantity,setQuantity]=useState(line.quantity);const [invalid,setInvalid]=useState(false);const [unit,setUnit]=useState(line.unit??'g');const [confirmed,setConfirmed]=useState(line.confirmed);
 const [dirty,setDirty]=useState(false);
 const component=components.find(value=>value.id===componentId);
 function submit(){void action.run(async()=>{
  if(invalid)throw new ApiError(422,'INVALID_QUANTITY');
  const body:Body={expected_revision:line.revision,ingredient_id:mode==='ingredient'&&ingredientId?ingredientId:null,
   component_version_id:mode==='component'&&componentId?componentId:null,quantity,unit:quantity===null?null:unit,confirmed};
  return apiRequest<View>(root+'/recipe-ingredients/'+line.id+'/purchase',{method:'PUT',body:JSON.stringify(body)},csrf);
 },onSaved);}
 return <details className="shopping-card purchase-line" onChange={()=>setDirty(true)}><summary>{line.raw_line} · {t(dirty?'shopping.unsaved':line.confirmed?'shopping.reviewed':'shopping.needsReview')}</summary><Form label={t('shopping.purchaseLineNamed',{line:line.raw_line,number:lineNumber})} onSubmit={submit}>
  <ErrorBox error={action.error}/><label>{t('shopping.mappingKind')}<select aria-label={t('shopping.mappingKind')} value={mode} onChange={event=>{setMode(event.target.value as typeof mode);setConfirmed(false);}}><option value="ingredient">{t('shopping.directIngredient')}</option><option value="component">{t('shopping.componentChoice')}</option></select></label>
  {mode==='ingredient'?<IngredientPicker root={root} value={ingredientId} initialId={line.ingredient_id??''} initialName={line.ingredient_name??''} onChange={value=>{setIngredientId(value?.id??'');setConfirmed(false);}}/>:
   <><label>{t('shopping.chooseComponent')}<select aria-label={t('shopping.chooseComponent')} value={componentId} onChange={event=>{setComponentId(event.target.value);const value=components.find(item=>item.id===event.target.value);if(value)setUnit(value.unit);setConfirmed(false);}}><option value="">{t('shopping.chooseComponent')}</option>{components.map(value=><option key={value.id} value={value.id}>{value.name} · {value.preparation_variant} · {amountText(value.output_quantity,value.unit,language)}</option>)}</select></label>
    {component&&<div className="component-preview"><p>{component.storage_notes}</p><ul>{component.inputs.map(input=><li key={input.id}>{input.raw_line}{input.purchase_qty!==null&&<> · <Amount value={input.purchase_qty} unit={input.unit??''}/></>}</li>)}</ul></div>}
   </>}
  <QuantityField label={t('shopping.quantity')} initial={quantity} required={confirmed} onChange={(value,valid)=>{setQuantity(value);setInvalid(!valid);setConfirmed(false);}}/>
  <UnitPicker value={unit} onChange={value=>{setUnit(value);setConfirmed(false);}}/>
  <label className="checkbox-row"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>{t('shopping.confirmPurchase')}</label><button disabled={action.busy}>{t('shopping.savePurchase')}</button>
 </Form></details>;
}

export function PurchasesPanel({root,csrf,onSaved,components,version,onRecipesChanged}:{root:string;csrf:string;onSaved:()=>void;components:Component[];version:number;onRecipesChanged?:()=>void}){
 const {t}=useI18n();const {selected}=useSession();const [recipes,setRecipes]=useState<Card[]>([]);const [cursor,setCursor]=useState<string|null>(null);
 const [recipeId,setRecipeId]=useState('');const action=useAction();const listing=useRead<Listing>(root+'/recipes?limit=100');
 const {data:view,setData:setView,error:viewError,loading:viewLoading}=useRead<View>(recipeId?root+'/recipes/'+recipeId+'/purchases':null,version);
 useEffect(()=>{
  const value=listing.data;if(!value)return;setRecipes(value.items);setCursor(value.next_cursor);setRecipeId(previous=>value.items.some(item=>item.id===previous)?previous:value.items[0]?.id??'');
 },[listing.data]);
 return <section className="purchases-panel" aria-label={t('shopping.purchases')}><h3>{t('shopping.purchases')}</h3><p>{t('shopping.purchaseHint')}</p><NewIngredient root={root} csrf={csrf} onSaved={onSaved}/><ErrorBox error={action.error??listing.error??viewError}/>
  {(listing.loading||viewLoading)&&<p role="status">{t('shopping.loading')}</p>}
  {!listing.loading&&!recipes.length?<p>{t('shopping.noRecipes')} <a href={destinationHref('library',selected)}>{t('shopping.openLibrary')}</a></p>:<>
   <label>{t('shopping.chooseRecipe')}<select aria-label={t('shopping.chooseRecipe')} value={recipeId} onChange={event=>setRecipeId(event.target.value)}>{recipes.map(value=><option key={value.id} value={value.id}>{value.title}</option>)}</select></label>
   {cursor&&<button type="button" className="secondary" disabled={action.busy} onClick={()=>void action.run(()=>apiRequest<Listing>(root+'/recipes?limit=100&cursor='+encodeURIComponent(cursor)),value=>{setRecipes(previous=>[...previous,...value.items]);setCursor(value.next_cursor);})}>{t('shopping.moreRecipes')}</button>}
   {view&&<><p>{t('shopping.purchaseBasis',{servings:view.servings??t('values.unknown')})}</p>{view.lines.map((line,index)=><PurchaseLine key={line.id+':'+line.revision} line={line} lineNumber={index+1} components={components} root={root} csrf={csrf} onSaved={value=>{setView(previous=>previous&&previous.revision>value.revision?previous:value);onSaved();onRecipesChanged?.();}}/>)}</>}
  </>}
 </section>;
}
