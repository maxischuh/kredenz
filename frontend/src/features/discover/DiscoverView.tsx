import {Icon} from '../../Icon';
import {Sheet} from '../../Sheet';
import {useEffect,useRef,useState,type PointerEvent} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useNavigation} from '../../navigation';
import {scrollPage} from '../../page';
import {errorText,useI18n} from '../../i18n';
import {formatDate,formatNumber,mondayForInstant} from '../../i18n/format';
import {useSession} from '../account/SessionContext';
import {RecipePhoto} from '../library/RecipePhoto';
import {PinnedDetails} from './PinnedDetails';
import {KeyFacts} from '../library/KeyFacts';
import {NutritionSummary} from '../library/NutritionSummary';
import {navigate} from '../../navigation';
import {rememberFilled} from '../week/filled';
import {RoundForm} from './RoundForm';

type Summary=components['schemas']['RoundSummary'];
type Round=components['schemas']['RoundView'];
type Results=components['schemas']['RoundResults'];
type Member=components['schemas']['MemberResult'];
type Filled=components['schemas']['FilledPlan'];
type Choice='yes'|'favorite'|'maybe'|'no';
const choices:Choice[]=['no','maybe','favorite','yes'];

function toggle(values:string[],value:string,checked:boolean){return checked?[...new Set([...values,value])]:values.filter(id=>id!==value);}

