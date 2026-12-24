import {useState} from 'react';
import {Icon} from '../../Icon';
import {Sheet} from '../../Sheet';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {formatWeek} from '../../i18n/format';
import {destinationHref} from '../../navigation';
import {useConnection} from '../../offline/connection';
import {useSession} from '../account/SessionContext';
import {KeyFacts} from '../library/KeyFacts';
import {RecipeFilters} from '../library/RecipeFilters';
import {RecipePhoto} from '../library/RecipePhoto';
import type {DishType} from '../library/types';
import {filtering,noFilters,useRecipes,type Card} from '../library/useRecipes';
import {ErrorBox,useAction} from '../shopping/common';
import type {Round} from './Deck';
import {PinnedDetails} from './PinnedDetails';
import {rememberWish,votingWeeks} from './weeks';

/** The dishes a week has a place for. */
const plannable:DishType[]=['main','side','breakfast','snack','dessert'];
const fits=(recipe:Pick<Card,'dish_types'>)=>recipe.dish_types.some(type=>plannable.includes(type));
type Choices=components['schemas']['RoundView']['own_choices'];

/** Find a dish by name or mood instead of waiting for its card. */
export function WishSheet({household,choices,busy,error,onWish,onClose}:{household:string;choices:Choices;busy:boolean;error:unknown;onWish:(recipe:string)=>void;onClose:()=>void}){
  const {t}=useI18n();const root=`/households/${household}`;
  const [filters,setFilters]=useState(noFilters);const [open,setOpen]=useState('');const [asked,setAsked]=useState('');
  const recipes=useRecipes(root,filters,0);const own=new Map(choices.map(item=>[item.recipe.id,item.choice]));
  return <Sheet title={t('wish.title')} onClose={onClose}><div className="wish-search">
    <RecipeFilters value={filters} types={plannable} onChange={value=>{setFilters(value);setOpen('');}}/>
    <p className="muted" role="status">{!recipes.loaded?t('library.loading'):filtering(filters)?t('search.found',{count:recipes.total}):t('wish.hint')}</p>
    {recipes.error!=null&&<p role="alert">{errorText(recipes.error)}</p>}
    <ul className="wish-rows">{recipes.items.filter(fits).map(recipe=>{
      const wished=own.get(recipe.id)==='favorite';
      return <li key={recipe.id}>
        <button className="wish-dish" aria-expanded={open===recipe.id} onClick={()=>setOpen(open===recipe.id?'':recipe.id)}>
          <RecipePhoto url={recipe.thumbnail_url} title={recipe.title} decorative/><span><strong>{recipe.title}</strong><KeyFacts minutes={recipe.total_min} nutrition={recipe.nutrition} compact/></span></button>
        {recipe.servings===null?<a href={destinationHref('library',household,recipe.id)}>{t('library.unknownServings')}</a>
          :<button className="secondary" aria-label={t(wished?'wish.doneFor':'wish.addFor',{title:recipe.title})} aria-pressed={wished} disabled={busy||wished} onClick={()=>{setAsked(recipe.id);onWish(recipe.id);}}>
            {wished&&<Icon name="check" size={18}/>}{t(wished?'wish.done':'wish.add')}</button>}
        {/* The answer belongs where the finger is, not at the top of a long list. */}
        {asked===recipe.id&&<ErrorBox error={error}/>}
        {open===recipe.id&&<PinnedDetails path={`${root}/recipes/${recipe.id}`}/>}
      </li>;})}</ul>
    {recipes.loaded&&!recipes.items.length&&filtering(filters)&&<p className="muted">{t('search.none')}</p>}
    {recipes.more&&<button className="secondary load-more" disabled={recipes.loading} onClick={()=>void recipes.more!()}>{t('library.more')}</button>}
  </div></Sheet>;
}

/** The same wish from the recipe itself, for this week or the next. */
export function RecipeWish({household,recipe}:{household:string;recipe:Pick<Card,'id'|'dish_types'|'servings'>}){
  const {t,language}=useI18n();const {me}=useSession();const action=useAction();
  const [asking,setAsking]=useState(false);const [week,setWeek]=useState('');const offline=useConnection().reach==='offline';
  const timezone=me!.households.find(item=>item.id===household)?.timezone??'Europe/Berlin';
  if(recipe.servings===null||!fits(recipe))return null;
  function wish(monday:string){
    void action.run(()=>apiRequest<Round>(`/households/${household}/rounds/wishes`,{method:'POST',body:JSON.stringify({week_start:monday,recipe_id:recipe.id})},me!.csrf_token),
      ()=>{rememberWish(household,monday);setWeek(monday);setAsking(false);});
  }
  return <div className="recipe-wish">
    {week?<p role="status"><Icon name="check" size={18}/> {t('wish.saved',{week:formatWeek(week,language)})} <a href={destinationHref('discover',household)}>{t('wish.toVote')}</a></p>
      :<button className="secondary" disabled={offline} onClick={()=>setAsking(true)}><Icon name="fav" size={18}/>{t('wish.recipe')}</button>}
    {asking&&<Sheet title={t('wish.when')} onClose={()=>setAsking(false)}>
      <p>{t('wish.hint')}</p>
      <ErrorBox error={action.error}/>
      <div className="wish-weeks">{votingWeeks(household,timezone).weeks.map((monday,index)=>
        <button key={monday} disabled={action.busy} onClick={()=>wish(monday)}>{t(index?'discover.nextWeek':'discover.thisWeek')} <small>{formatWeek(monday,language)}</small></button>)}</div>
    </Sheet>}
  </div>;
}
