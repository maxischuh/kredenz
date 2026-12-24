import {useState} from 'react';
import {apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {ErrorBox,useAction} from '../shopping/common';
import {cuisines,dishTypes,type Cuisine,type DishType,type Facts} from './types';

type Value={id:string;dish_types:DishType[];treat:boolean;facts_revision:number;type_origin:Facts['type_origin'];cuisine?:Cuisine|null;cuisine_origin?:Facts['cuisine_origin']};
/** What a recipe is used for. Saving turns a suggestion into a decision that imports never replace. */
export function TypeEditor({root,csrf,recipe,onSaved}:{root:string;csrf:string;recipe:Value;onSaved:(facts:Facts)=>void}){
  const {t}=useI18n();const action=useAction();
  const [types,setTypes]=useState(recipe.dish_types);const [treat,setTreat]=useState(recipe.treat);
  // Undefined until somebody chooses, so saving the type leaves a suggested cuisine a suggestion.
  const [cuisine,setCuisine]=useState<Cuisine|'none'>();
  return <details className="type-editor"><summary>{recipe.dish_types.map(type=>t(`dish.${type}`)).join(' · ')}{recipe.cuisine&&' · '+t(`cuisine.${recipe.cuisine}`)}{recipe.treat&&' · '+t('dish.treat')}</summary>
    {recipe.type_origin!=='user'&&<p className="muted">{t(recipe.type_origin==='agent'?'dish.agentHint':'dish.suggestedHint')}</p>}
    <form onSubmit={event=>{event.preventDefault();void action.run(()=>apiRequest<Facts>(`${root}/recipes/${recipe.id}/facts`,{method:'PUT',body:JSON.stringify({expected_revision:recipe.facts_revision,dish_types:types,treat,cuisine})},csrf),onSaved);}}>
      <fieldset><legend>{t('dish.use')}</legend>{dishTypes.map(type=><label key={type}><input type="checkbox" checked={types.includes(type)}
        onChange={event=>setTypes(event.target.checked?[...types,type]:types.filter(value=>value!==type))}/>{t(`dish.${type}`)}</label>)}</fieldset>
      <label>{t('cuisine.label')}<select value={cuisine??recipe.cuisine??'none'} onChange={event=>setCuisine(event.target.value as Cuisine|'none')}><option value="none">{t('cuisine.none')}</option>{cuisines.map(value=><option key={value} value={value}>{t(`cuisine.${value}`)}</option>)}</select></label>
      <label><input type="checkbox" checked={treat} onChange={event=>setTreat(event.target.checked)}/>{t('dish.treatHint')}</label>
      <ErrorBox error={action.error}/>
      <button disabled={action.busy||!types.length}>{t('dish.save')}</button>
    </form>
  </details>;
}