export function DiscoverView() {
  const {me,selected,clear,refresh}=useSession();const {t,language}=useI18n();
  const prefix=`/households/${selected}/rounds`;
  const [summaries,setSummaries]=useState<Summary[]>([]);const [roundId,setRoundId]=useState('');
  const [round,setRound]=useState<Round|null>(null);const [results,setResults]=useState<Results|null>(null);
  const [members,setMembers]=useState<Member[]>([]);
  const [voterIds,setVoterIds]=useState<string[]>([]);
  const initialWeek=mondayForInstant(new Date(),me?.households.find(h=>h.id===selected)?.timezone??'Europe/Berlin');
  const [creating,setCreating]=useState(false);const [editing,setEditing]=useState(false);
  const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false);const busyRef=useRef(false);
  const [error,setError]=useState<unknown>(null);const [lastVote,setLastVote]=useState<string|null>(null);
  const [version,setVersion]=useState(0);const [roundVersion,setRoundVersion]=useState(0);
  const alive=useRef(true);const gesture=useRef<{x:number;y:number;id:number}|null>(null);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  function failed(reason:unknown) {
    if(!alive.current)return;
    setError(reason);
    if(reason instanceof ApiError && reason.status===401)clear();
    if(reason instanceof ApiError && reason.status===404)void refresh().catch(()=>{});
  }
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);setError(null);
    Promise.all([
      apiRequest<Summary[]>(prefix,{signal:controller.signal}),
      apiRequest<Member[]>(`/households/${selected}/members`,{signal:controller.signal}),
    ]).then(([rounds,people])=>{
      if(controller.signal.aborted)return;
      setSummaries(rounds);setMembers(people);
      setRoundId(previous=>rounds.some(r=>r.id===previous)?previous:rounds[0]?.id??'');
      setVoterIds(people.map(person=>person.membership_id));
    },reason=>{if(!controller.signal.aborted)failed(reason);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return()=>controller.abort();
  },[selected,version]);
  useEffect(()=>{
    setRound(null);setDetail(false);setResults(null);setLastVote(null);setEditing(false);
    if(!roundId)return;
    const controller=new AbortController();
    Promise.all([apiRequest<Round>(prefix+'/'+roundId,{signal:controller.signal}),apiRequest<Results>(prefix+'/'+roundId+'/results',{signal:controller.signal})]).then(([value,result])=>{
      if(controller.signal.aborted)return;
      setRound(value);setResults(result);setVoterIds(value.membership_ids);
    },reason=>{if(!controller.signal.aborted)failed(reason);});
    return()=>controller.abort();
  },[roundId,roundVersion]);
  async function act(action:()=>Promise<void>){
    if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);
    try{await action();}catch(reason){failed(reason);}finally{busyRef.current=false;if(alive.current)setBusy(false);}
  }
  async function loadRound(id:string){
    const [value,result]=await Promise.all([apiRequest<Round>(prefix+'/'+id),apiRequest<Results>(prefix+'/'+id+'/results')]);
    if(alive.current){setRound(value);setResults(result);if(!editing)setVoterIds(value.membership_ids);setSummaries(previous=>previous.map(item=>item.id===id?value:item));}
  }
  function created(value:Round){setSummaries(previous=>[value,...previous]);setRoundId(value.id);setCreating(false);scrollPage(0);}
  function fillWeek(){
    if(!round)return;
    void act(async()=>{
      rememberFilled(selected,await apiRequest<Filled>(prefix+'/'+round.id+'/plan',{method:'POST'},me!.csrf_token));
      if(alive.current)navigate('week',selected);
    });
  }
  function vote(choice:Choice){
    if(!round||!next||round.state!=='open'||!round.eligible)return;
    const id=next.id;void act(async()=>{
      await apiRequest(prefix+'/'+round.id+'/votes/'+id,{method:'PUT',body:JSON.stringify({choice})},me!.csrf_token);
      await loadRound(round.id);if(alive.current)setLastVote(id);
    });
  }
  const [detail,setDetail]=useState(false);
  const dragged=useRef(false);
  const next=round?.recipes.find(recipe=>!round.own_votes[recipe.id]);
  const upcoming=round?.recipes.find(recipe=>recipe.id!==next?.id&&!round.own_votes[recipe.id]);
  const playing=round?.state==='open'&&round.eligible&&next&&!creating;
  // The home screen app has no browser bar: let the status bar continue the dark photo.
  const visible=useNavigation().destination==='discover';const immersive=!!playing&&visible;
  useEffect(()=>{
    if(!immersive)return;
    const meta=document.createElement('meta');meta.name='theme-color';meta.content='#1f0b05';document.head.prepend(meta);
    return()=>meta.remove();
  },[immersive]);
  function pointerDown(event:PointerEvent){
    if(event.button!==0||!event.isPrimary||busy)return;
    dragged.current=false;
    gesture.current={x:event.clientX,y:event.clientY,id:event.pointerId};
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function direction(dx:number,dy:number):Choice|null{
    if(Math.max(Math.abs(dx),Math.abs(dy))<60)return null;
    if(Math.abs(dx)>Math.abs(dy)*1.25)return dx>0?'yes':'no';
    if(Math.abs(dy)>Math.abs(dx)*1.25)return dy<0?'favorite':'maybe';
    return null;
  }
  function pointerMove(event:PointerEvent<HTMLButtonElement>){
    const start=gesture.current;
    if(!start||start.id!==event.pointerId)return;
    const dx=event.clientX-start.x,dy=event.clientY-start.y;
    if(Math.hypot(dx,dy)>9)dragged.current=true;
    const card=event.currentTarget;
    if(!matchMedia('(prefers-reduced-motion: reduce)').matches)
      card.style.transform=`translate(${dx*.32}px,${dy*.32}px) rotate(${dx*.035}deg)`;
    const choice=direction(dx,dy);
    card.querySelector('output')!.textContent=choice?t(`discover.${choice}`):'';
  }
  function pointerEnd(event:PointerEvent<HTMLButtonElement>){
    const start=gesture.current;
    if(!start||start.id!==event.pointerId)return;
    gesture.current=null;
    event.currentTarget.style.transform='';
    event.currentTarget.querySelector('output')!.textContent='';
    if(event.type==='pointercancel')return;
    const choice=direction(event.clientX-start.x,event.clientY-start.y);
    if(choice){dragged.current=true;vote(choice);}
  }
  const undo=lastVote&&round?.state==='open'&&<button className="icon-button undo-vote" aria-label={t('discover.undo')} title={t('discover.undo')} disabled={busy}
    onClick={()=>void act(async()=>{await apiRequest(prefix+'/'+round.id+'/votes/'+lastVote,{method:'DELETE'},me!.csrf_token);await loadRound(round.id);if(alive.current)setLastVote(null);})}><Icon name="undo"/></button>;
  const count=round?Object.keys(round.own_votes).length+1:0;
  const actions=<div className="vote-actions">{choices.map(choice=>
    <button key={choice} disabled={busy} onClick={()=>{setDetail(false);vote(choice);}} data-choice={choice}>
      <span><Icon name={choice==='favorite'?'fav':choice} size={26}/></span>{t(choice==='no'?'discover.skip':`discover.${choice}`)}
    </button>)}</div>;
  const matched=results?.progress.complete&&results.items.some(item=>item.status==='matched');
  const fillable=results?.progress.complete&&results.items.some(item=>item.status==='matched'||item.status==='manual');
  return <section className="discover-view" aria-labelledby="discover-title">
    {!playing&&<div className="section-heading"><h2 id="discover-title">{t('discover.title')}</h2>{undo}</div>}
    {error!==null && <p role="alert">{errorText(error)} <button onClick={()=>{setVersion(v=>v+1);setRoundVersion(v=>v+1);}}>{t('actions.retry')}</button></p>}
    {loading && <p role="status">{t('library.loading')}</p>}
    {playing&&<div className="deck">
      <div className="deck-heading">
        <progress value={count} max={round.recipes.length} aria-label={t('discover.counter',{index:count,total:round.recipes.length})}/>
        <h2 id="discover-title">{t('discover.title')}</h2>
        <span>{count} / {round.recipes.length}</span>
        {undo}
        <button className="icon-button" title={t('discover.chooseRound')} aria-label={t('discover.chooseRound')}
          onClick={()=>document.getElementById('active-round')?.focus()}><Icon name="sliders" size={20}/></button>
      </div>
      <div className="card-stack">{upcoming?.thumbnail_url&&<img key={upcoming.id} className="upcoming" src={upcoming.thumbnail_url} alt="" draggable={false}/>}
      <button key={next.id} className="discovery-card" aria-describedby="gesture-hint" title={t('discover.details')}
        onClick={e=>{if(!e.detail||!dragged.current)setDetail(true);}}
        onPointerDown={pointerDown} onPointerMove={pointerMove} onPointerUp={pointerEnd} onPointerCancel={pointerEnd}>
        <RecipePhoto url={next.thumbnail_url} title={next.title} decorative/>
        <span className="dish-caption">
          <span className="dish-tag">{next.emojis.slice(0,3).join(' ')} {next.tags[0]}</span>
          <span className="dish-title" aria-live="polite">{next.title}</span>
          <KeyFacts minutes={next.total_min} nutrition={next.nutrition}/>
          {next.nutrition.status!=='complete'&&<span className="dish-warning">{t(next.nutrition.status==='needs_review'?'nutrition.review':next.nutrition.status==='partial'?'nutrition.partialDay':'nutrition.unknown')}</span>}
          <span className="details-icon"><Icon name="info"/><span className="sr">{t('discover.details')}</span></span>
        </span>
        <output aria-hidden="true"/>
      </button></div>
      {actions}
      {detail&&<Sheet title={next.title} onClose={()=>setDetail(false)}>
        <KeyFacts minutes={next.total_min} nutrition={next.nutrition}/>
        <div className="tags">{next.tags.map(tag=><span key={tag}>{tag}</span>)}{next.manual_tags?.map(tag=><span key={tag}>{t(`nutrition.manual.${tag}`)}</span>)}</div>
        <p>{next.servings===null?t('library.unknownServings'):t('servings',{count:Number(next.servings)})}</p>
        {next.active_min!=null&&<p>{t('library.activeTime',{time:t('time.minutes',{count:next.active_min})})}</p>}
        <NutritionSummary value={next.nutrition} details/>
        <PinnedDetails key={next.id} household={selected} round={round.id} recipe={next.id}/>
        {actions}
      </Sheet>}
    </div>}
    {round&&!playing&&!creating&&<>
      <p className="muted">{t('discover.round',{date:formatDate(round.week_start,language)})}</p>
      {round.eligible&&!next&&round.state==='open'&&!results?.progress.complete&&<div className="saved"><h3>{t('discover.waiting')}</h3><p>{t('discover.waitingHint')}</p></div>}
      <div className="round-results">{matched&&<p className="cheer" role="status"><Icon name="spark"/>{t('discover.match')}</p>}{fillable&&<><button className="fill-week" disabled={busy} onClick={fillWeek}><Icon name="week" size={19}/> {t('fill.action')}</button><p className="muted">{t('fill.hint')}</p></>}<h3>{t('discover.results')}</h3>
        {!results?.progress.complete ? <p>{t('discover.pending')}</p> : <ul>{results.items.map(item=><li key={item.recipe_id} className={item.status==='matched'?'matched':undefined}><strong>{round.recipes.find(recipe=>recipe.id===item.recipe_id)?.title}</strong><p>{item.status && t(`discover.status.${item.status}`)}</p>{item.score!==null && <p>{t('discover.score',{score:formatNumber(item.score,language)})}</p>}</li>)}</ul>}
      </div>
    </>}
    {!creating&&!loading && !summaries.length && <div className="empty-library"><h3>{t('discover.empty')}</h3><p>{t('discover.emptyHint')}</p></div>}
    {!loading && <button className="new-round" onClick={()=>{scrollPage(0);setCreating(value=>!value);}}>{t(creating?'discover.cancel':'discover.start')}</button>}
    {creating && <RoundForm household={selected} csrf={me!.csrf_token} members={members} initialWeek={initialWeek} onCreated={created}/>}
    {!!summaries.length && <div className="round-selector"><label htmlFor="active-round">{t('discover.chooseRound')}</label><select disabled={busy} id="active-round" value={roundId} onChange={event=>{setRoundId(event.target.value);setError(null);scrollPage(0);}}>{summaries.map(value=><option key={value.id} value={value.id}>{t('discover.round',{date:formatDate(value.week_start,language)})} · {t(`discover.${value.state}`)}</option>)}</select></div>}
    {roundId && !round && !error && <p role="status">{t('library.loading')}</p>}
    {round && <div className="voting-round">
      {playing&&<h3>{t('discover.round',{date:formatDate(round.week_start,language)})}</h3>}
      <p className="round-progress" role="status">{t('discover.progress',{cast:round.progress.cast,total:round.progress.total})}</p><p className="muted">{t('discover.privacy')}</p>
      <button className="secondary" disabled={busy} onClick={()=>void act(()=>loadRound(round.id))}>{t('discover.refresh')}</button>
      {round.state==='closed' ? <p className="notice">{t('discover.closedHint')}</p> : <>
        <details className="participant-editor" open={editing} onToggle={event=>setEditing(event.currentTarget.open)}><summary>{t('discover.editVoters')}</summary><form onSubmit={event=>{event.preventDefault();void act(async()=>{await apiRequest(prefix+'/'+round.id,{method:'PATCH',body:JSON.stringify({expected_revision:round.revision,membership_ids:voterIds})},me!.csrf_token);await loadRound(round.id);if(alive.current)setEditing(false);});}}>
          <fieldset><legend>{t('discover.voters')}</legend>{members.map(member=><label key={member.membership_id}><input type="checkbox" checked={voterIds.includes(member.membership_id)} onChange={e=>setVoterIds(previous=>toggle(previous,member.membership_id,e.target.checked))}/>{t('discover.selectVoter',{login:member.login})}</label>)}</fieldset><button disabled={busy}>{t('discover.saveVoters')}</button>
        </form></details>
        {!round.eligible ? <p>{t('discover.notVoter')}</p> : next ? <>
          <p id="gesture-hint" className="muted">{t('discover.gestures')}</p>
          {!creating&&<button className="secondary" onClick={()=>{document.querySelector<HTMLButtonElement>('.discovery-card')?.focus();scrollPage(0);}}>{t('discover.gather')}</button>}
        </> : null}
      </>}
      <ul className="own-choices">{round.recipes.filter(recipe=>round.own_votes[recipe.id]).map(recipe=><li key={recipe.id}><p>{t('discover.ownChoice',{title:recipe.title,choice:t(`discover.${round.own_votes[recipe.id]}`)})}</p>{round.state==='open' && round.eligible && <button className="secondary" disabled={busy} onClick={()=>void act(async()=>{await apiRequest(prefix+'/'+round.id+'/votes/'+recipe.id,{method:'DELETE'},me!.csrf_token);await loadRound(round.id);if(alive.current)setLastVote(null);})}>{t('discover.editChoice',{title:recipe.title})}</button>}</li>)}</ul>
      {round.state==='open' && results?.progress.complete && <button disabled={busy} onClick={()=>void act(async()=>{await apiRequest(prefix+'/'+round.id+'/close',{method:'POST',body:JSON.stringify({expected_revision:round.revision})},me!.csrf_token);await loadRound(round.id);if(alive.current)setLastVote(null);})}>{t('discover.close')}</button>}
    </div>}
  </section>;
}
