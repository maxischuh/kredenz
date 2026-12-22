import {useEffect,useState} from 'react';
import {Icon} from '../../Icon';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {destinationHref} from '../../navigation';
import {ErrorBox,Form,useAction,useRead} from '../shopping/common';
import {reviewOrder,type Facts} from '../library/types';
import {NeedsForm} from './NeedsForm';

type Round=components['schemas']['RoundView'];
type Member=components['schemas']['MemberResult'];
type Deck=components['schemas']['DeckSuggestion'];

const isMonday=(value:string)=>/^\d{4}-\d{2}-\d{2}$/.test(value)&&new Date(value+'T12:00:00Z').getUTCDay()===1;

/** Starts a round with a small deck that covers the week. People may still drop or add single recipes. */
export function RoundForm({household,csrf,members,initialWeek,onCreated}:{household:string;csrf:string;members:Member[];initialWeek:string;onCreated:(round:Round)=>void}){
  const {t,language}=useI18n();const root='/households/'+household;const action=useAction();
  const [week,setWeek]=useState(initialWeek);const [seed,setSeed]=useState(0);const [version,setVersion]=useState(0);
  const deck=useRead<Deck>(isMonday(week)?`${root}/rounds/suggestion?week_start=${week}&seed=${seed}`:null,version);
  const [voters,setVoters]=useState(()=>members.map(member=>member.membership_id));
  const [dropped,setDropped]=useState<string[]>([]);const [added,setAdded]=useState<string[]>([]);
  const [browsing,setBrowsing]=useState(false);const [text,setText]=useState('');
  const all=useRead<Facts[]>(browsing?root+'/recipe-facts':null);
  // A new suggestion is a new choice; manually added recipes stay.
  useEffect(()=>setDropped([]),[deck.data]);
  const suggested=(deck.data?.groups??[]).flatMap(group=>group.recipes.map(recipe=>recipe.id));
  const chosen=[...suggested.filter(id=>!dropped.includes(id)),...added.filter(id=>!suggested.includes(id))];
  const missing=(deck.data?.groups??[]).reduce((sum,group)=>sum+group.without_servings,0);
  const toggle=(values:string[],id:string)=>values.includes(id)?values.filter(value=>value!==id):[...values,id];
  const matches=reviewOrder(all.data??[],language).filter(item=>!suggested.includes(item.recipe_id)&&(added.includes(item.recipe_id)||(text.trim()&&item.title.toLocaleLowerCase(language).includes(text.trim().toLocaleLowerCase(language)))));
  function start(){
    void action.run(()=>{
      if(!isMonday(week))throw new ApiError(422,'INVALID_WEEK_START');
      return apiRequest<Round>(root+'/rounds',{method:'POST',body:JSON.stringify({week_start:week,membership_ids:voters,recipe_ids:chosen})},csrf);
    },onCreated);
  }
  return <div className="round-start">
    <NeedsForm root={root} csrf={csrf} onSaved={()=>setVersion(value=>value+1)}/>
    <Form onSubmit={start}>
      <label htmlFor="round-week">{t('discover.week')}</label><input id="round-week" type="date" value={week} onChange={event=>setWeek(event.target.value)} required/>
      <fieldset><legend>{t('discover.voters')}</legend>{members.map(member=><label key={member.membership_id}><input type="checkbox" checked={voters.includes(member.membership_id)} onChange={()=>setVoters(toggle(voters,member.membership_id))}/>{t('discover.selectVoter',{login:member.login})}</label>)}</fieldset>
      <div className="deck-suggestion">
        <div className="section-heading"><h3>{t('deck.title')}</h3><button type="button" className="secondary" disabled={!deck.data||deck.loading} onClick={()=>setSeed(value=>value+1)}><Icon name="reset" size={16}/> {t('deck.shuffle')}</button></div>
        <ErrorBox error={deck.error}/>
        {deck.loading&&!deck.data&&<p role="status">{t('library.loading')}</p>}
        {deck.data&&!suggested.length&&<p>{t(missing?'deck.nothingUsable':'discover.noRecipes')}</p>}
        {deck.data?.groups.filter(group=>group.needed>0&&(group.recipes.length>0||suggested.length>0)).map(group=><fieldset key={group.dish_type}>
          <legend>{t(`dish.${group.dish_type}`)}</legend><p className="muted">{t('deck.group',{count:group.recipes.length,needed:group.needed})}</p>
          {group.recipes.map(recipe=><label key={recipe.id}><input type="checkbox" checked={!dropped.includes(recipe.id)} onChange={()=>setDropped(toggle(dropped,recipe.id))}/>{recipe.title}</label>)}
        </fieldset>)}
        {missing>0&&<p className="muted">{t('deck.withoutServings',{count:missing})} <a href={destinationHref('library',household)}>{t('library.back')}</a></p>}
      </div>
      <details onToggle={event=>{if(event.currentTarget.open)setBrowsing(true);}}><summary>{t('deck.add')}</summary>
        <input type="search" aria-label={t('dish.search')} placeholder={t('dish.search')} value={text} onChange={event=>setText(event.target.value)}/>
        <ErrorBox error={all.error}/>
        {matches.slice(0,30).map(item=><label key={item.recipe_id}><input type="checkbox" checked={added.includes(item.recipe_id)} onChange={()=>setAdded(toggle(added,item.recipe_id))}/>{item.title}</label>)}
      </details>
      <ErrorBox error={action.error}/>
      <p role="status" className="muted">{t('deck.count',{count:chosen.length})}</p>
      <button disabled={action.busy||deck.loading||!chosen.length}>{t('discover.start')}</button>
    </Form>
  </div>;
}
