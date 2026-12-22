import {useEffect,useId,useRef,useState} from 'react';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {useSession} from '../account/SessionContext';

export function localMinute(instant:string,timezone:string){
 const parts=new Intl.DateTimeFormat('en-CA',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(instant));
 const part=(type:string)=>parts.find(value=>value.type===type)!.value;
 return `${part('year')}-${part('month')}-${part('day')}T${part('hour')}:${part('minute')}`;
}

export function localInput(instant:string,timezone:string){
 const second=new Intl.DateTimeFormat('en-CA',{timeZone:timezone,second:'2-digit'}).formatToParts(new Date(instant)).find(value=>value.type==='second')!.value.padStart(2,'0');
 const fraction=/\.([0-9]+)/.exec(instant)?.[1].slice(0,3).replace(/0+$/,'');
 return localMinute(instant,timezone)+':'+second+(fraction?'.'+fraction:'');
}

export function TimestampField({label,initial,required=false,onChange}:{label:string;initial:string|null;required?:boolean;onChange:(instant:string|null,valid:boolean)=>void}){
 const {t}=useI18n();const {me,selected,clear}=useSession();const timezone=me!.households.find(value=>value.id===selected)!.timezone;
 const id=useId();const [local,setLocal]=useState(()=>initial?localInput(initial,timezone):'');const [choice,setChoice]=useState(initial??'');const dirty=useRef(false);
 const [choices,setChoices]=useState<string[]>([]);const [pending,setPending]=useState(false);const [error,setError]=useState<unknown>(null);
 const change=useRef(onChange);change.current=onChange;const selectedChoice=useRef(choice);selectedChoice.current=choice;
 useEffect(()=>{
  const controller=new AbortController();setError(null);setChoices([]);
  if(!dirty.current&&initial){setChoices([initial]);setChoice(initial);setPending(false);change.current(initial,true);return;}
  if(!local){setPending(false);change.current(null,!required);return;}
  if(!/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?$/.test(local)){change.current(null,false);return;}
  setPending(true);change.current(null,false);
  apiRequest<{timezone:string;choices:string[]}>(`/households/${selected}/local-time-options`,{method:'POST',signal:controller.signal,body:JSON.stringify({local_time:local})},me!.csrf_token)
   .then(result=>{if(controller.signal.aborted)return;setChoices(result.choices);
    const previous=result.choices.find(value=>new Date(value).getTime()===new Date(selectedChoice.current).getTime());
    const resolved=previous??(result.choices.length===1?result.choices[0]:'');setChoice(resolved);change.current(resolved||null,!!resolved);
    if(result.choices.length===0)setError(new ApiError(422,'NONEXISTENT_LOCAL_TIME'));
   },reason=>{if(!controller.signal.aborted){setError(reason);change.current(null,false);if(reason instanceof ApiError&&reason.status===401)clear();}})
   .finally(()=>{if(!controller.signal.aborted)setPending(false);});
  return()=>controller.abort();
 },[local,selected,me!.csrf_token,timezone,required]);
 return <div className="timestamp-field"><label htmlFor={id}>{t('shopping.zonedTime',{label,timezone})}</label>
  <input id={id} type="datetime-local" step="any" value={local} required={required} onChange={event=>{dirty.current=true;setLocal(event.target.value);}}
   onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_LOCAL_TIME'))} onInput={event=>event.currentTarget.setCustomValidity('')}/>
  {pending&&<p role="status">{t('shopping.resolvingTime')}</p>}
  {choices.length>1&&<label>{t('shopping.chooseOffset')}<select aria-label={t('shopping.chooseOffset')} value={choice} required onChange={event=>{setChoice(event.target.value);change.current(event.target.value||null,!!event.target.value);}}>
   <option value="">{t('shopping.chooseOffset')}</option>{choices.map(instant=><option key={instant} value={instant}>UTC{instant.slice(-6)}</option>)}</select></label>}
  {error!==null&&<p role="alert">{errorText(error)}</p>}
 </div>;
}
