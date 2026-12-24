import {useI18n} from '../../i18n';
import {cuisines,dishTypes,type Cuisine,type DishType} from './types';
import type {Filters} from './useRecipes';

const times=['20','30','45','60'];
/** One search for the library and for wishes. `types` limits the choice to dishes a week can take. */
export function RecipeFilters({value,onChange,types=dishTypes}:{value:Filters;onChange:(value:Filters)=>void;types?:DishType[]}){
  const {t}=useI18n();
  return <div className="recipe-filters" role="search">
    <input type="search" enterKeyHint="search" autoComplete="off" maxLength={100} aria-label={t('search.label')} placeholder={t('search.placeholder')} value={value.text}
      onChange={event=>onChange({...value,text:event.target.value})} onKeyDown={event=>{if(event.key==='Enter')event.currentTarget.blur();}}/>
    <div className="filter-choices"><select aria-label={t('dish.filter')} value={value.type} onChange={event=>onChange({...value,type:event.target.value as DishType|''})}>
      <option value="">{t('dish.all')}</option>{types.map(type=><option key={type} value={type}>{t(`dish.${type}`)}</option>)}</select>
    <select aria-label={t('cuisine.filter')} value={value.cuisine} onChange={event=>onChange({...value,cuisine:event.target.value as Cuisine|''})}>
      <option value="">{t('cuisine.all')}</option>{cuisines.map(cuisine=><option key={cuisine} value={cuisine}>{t(`cuisine.${cuisine}`)}</option>)}</select>
    <select aria-label={t('search.time')} value={value.minutes} onChange={event=>onChange({...value,minutes:event.target.value})}>
      <option value="">{t('search.anyTime')}</option>{times.map(minutes=><option key={minutes} value={minutes}>{t('search.upTo',{count:Number(minutes)})}</option>)}</select></div>
  </div>;
}
