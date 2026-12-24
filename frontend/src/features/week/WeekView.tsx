import {Agenda} from './Agenda';
import {Icon} from '../../Icon';
import {useEffect,useMemo,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {formatDate,formatNumber,mondayForInstant} from '../../i18n/format';
import {scrollPage} from '../../page';
import {destinationHref} from '../../navigation';
import {useConnection} from '../../offline/connection';
import {NeedsConnection} from '../../offline/OfflineStatus';
import {projectBatches,projectFoods,projectOutcomes} from '../../offline/projection';
import {useActions,useUntilRead} from '../../offline/useActions';
import {useSession} from '../account/SessionContext';
import {PersonalNutrition} from '../nutrition/PersonalNutrition';
import {useRead} from '../shopping/common';
import {LeftoverWarnings,Leftovers,type Food,type Outcome} from './CookingLog';
import {MealEditor} from './MealEditor';
import {VariantsPanel} from './variants/VariantsPanel';
import {randomUUID} from '../../uuid';
import {SharedParts} from './SharedParts';
import {applied,bodyOf,rearranged,stillFits,type Change} from './arrange';
import {rememberPlaces} from './glide';
import {filledPlan,gapsFor} from './filled';

type Summary=components['schemas']['PlanSummary'];
type Plan=components['schemas']['PlanView'];
type Member=components['schemas']['MemberResult'];
type Meal=components['schemas']['MealView'];
type Body=components['schemas']['MealInput'];
type Card=components['schemas']['RecipeCard'];
type Batch=components['schemas']['ProductionSummary'];
type Round=components['schemas']['RoundSummary'];
type Listing=components['schemas']['RecipeList'];

type Queue={latest:Plan|null;unsaved:Change[];saving:Promise<void>;failures:number};
const newQueue=():Queue=>({latest:null,unsaved:[],saving:Promise.resolve(),failures:0});
/** Plans with changes still on their way. They outlive the page, so leaving the week loses nothing. */
const leaving=new Map<string,Promise<void>>();

export function WeekView(){
  const {me,selected,clear,refresh}=useSession();const {t,language}=useI18n();const prefix=`/households/${selected}`;
  const [summaries,setSummaries]=useState<Summary[]>([]);const [planId,setPlanId]=useState(()=>filledPlan(selected));const [stored,setStored]=useState<Plan|null>(null);
  // Changes to a draft show at once and are saved one after the other. `latest` is what the server last returned.
  const queue=useRef(newQueue());const [changes,setChanges]=useState<Change[]>([]);
  const plan=useMemo(()=>stored&&changes.reduce(applied,stored),[stored,changes]);
  function setPlan(value:Plan){queue.current.latest=value;setStored(value);}
  const [members,setMembers]=useState<Member[]>([]);const [recipes,setRecipes]=useState<Card[]>([]);const [cursor,setCursor]=useState<string|null>(null);
  const [storedBatches,setBatches]=useState<Batch[]>([]);const [rounds,setRounds]=useState<Round[]>([]);
  const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false);const busyRef=useRef(false);const alive=useRef(true);
  const [error,setError]=useState<unknown>(null);const [version,setVersion]=useState(0);
  const [creating,setCreating]=useState(false);const [week,setWeek]=useState(()=>mondayForInstant(new Date(),me?.households.find(h=>h.id===selected)?.timezone??'Europe/Berlin'));
  const [roundId,setRoundId]=useState('');const [editor,setEditor]=useState<{meal:Meal|null;key:string;day:string}|null>(null);
  const selfId=members.find(member=>member.user_id===me?.user_id)?.membership_id??null;
  const [actual,setActual]=useState(0);const recorded=actual+version;
  const storedFoods=useRead<Food[]>(prefix+'/cooking/finished-food',recorded);
  const storedOutcomes=useRead<Outcome[]>(plan?.state==='confirmed'?`${prefix}/plans/${plan.id}/outcomes`:null,recorded);
  // Entries still waiting on this device already count, so the next one builds on them.
  const {reach,epoch}=useConnection();const offline=reach==='offline';const {rows:saved}=useActions();
  const forBatches=useUntilRead(saved,storedBatches),forFoods=useUntilRead(saved,storedFoods.data),forOutcomes=useUntilRead(saved,storedOutcomes.data);
  const batches=projectBatches(storedBatches,forBatches);
  const foods={...storedFoods,data:storedFoods.data&&projectFoods(storedFoods.data,forFoods)};
  const outcomes={...storedOutcomes,data:storedOutcomes.data&&projectOutcomes(storedOutcomes.data,forOutcomes)};
  const shown=useRef({overview:'',plan:''});
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  function failed(reason:unknown){
    if(!alive.current)return;setError(reason);
    if(reason instanceof ApiError&&reason.status===401)clear();
    if(reason instanceof ApiError&&reason.status===404)void refresh().catch(()=>{});
  }
  useEffect(()=>{
    // Reading again after a reconnect replaces values in place, so open forms keep their input.
    const key=selected+':'+version;if(shown.current.overview!==key){shown.current.overview=key;setLoading(!summaries.length);}
    const controller=new AbortController();setError(null);
    Promise.all([apiRequest<Summary[]>(prefix+'/plans',{signal:controller.signal}),apiRequest<Member[]>(prefix+'/members',{signal:controller.signal}),
      apiRequest<Batch[]>(prefix+'/productions',{signal:controller.signal}),apiRequest<Round[]>(prefix+'/rounds',{signal:controller.signal})]).then(([plans,people,productions,votes])=>{
      if(controller.signal.aborted)return;
      setSummaries(plans);setMembers(people);setBatches(productions);setRounds(votes);
      setPlanId(previous=>plans.some(value=>value.id===previous)?previous:plans[0]?.id??'');
    },reason=>{if(!controller.signal.aborted)failed(reason);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    // Only the meal editor needs the recipe choices, so the plan never waits for them.
    apiRequest<Listing>(prefix+'/recipes?limit=100',{signal:controller.signal}).then(collection=>{
      if(!controller.signal.aborted){setRecipes(collection.items);setCursor(collection.next_cursor);}
    },reason=>{if(!controller.signal.aborted&&!(reason instanceof ApiError&&reason.status===0))failed(reason);});
    return()=>controller.abort();
  },[selected,version,epoch]);
  useEffect(()=>{
    // The same plan stays visible while it is read again; what is still being saved counts more.
    if(shown.current.plan!==planId){shown.current.plan=planId;queue.current=newQueue();setStored(null);setChanges([]);}
    if(!planId)return;const controller=new AbortController();
    // Someone who left right after a change finds it saved on the way back.
    Promise.resolve(leaving.get(planId)).then(()=>apiRequest<Plan>(prefix+'/plans/'+planId,{signal:controller.signal})).then(value=>{
      const {latest,unsaved}=queue.current;if(!controller.signal.aborted&&!unsaved.length&&!(latest&&latest.revision>value.revision))setPlan(value);
    },reason=>{if(!controller.signal.aborted)failed(reason);});
    return()=>controller.abort();
  },[planId,version,epoch]);
  async function run(action:()=>Promise<unknown>,propagate=false){
    if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);
    try{
      // Never confirm or build on a plan whose last change was just taken back.
      const {failures}=queue.current;await queue.current.saving;if(queue.current.failures===failures)await action();
    }catch(reason){if(propagate)throw reason;failed(reason);}finally{busyRef.current=false;if(alive.current)setBusy(false);}
  }
  async function accept(value:Plan){
    if(!alive.current)return;
    shown.current.plan=value.id;setPlanId(value.id);setPlan(value);setEditor(null);await refreshOverview();
  }
  async function refreshOverview(){
    try{
      const [plans,productions]=await Promise.all([apiRequest<Summary[]>(prefix+'/plans'),apiRequest<Batch[]>(prefix+'/productions')]);
      if(alive.current){setSummaries(plans);setBatches(productions);}
    }catch(reason){failed(reason);}
  }
  // Recording what happened changes productions, finished food and outcomes but
  // not the plan, so open forms and the selected plan stay in place.
  function actualChanged(){
    setActual(value=>value+1);
    apiRequest<Batch[]>(prefix+'/productions').then(value=>{if(alive.current)setBatches(value);},failed);
  }
  function create(event:FormEvent){
    event.preventDefault();void run(async()=>{
      if(!/^\d{4}-\d{2}-\d{2}$/.test(week)||new Date(week+'T12:00:00Z').getUTCDay()!==1)throw new ApiError(422,'INVALID_WEEK_START');
      const value=await apiRequest<Plan>(prefix+'/plans',{method:'POST',body:JSON.stringify({week_start:week,meals:[],round_id:roundId||null})},me!.csrf_token);
      await accept(value);if(alive.current)setCreating(false);
    });
  }
  const [lastMove,setLastMove]=useState<{plan:string;title:string;date:string;back:Change}|null>(null);
  useEffect(()=>{if(!lastMove)return;const timer=window.setTimeout(()=>setLastMove(null),9_000);return()=>window.clearTimeout(timer);},[lastMove]);
  const [variants,setVariants]=useState(false);
  function edit(meal:Meal|null,day:string){
    setEditor({meal,day,key:randomUUID()});
    scrollPage(0);
  }
  function move(meal:Meal,day:string){
    if(!plan||plan.state!=='draft'||meal.locked||day===meal.local_date)return;
    const moved=rearranged(plan,meal,day);
    change({meals:moved.map(bodyOf)});
    setLastMove({plan:plan.id,title:meal.title,date:day,back:{meals:moved.map(value=>bodyOf(plan.meals.find(before=>before.id===value.id)!))}});
  }
  function change(next:Change){
    // Changing a confirmed plan creates a new draft with other meals, so that waits for the answer.
    if(!plan||plan.state!=='draft'){void run(()=>patch(next));return;}
    const mine=queue.current;const id=plan.id;const path=prefix+'/plans/'+id;
    const here=()=>alive.current&&queue.current===mine;const show=()=>{if(here()){setStored(mine.latest);setChanges([...mine.unsaved]);}};
    rememberPlaces();setLastMove(null);setError(null);mine.unsaved.push(next);show();
    mine.saving=mine.saving.then(async()=>{
      // An earlier change failed and took the ones after it along.
      if(mine.unsaved[0]!==next)return;
      const before=mine.latest!;
      const send=(base:Plan)=>apiRequest<Plan>(path,{method:'PATCH',body:JSON.stringify({expected_revision:base.revision,...next})},me!.csrf_token);
      try{
        mine.latest=await send(before).catch(async reason=>{
          if(!(reason instanceof ApiError&&reason.code==='STALE_REVISION'))throw reason;
          // Someone else saved something. That only matters if it touched the same meals.
          const fresh=await apiRequest<Plan>(path);if(!stillFits(next,before,fresh))throw new ApiError(409,'PLAN_CHANGED');
          return send(fresh);
        });
        mine.unsaved.shift();show();if(here()&&!mine.unsaved.length)void refreshOverview();
      }catch(reason){
        mine.latest=await apiRequest<Plan>(path).catch(()=>before);mine.unsaved=[];mine.failures+=1;
        if(here()){rememberPlaces();show();setLastMove(null);failed(reason);}
      }
    });
    const {saving}=mine;leaving.set(id,saving);void saving.finally(()=>{if(leaving.get(id)===saving)leaving.delete(id);});
  }
  async function patch(changes:Record<string,unknown>){
    const plan=queue.current.latest;if(!plan)return;setLastMove(null);
    const value=await apiRequest<Plan>(prefix+'/plans/'+plan.id,{method:'PATCH',body:JSON.stringify({expected_revision:plan.revision,...changes})},me!.csrf_token);
    await accept(value);
    return value;
  }
  return <section className="week-view" aria-labelledby="week-title">
    <div className="section-heading"><h2 id="week-title">{t('week.title')}</h2>
      {!editor&&!!summaries.length&&<div className="toolbar">
        <button className="icon-button" disabled={busy} aria-label={t('week.reload')} onClick={()=>setVersion(value=>value+1)}><Icon name="reset" size={19}/></button>
        <button className="secondary" disabled={busy||offline} onClick={()=>setCreating(value=>!value)}>{t(creating?'week.cancel':'week.new')}</button>
      </div>}</div>
    {error!==null&&<p role="alert">{errorText(error)} <button onClick={()=>setVersion(value=>value+1)}>{t('actions.retry')}</button></p>}
    {loading&&<p role="status">{t('library.loading')}</p>}
    {editor&&plan?<>
      {plan.state==='confirmed'&&<p className="notice">{t('week.newDraftHint')}</p>}
      <MealEditor key={editor.key} household={selected} week={plan.week_start} initialDay={editor.day} members={members} recipes={recipes} batches={batches} meals={plan.meals} initial={editor.meal} selfId={selfId} busy={busy}
        onSave={(body:Body)=>run(()=>patch({meals:[body]}),true)} onCancel={()=>setEditor(null)} hasMore={!!cursor} onMore={()=>void run(async()=>{
          if(!cursor)return;const value=await apiRequest<Listing>(prefix+'/recipes?limit=100&cursor='+encodeURIComponent(cursor));
          if(alive.current){setRecipes(previous=>[...previous,...value.items]);setCursor(value.next_cursor);}
        })}/>
    </>:<>
      {!loading&&!creating&&!summaries.length&&<div className="empty-library"><h3>{t('week.empty')}</h3><p>{t('week.emptyHint')}</p></div>}
      {!loading&&!summaries.length&&<button className="new-round" disabled={offline} onClick={()=>setCreating(value=>!value)}>{t(creating?'week.cancel':'week.new')}</button>}
      {creating&&<form className="round-form" onSubmit={create}>
        <label htmlFor="plan-week">{t('week.beginning')}</label><input id="plan-week" type="date" value={week} required onChange={event=>{setWeek(event.target.value);setRoundId('');}} onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_WEEK_START'))} onInput={event=>event.currentTarget.setCustomValidity('')}/>
        <label htmlFor="plan-round">{t('week.round')}</label><select id="plan-round" value={roundId} onChange={event=>setRoundId(event.target.value)}><option value="">{t('week.manual')}</option>{rounds.filter(value=>value.week_start===week).map(value=><option key={value.id} value={value.id}>{t('discover.round',{date:formatDate(value.week_start,language)})} · {t(`discover.${value.state}`)}</option>)}</select>
        <button disabled={busy||offline}>{t('week.create')}</button>
      </form>}
      {!!summaries.length&&<div className="round-selector"><label htmlFor="active-plan">{t('week.choose')}</label><select disabled={busy} id="active-plan" value={planId} onChange={event=>setPlanId(event.target.value)}>{summaries.map(value=><option key={value.id} value={value.id}>{t('week.planLabel',{date:formatDate(value.week_start,language),state:t(`week.${value.state}`)})}</option>)}</select></div>}
      {(foods.error??outcomes.error)!==null&&<p role="alert">{errorText(foods.error??outcomes.error)}</p>}
      {foods.data&&<LeftoverWarnings foods={foods.data} batches={batches}/>}
      {planId&&!plan&&!error&&<p role="status">{t('library.loading')}</p>}
      {plan&&<div className="weekly-plan">
        <h3 className="sr">{t('week.planLabel',{date:formatDate(plan.week_start,language),state:t(`week.${plan.state}`)})}</h3>
        <p className="week-total">{t('week.total',{servings:t('servings',{count:Number(plan.total_servings)})})}{new Set(plan.meals.map(meal=>meal.local_date)).size===7&&<> · <span>{t('week.filled')}</span></>}</p>
        {plan.state==='draft'&&plan.based_on_plan_id&&<p className="notice">{t('week.newDraftHint')}</p>}
        {plan.state==='draft'&&lastMove?.plan===plan.id&&
          <div className="move-notice" role="status"><span>{t('week.moved',{title:lastMove.title,date:formatDate(lastMove.date,language)})}</span>
            <button disabled={busy||offline} onClick={()=>change(lastMove.back)}>{t('actions.undo')}</button>
          </div>}
        {plan.state==='draft'&&gapsFor(plan.id).length>0&&<div className="notice week-gaps" role="status"><p>{t('fill.gaps')}</p><ul>{gapsFor(plan.id).map(gap=><li key={gap.dish_type}>{t(`fill.gap.${gap.dish_type}`,{count:gap.missing})}</li>)}</ul><a href={destinationHref('discover',selected)}>{t('fill.again')}</a></div>}
        <Agenda plan={plan} offline={offline} recipes={recipes} members={members} busy={busy} root={prefix}
          foods={foods.data} outcomes={outcomes.data} batches={batches} onChanged={actualChanged} edit={edit} move={move}
          lock={meal=>change({locks:{[meal.id]:!meal.locked}})}
          remove={meal=>change({removed_meal_ids:[meal.id]})}/>
        {/* Results of a change stand below the days, so they never push them around. */}
        {!offline&&<SharedParts root={prefix} planId={plan.id} revision={stored!.revision}/>}
        {!!plan.conflicts.length&&<div className="plan-conflicts"><h3>{t('week.conflicts')}</h3>{plan.conflicts.map((conflict,index)=><p className="notice" key={index}>{errorText(conflict)}</p>)}</div>}
        {plan.state!=='superseded'&&<button className="add-meal" disabled={busy||offline} onClick={()=>edit(null,plan.week_start)}><Icon name="plus" size={19}/>{t('week.addMeal')}</button>}
        {plan.state==='draft'&&<><p className="muted">{t('week.confirmHint')}</p><button disabled={busy||offline||plan.conflicts.some(conflict=>conflict.severity==='error')} onClick={()=>void run(async()=>{
          const value=await apiRequest<Plan>(prefix+'/plans/'+plan.id+'/confirm',{method:'POST',body:JSON.stringify({expected_revision:queue.current.latest!.revision})},me!.csrf_token);setLastMove(null);await accept(value);
        })}>{t('week.confirm')}</button></>}
        <details className="production-list"><summary>{t('week.production')}</summary>{plan.productions.map(production=><article key={production.production_id} className="production-summary">
          <h4>{plan.meals.find(meal=>meal.production_id===production.production_id)?.title??batches.find(batch=>batch.id===production.production_id)?.title??t('values.unknown')}</h4>
          <p>{t(plan.state==='draft'?'week.productionQuantity':'week.acceptedProductionQuantity',{servings:t('servings',{count:Number(production.servings)})})}</p>
          {plan.state!=='draft'&&batches.some(batch=>batch.id===production.production_id&&batch.yield_portions!==production.servings)&&<p>{t('week.liveProductionQuantity',{servings:t('servings',{count:Number(batches.find(batch=>batch.id===production.production_id)!.yield_portions)})})}</p>}
          <p>{production.scale_factor===null||production.base_servings===null?t('week.scaleUnknown'):t('week.scale',{factor:formatNumber(production.scale_factor,language,4),base:t('servings',{count:Number(production.base_servings)})})}</p>
          <p className="muted">{t('week.delta',{amount:t('servings',{count:Number(production.demand_delta)})})}</p>
          <p>{t('week.status',{status:production.match_status==='manual'?t('week.manuallyChosen'):t(`discover.status.${production.match_status}`)})}</p>
        </article>)}</details>
        {plan.state!=='superseded'&&<details className="alternatives" open={variants} onToggle={e=>setVariants(e.currentTarget.open)}><summary>{t('variants.title')}</summary><NeedsConnection><VariantsPanel key={'variants:'+plan.id} household={selected} csrf={me!.csrf_token} plan={plan} onApplied={accept}/></NeedsConnection></details>}
        {!offline&&<PersonalNutrition key={plan.id} household={selected} planId={plan.id} revision={plan.revision} csrf={me!.csrf_token}/>}
      </div>}
      {foods.data&&<Leftovers root={prefix} csrf={me!.csrf_token} onChanged={actualChanged} foods={foods.data} batches={batches}/>}
    </>}
  </section>;
}
