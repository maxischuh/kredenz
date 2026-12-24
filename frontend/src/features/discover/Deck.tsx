import {useRef,useState,type PointerEvent,type ReactNode} from 'react';
import {Icon} from '../../Icon';
import {Sheet} from '../../Sheet';
import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {KeyFacts} from '../library/KeyFacts';
import {NutritionSummary} from '../library/NutritionSummary';
import {RecipePhoto} from '../library/RecipePhoto';
import {PinnedDetails} from './PinnedDetails';

export type Round=components['schemas']['RoundView'];
export type Choice=components['schemas']['OwnChoice']['choice'];
const choices:Choice[]=['no','maybe','favorite','yes'];

export function rangeText({least,most}:{least:number;most:number}){return least===most?String(most):`${least}–${most}`;}

export function VoteButtons({busy,current,onVote}:{busy:boolean;current?:Choice;onVote:(choice:Choice)=>void}){
  const {t}=useI18n();
  return <div className="vote-actions">{choices.map(choice=>
    <button key={choice} disabled={busy} aria-pressed={current&&current===choice} onClick={()=>onVote(choice)} data-choice={choice}>
      <span><Icon name={choice==='favorite'?'fav':choice} size={26}/></span>{t(choice==='no'?'discover.skip':`discover.${choice}`)}
    </button>)}</div>;
}

function direction(dx:number,dy:number):Choice|null{
  if(Math.max(Math.abs(dx),Math.abs(dy))<60)return null;
  if(Math.abs(dx)>Math.abs(dy)*1.25)return dx>0?'yes':'no';
  if(Math.abs(dy)>Math.abs(dx)*1.25)return dy<0?'favorite':'maybe';
  return null;
}

/** One card at a time. The server decides which card comes next and when the week is covered. */
export function Deck({household,round,busy,offline,undo,onVote,onWish,onOptions}:{household:string;round:Round;busy:boolean;offline:boolean;undo:ReactNode;onVote:(recipe:string,choice:Choice)=>void;onWish:()=>void;onOptions:()=>void}){
  const {t}=useI18n();const [detail,setDetail]=useState('');
  const gesture=useRef<{x:number;y:number;id:number}|null>(null);const dragged=useRef(false);
  const {recipe:next,dish_type:kind}=round.queue[0];const upcoming=round.queue[1]?.recipe;
  const voted=round.own_choices.length;
  function vote(choice:Choice){setDetail('');onVote(next.id,choice);}
  function pointerDown(event:PointerEvent){
    if(event.button!==0||!event.isPrimary||busy)return;
    dragged.current=false;
    gesture.current={x:event.clientX,y:event.clientY,id:event.pointerId};
    event.currentTarget.setPointerCapture(event.pointerId);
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
  return <div className="deck">
    <div className="deck-heading">
      <progress value={voted} max={voted+round.remaining.least} aria-label={t('discover.progress')}/>
      <div className="deck-title"><h2 id="discover-title">{t(`discover.goal.${kind as 'main'}`)}</h2>
        <span className="cards-left">{t('discover.left',{range:rangeText(round.remaining)})}</span></div>
      {undo}
      <button className="icon-button" title={t('wish.title')} aria-label={t('wish.title')} disabled={offline} onClick={onWish}><Icon name="search" size={20}/></button>
      <button className="icon-button" title={t('discover.options')} aria-label={t('discover.options')} onClick={onOptions}><Icon name="sliders" size={20}/></button>
    </div>
    <div className="card-stack">{upcoming?.thumbnail_url&&<img key={upcoming.id} className="upcoming" src={upcoming.thumbnail_url} alt="" draggable={false}/>}
    <button key={next.id} className="discovery-card" title={t('discover.details')}
      onClick={event=>{if(!event.detail||!dragged.current)setDetail(next.id);}}
      onPointerDown={pointerDown} onPointerMove={pointerMove} onPointerUp={pointerEnd} onPointerCancel={pointerEnd}>
      <RecipePhoto url={next.thumbnail_url} title={next.title} decorative/>
      <span className="dish-caption">
        <span className="dish-tag">{next.emojis.slice(0,3).join(' ')} {next.cuisine?t(`cuisine.${next.cuisine}`):next.tags[0]}</span>
        <span className="dish-title" aria-live="polite">{next.title}</span>
        <KeyFacts minutes={next.total_min} nutrition={next.nutrition}/>
        {next.nutrition.status!=='complete'&&<span className="dish-warning">{t(next.nutrition.status==='needs_review'?'nutrition.review':next.nutrition.status==='partial'?'nutrition.partialDay':'nutrition.unknown')}</span>}
        <span className="details-icon"><Icon name="info"/><span className="sr">{t('discover.details')}</span></span>
      </span>
      <output aria-hidden="true"/>
    </button></div>
    <VoteButtons busy={busy} onVote={vote}/>
    {detail===next.id&&<Sheet title={next.title} onClose={()=>setDetail('')}>
      <KeyFacts minutes={next.total_min} nutrition={next.nutrition}/>
      <div className="tags">{next.cuisine&&<span>{t(`cuisine.${next.cuisine}`)}</span>}{next.tags.map(tag=><span key={tag}>{tag}</span>)}{next.manual_tags?.map(tag=><span key={tag}>{t(`nutrition.manual.${tag}`)}</span>)}</div>
      <p>{next.servings===null?t('library.unknownServings'):t('servings',{count:Number(next.servings)})}</p>
      {next.active_min!=null&&<p>{t('library.activeTime',{time:t('time.minutes',{count:next.active_min})})}</p>}
      <NutritionSummary value={next.nutrition} details/>
      <PinnedDetails key={next.id} path={`/households/${household}/rounds/${round.id}/recipes/${next.id}`}/>
      <VoteButtons busy={busy} onVote={vote}/>
    </Sheet>}
  </div>;
}
