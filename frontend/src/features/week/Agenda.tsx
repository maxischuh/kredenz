import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {apiRequest} from '../../api/client';
import type {components} from '../../api/schema';
import {BrandMark} from '../../BrandMark';
import {Icon} from '../../Icon';
import {Sheet} from '../../Sheet';
import {locales,useI18n} from '../../i18n';
import {formatDate} from '../../i18n/format';
import {RecipePhoto} from '../library/RecipePhoto';
import {PlannedRecipe} from './PlannedRecipe';
import {MealLog,type Food,type Outcome} from './CookingLog';
import {mealPortions} from './cookingDefaults';
import {slotKey,slotOrder} from './MealEditor';
import {partnerOf,sourceOf} from './arrange';
import {glide} from './glide';
import {useMealDrag} from './useMealDrag';

type Types=components['schemas'];
type Meal=Types['MealView'];
type Plan=Types['PlanView'];
type Props={
  offline:boolean; plan:Plan; recipes:Types['RecipeCard'][]; members:Types['MemberResult'][]; busy:boolean;
  root:string; foods:Food[]|null; outcomes:Outcome[]|null; batches:Types['ProductionSummary'][];
  onChanged:()=>void; edit:(meal:Meal|null,day:string)=>void; lock:(meal:Meal)=>void; remove:(meal:Meal)=>void;
  move:(meal:Meal,day:string)=>void;
};

// The list has no version ID. A title narrows the lookup but never establishes identity.
function usePhotos({plan,recipes,root}:Props){
  const [images,setImages]=useState<Map<string,string>>(new Map());
  const seen=useRef(new Set<string>());
  useEffect(()=>{
    const controller=new AbortController();
    const titles=new Set(plan.meals.filter(m=>m.recipe_version_id).map(m=>m.title));
    const candidates=recipes.filter(r=>r.thumbnail_url&&titles.has(r.title));
    async function resolve(){
      for(const card of candidates){
        if(controller.signal.aborted)return;
        const key=card.id+':'+card.revision;
        if(seen.current.has(key))continue;
        try{
          const detail=await apiRequest<Types['RecipeDetail']>(root+'/recipes/'+card.id,{signal:controller.signal});
          if(controller.signal.aborted)return;
          seen.current.add(key);
          const url=detail.thumbnail_url;
          if(url)setImages(prev=>new Map(prev).set(detail.recipe_version_id,url));
        }catch{if(controller.signal.aborted)return;} // Keep other artwork available.
      }
    }
    void resolve();
    return ()=>controller.abort();
  },[plan.meals,recipes,root]);
  return images;
}

