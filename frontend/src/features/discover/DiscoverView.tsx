import {useEffect,useState,type ReactNode} from 'react';
import {Icon,type SymbolName} from '../../Icon';
import {Sheet} from '../../Sheet';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {addDays,formatWeek,mondayForInstant,weekdayForInstant} from '../../i18n/format';
import {destinationHref,navigate,useNavigation} from '../../navigation';
import {scrollPage} from '../../page';
import {useSession} from '../account/SessionContext';
import {ErrorBox,useAction,useRead} from '../shopping/common';
import {openPlan,rememberFilled} from '../week/filled';
import {Deck,rangeText,VoteButtons,type Choice,type Round} from './Deck';
import {Matches,OwnChoices} from './Results';

type Week=components['schemas']['VotingWeek'];
type Member=components['schemas']['MemberResult'];
type Filled=components['schemas']['FilledPlan'];

/** Says whether a week still needs a decision, and shows cards only while it does. */
export function DiscoverView(){
  const {me,selected}=useSession();const {t,language}=useI18n();const action=useAction();
  const root=`/households/${selected}`;const timezone=me!.households.find(household=>household.id===selected)?.timezone??'Europe/Berlin';
  const [weeks]=useState(()=>{const monday=mondayForInstant(new Date(),timezone);return [monday,addDays(monday,7)];});
  // From Friday on people shop and cook for the week after.
  const [start,setStart]=useState(()=>weeks[weekdayForInstant(new Date(),timezone)>=4?1:0]);
  const [version,setVersion]=useState(0);const [options,setOptions]=useState(false);const [changing,setChanging]=useState('');
  const read=useRead<Week>(`${root}/rounds/week?week_start=${start}`,version);const members=useRead<Member[]>(root+'/members');
  const week=read.data,round=week?.round??null,plan=week?.plan??null;
  const voting=round?.status==='vote'&&round.state==='open'&&round.eligible&&plan?.state!=='confirmed';
  const path=round&&`${root}/rounds/${round.id}`;

  // The home screen app has no browser bar: let the status bar continue the dark photo.
  const visible=useNavigation().destination==='discover';const immersive=voting&&visible;
  useEffect(()=>{
    if(!immersive)return;
    const meta=document.createElement('meta');meta.name='theme-color';meta.content='#1f0b05';document.head.prepend(meta);
    return()=>meta.remove();
  },[immersive]);
  // The others vote on their own devices, so results arrive without a refresh button.
  useEffect(()=>{
    if(!visible||voting)return;
    const update=()=>{if(!document.hidden)setVersion(value=>value+1);};
    const timer=round?.status==='waiting'?window.setInterval(update,15000):undefined;
    document.addEventListener('visibilitychange',update);
    return()=>{window.clearInterval(timer);document.removeEventListener('visibilitychange',update);};
  },[visible,voting,round?.status]);

  function show(value:Round){read.setData(previous=>previous&&previous.week_start===value.week_start?{...previous,round:value}:previous);}
  function send(url:string,method:string,body?:object){return apiRequest<Round>(url,{method,...(body&&{body:JSON.stringify(body)})},me!.csrf_token);}
  function vote(recipe:string,choice:Choice|null){
    void action.run(async()=>{
      await send(`${path}/votes/${recipe}`,choice?'PUT':'DELETE',choice?{choice}:undefined);
      return apiRequest<Round>(path!);
    },value=>{setChanging('');show(value);if(value.status!=='vote')scrollPage(0);});
  }
  function begin(){void action.run(()=>send(root+'/rounds','POST',{week_start:start}),value=>{show(value);scrollPage(0);});}
  function more(){void action.run(()=>send(path+'/more','POST'),value=>{show(value);scrollPage(0);});}
  function takePart(ids:string[]){void action.run(()=>send(path!,'PATCH',{expected_revision:round!.revision,membership_ids:ids}),show);}
  function fill(){void action.run(()=>apiRequest<Filled>(path+'/plan',{method:'POST'},me!.csrf_token),value=>{rememberFilled(selected,value);navigate('week',selected);});}
  function choose(monday:string){setStart(monday);setOptions(false);scrollPage(0);}

  const editable=round?.state==='open'&&plan?.state!=='confirmed';
  const own=members.data?.find(member=>member.user_id===me!.user_id)?.membership_id;
  const amounts=<a href={destinationHref('admin')}>{t('discover.amounts')}</a>;
  const undo=editable&&round.eligible&&round.own_choices.length>0&&<button className="icon-button undo-vote" aria-label={t('discover.undo')} title={t('discover.undo')} disabled={action.busy}
    onClick={()=>vote(round.own_choices[0].recipe.id,null)}><Icon name="undo"/></button>;
  const picker=<div className="segments" role="group" aria-label={t('discover.week')}>{weeks.map((monday,index)=>
    <button key={monday} type="button" aria-pressed={monday===start} onClick={()=>choose(monday)}>{t(index?'discover.nextWeek':'discover.thisWeek')} <small>{formatWeek(monday,language)}</small></button>)}</div>;
  const changed=round?.own_choices.find(item=>item.recipe.id===changing);
  const results=round&&<><Matches round={round} household={selected}/><OwnChoices round={round} onChange={editable&&round.eligible?setChanging:undefined}/></>;
  const found=!!round?.groups.some(group=>group.found.length);

  function state():ReactNode{
    if(!week)return !read.error&&<p role="status">{t('library.loading')}</p>;
    if(plan)return <>
      <State icon="check" title={t('discover.set')} hint={t(plan.state==='confirmed'?'discover.setHint':'discover.draftHint')}>
        <button onClick={()=>{openPlan(selected,plan.id);navigate('week',selected);}}>{t('discover.openPlan')}</button>
        {start===weeks[0]&&<button className="secondary" onClick={()=>choose(weeks[1])}>{t('discover.planNext')}</button>}
        {plan.state==='draft'&&round?.more_available&&<button className="secondary" disabled={action.busy} onClick={more}>{t('discover.more')}</button>}
        {plan.state==='draft'&&round?.progress.complete&&found&&<button className="secondary" disabled={action.busy} onClick={fill}>{t('fill.refill')}</button>}
      </State>
      {round&&<details className="vote-record"><summary>{t('discover.record')}</summary>{results}</details>}
    </>;
    if(!round){
      const unusable=week.without_servings>0&&week.goals.some(goal=>goal.available<goal.needed);
      return <State icon="discover" title={t('discover.question')} hint={week.goals.length===0?t('discover.noGoals'):week.swipes.most===0?t('discover.noRecipes'):t('discover.startHint',{range:rangeText(week.swipes)})}>
        <ul className="goals">{week.goals.map(goal=><li key={goal.dish_type}><b>{goal.needed}</b> {t(goal.needed===1?`dish.${goal.dish_type}`:`discover.goal.${goal.dish_type}`)}</li>)}</ul>
        {week.swipes.most>0?<button disabled={action.busy} onClick={begin}>{t('discover.start')}</button>:week.goals.length>0&&<a href={destinationHref('library',selected)}>{t('library.back')}</a>}
        {unusable&&<p className="muted">{t('discover.withoutServings',{count:week.without_servings})}</p>}
        <p>{amounts}</p>
      </State>;
    }
    const names=members.data?.filter(member=>round.progress.waiting_for.includes(member.membership_id)).map(member=>member.login).join(', ')??'';
    return <>
      {!round.eligible&&round.state==='open'&&<p className="notice join">{t('discover.notVoter')} {own&&<button disabled={action.busy} onClick={()=>takePart([...round.membership_ids,own])}>{t('discover.join')}</button>}</p>}
      {round.status==='ready'?<State icon="spark" title={t('discover.match')} hint={t('discover.readyHint')}><button disabled={action.busy} onClick={fill}>{t('fill.action')}</button></State>
        :round.status==='short'?<State icon="discover" title={t('discover.short')} hint={t(round.more_available?'discover.shortHint':'discover.shortEnd')}>
          {round.more_available&&<button disabled={action.busy} onClick={more}>{t('discover.more')}</button>}
          {found&&<button className={round.more_available?'secondary':undefined} disabled={action.busy} onClick={fill}>{t('fill.some')}</button>}
        </State>
        :<State icon="clock" title={t(round.eligible?'discover.waiting':'discover.pending')} hint={t('discover.waitingFor',{names})}/>}
      {results}
    </>;
  }

  return <section className="discover-view" aria-labelledby="discover-title">
    {!voting&&<><div className="section-heading"><h2 id="discover-title">{t('discover.title')}</h2><div className="toolbar">{!plan&&undo}
      {editable&&!plan&&<button className="icon-button" title={t('discover.options')} aria-label={t('discover.options')} onClick={()=>setOptions(true)}><Icon name="sliders" size={20}/></button>}</div></div>{picker}</>}
    {read.error!=null&&<p role="alert">{errorText(read.error)} <button onClick={()=>setVersion(value=>value+1)}>{t('actions.retry')}</button></p>}
    <ErrorBox error={action.error}/>
    {voting?<Deck household={selected} round={round} busy={action.busy} undo={undo} onVote={vote} onOptions={()=>setOptions(true)}/>:state()}
    {options&&round&&<Sheet title={t('discover.options')} onClose={()=>setOptions(false)}>
      {picker}
      <fieldset><legend>{t('discover.voters')}</legend>{members.data?.map(member=>{
        const active=round.membership_ids.includes(member.membership_id);
        return <label key={member.membership_id}><input type="checkbox" checked={active} disabled={action.busy||active&&round.membership_ids.length===1}
          onChange={()=>takePart(active?round.membership_ids.filter(id=>id!==member.membership_id):[...round.membership_ids,member.membership_id])}/>{member.login}</label>;})}</fieldset>
      <p className="muted">{t('discover.gestures')}</p>
      <p>{amounts}</p>
    </Sheet>}
    {changed&&<Sheet title={changed.recipe.title} onClose={()=>setChanging('')}><VoteButtons busy={action.busy} current={changed.choice} onVote={choice=>vote(changed.recipe.id,choice)}/></Sheet>}
  </section>;
}

function State({icon,title,hint,children}:{icon:SymbolName;title:string;hint:string;children?:ReactNode}){
  return <div className="week-state"><Icon name={icon} size={30}/><div role="status"><h3>{title}</h3><p>{hint}</p></div>{children}</div>;
}
