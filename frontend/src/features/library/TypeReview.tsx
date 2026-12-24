import {useMemo,useState} from 'react';
import {apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {ErrorBox,useAction,useRead} from '../shopping/common';
import {cuisines,dishTypes,reviewOrder,withPrimary,type Cuisine,type DishType,type Facts} from './types';

/** One line per recipe, so a whole collection can be sorted in a few minutes. */
export function TypeReview({root,csrf,onChanged}:{root:string;csrf:string;onChanged:()=>void}){
  const {t,language}=useI18n();const facts=useRead<Facts[]>(root+'/recipe-facts');const action=useAction();
  const [filter,setFilter]=useState<DishType|''>('');const [text,setText]=useState('');
  // The order is fixed while sorting: a corrected row must not jump away from under the finger.
  const order=useMemo(()=>reviewOrder(facts.data??[],language).map(item=>item.recipe_id),[facts.loaded,language]);
  const items=new Map((facts.data??[]).map(item=>[item.recipe_id,item]));
  const shown=order.map(id=>items.get(id)!).filter(item=>item&&(!filter||item.dish_types.includes(filter))&&item.title.toLocaleLowerCase(language).includes(text.trim().toLocaleLowerCase(language)));
  const open=(facts.data??[]).filter(item=>item.type_origin==='suggested').length;
  function save(item:Facts,change:Partial<Pick<Facts,'dish_types'|'treat'>>&{cuisine?:Cuisine|'none'}){
    const {dish_types,treat}={...item,...change};const cuisine=change.cuisine;
    void action.run(()=>apiRequest<Facts>(`${root}/recipes/${item.recipe_id}/facts`,{method:'PUT',body:JSON.stringify({expected_revision:item.revision,dish_types,treat,cuisine})},csrf),
      saved=>{facts.setData(facts.data!.map(value=>value.recipe_id===saved.recipe_id?saved:value));onChanged();});
  }
  return <div className="type-review">
    <p className="muted">{t('dish.reviewHint')}</p>
    <ErrorBox error={facts.error??action.error}/>
    {facts.loading&&!facts.data&&<p role="status">{t('library.loading')}</p>}
    {facts.data&&<>
      <p role="status">{open?t('dish.openCount',{count:open}):t('dish.allReviewed')}</p>
      <div className="type-filters">
        <input type="search" aria-label={t('dish.search')} placeholder={t('dish.search')} value={text} onChange={event=>setText(event.target.value)}/>
        <select aria-label={t('dish.filter')} value={filter} onChange={event=>setFilter(event.target.value as DishType|'')}><option value="">{t('dish.all')}</option>{dishTypes.map(type=><option key={type} value={type}>{t(`dish.${type}`)}</option>)}</select>
      </div>
      <ul className="type-rows">{shown.map(item=><li key={item.recipe_id} data-origin={item.type_origin}>
        <span>{item.title}{!item.servings_known&&<small>{t('library.unknownServings')}</small>}</span>
        <select aria-label={t('dish.typeOf',{title:item.title})} disabled={action.busy} value={item.dish_types[0]} onChange={event=>save(item,{dish_types:withPrimary(item.dish_types,event.target.value as DishType)})}>{dishTypes.map(type=><option key={type} value={type}>{t(`dish.${type}`)}</option>)}</select>
        <select aria-label={t('cuisine.of',{title:item.title})} data-suggested={item.cuisine_origin==='suggested'||undefined} disabled={action.busy} value={item.cuisine??'none'} onChange={event=>save(item,{cuisine:event.target.value as Cuisine|'none'})}><option value="none">{t('cuisine.none')}</option>{cuisines.map(value=><option key={value} value={value}>{t(`cuisine.${value}`)}</option>)}</select>
        <label><input type="checkbox" aria-label={t('dish.treatOf',{title:item.title})} disabled={action.busy} checked={item.treat} onChange={event=>save(item,{treat:event.target.checked})}/>{t('dish.treat')}</label>
      </li>)}</ul>
    </>}
  </div>;
}