export function Agenda(props:Props){
  const {plan,edit,foods,outcomes,batches,members}=props;
  // Recording what happened works without a connection, changing the plan does not.
  const busy=props.busy||props.offline;
  const {t,language}=useI18n();
  const images=usePhotos(props);
  const [expanded,setExpanded]=useState<string[]>([]);
  const [moving,setMoving]=useState<Meal|null>(null);
  const {list,row}=useMealDrag((id,day)=>{const meal=plan.meals.find(value=>value.id===id);if(meal)props.move(meal,day);});
  useLayoutEffect(glide,[plan.meals]);
  const days=Array.from({length:7},(_,i)=>{
    const date=new Date(plan.week_start+'T12:00:00Z');
    date.setUTCDate(date.getUTCDate()+i);
    return date.toISOString().slice(0,10);
  });
  const weekday=new Intl.DateTimeFormat(locales[language],{weekday:'short',timeZone:'UTC'});
  const dayName=(day:string)=>weekday.format(new Date(day+'T12:00:00Z')).replace(/\.$/,'');
  const editable=plan.state!=='superseded';
  const trades=(day:string)=>moving&&partnerOf(moving,day,plan.meals)?.title;
  return <>
    <div className="meal-list" ref={list}>
      {days.map(day=>{
        const meals=plan.meals.filter(m=>m.local_date===day).sort((a,b)=>slotOrder(a.slot)-slotOrder(b.slot));
        return <div key={day} className="day" data-day={day}>
          {!meals.length&&<div className="meal-row">
            <time dateTime={day}>{dayName(day)}<b>{Number(day.slice(-2))}</b></time>
            {editable?<button className="empty-day" aria-label={t('week.addOn',{date:formatDate(day,language)})} disabled={busy} onClick={()=>edit(null,day)}>
              <Icon name="plus" size={18}/>{t('week.addMeal')}
            </button>:<span className="muted">{t('week.noMeals')}</span>}
          </div>}
          {meals.map(meal=>{
            const open=expanded.includes(meal.id);
            const image=meal.recipe_version_id&&images.get(meal.recipe_version_id);
            const outcome=outcomes?.find(o=>o.event_id===meal.event_id);
            const movable=plan.state==='draft'&&!meal.locked;const source=sourceOf(meal,plan.meals);
            return <article className="planned-meal" key={meal.id} data-meal-id={meal.id}>
              <div className={'meal-row'+(movable&&!busy?' movable':'')} {...(movable&&!busy?row(meal.id,day):{})}>
                <time dateTime={day}>{dayName(day)}<b>{Number(day.slice(-2))}</b></time>
                <h4><button className="meal-toggle" aria-expanded={open} onClick={()=>setExpanded(old=>open?old.filter(id=>id!==meal.id):[...old,meal.id])}>
                  {image?<RecipePhoto url={image} title={meal.title} decorative/>:<span className="meal-symbol"><BrandMark size={24}/></span>}
                  <span>{meal.title}<small>{slotKey(meal.slot)?t(slotKey(meal.slot)!):meal.slot}{source&&' · '+t('week.leftoversOf',{day:dayName(source.local_date)})} · {t('servings',{count:Number(mealPortions(meal))})}</small>
                    {meal.locked&&<small className="meal-lock"><Icon name="lock" size={13}/>{t('week.locked')}</small>}
                  </span>
                  {!movable&&<Icon name={open?'down':'next'} size={17}/>}
                </button></h4>
                {movable&&<button className="grip icon-button" disabled={busy} aria-label={t('week.move',{title:meal.title})} onClick={()=>setMoving(meal)}><Icon name="drag"/></button>}
              </div>
              {plan.state==='confirmed'&&foods&&outcome&&<MealLog root={props.root} plan={plan.id} onChanged={props.onChanged} expanded={open}
                meal={meal} batch={batches.find(batch=>batch.id===meal.production_id)} foods={foods} outcome={outcome}/>}
              <div hidden={!open} className="meal-detail">
                <ul>{meal.diners.map((diner,index)=><li key={index}>{diner.membership_id?members.find(member=>member.membership_id===diner.membership_id)?.login??t('week.formerMember'):diner.guest_key} · {t('servings',{count:Number(diner.portions)})}</li>)}</ul>
                {open&&meal.recipe_version_id&&<PlannedRecipe root={props.root} plan={plan.id} version={meal.recipe_version_id}/>}
                {editable&&<div className="meal-controls">
                  <button className="secondary" disabled={busy} onClick={()=>edit(meal,day)}>{t('week.editMeal')}</button>
                  <button className="secondary" disabled={busy} onClick={()=>props.lock(meal)}>{t(meal.locked?'week.unlock':'week.lock',{title:meal.title})}</button>
                  <button className="secondary remove" disabled={busy||meal.locked} onClick={()=>props.remove(meal)}>{t('week.removeMeal',{title:meal.title})}</button>
                </div>}
              </div>
            </article>;
          })}
        </div>;
      })}
    </div>
    {moving&&<Sheet title={t('week.move',{title:moving.title})} onClose={()=>setMoving(null)}>
      {days.map(day=><button key={day} disabled={busy||day===moving.local_date} className="day-option"
        onClick={()=>{props.move(moving,day);setMoving(null);}}>{dayName(day)} · {formatDate(day,language)}{trades(day)&&<small>{t('week.trades',{title:trades(day)!})}</small>}</button>)}
    </Sheet>}
  </>;
}
