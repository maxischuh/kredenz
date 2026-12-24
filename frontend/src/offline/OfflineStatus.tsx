import {useState,type ReactNode} from 'react';
import {Icon} from '../Icon';
import {Sheet} from '../Sheet';
import {ApiError} from '../api/client';
import {errorText,useI18n,translate} from '../i18n';
import {formatTimestamp} from '../i18n/format';
import {useSession} from '../features/account/SessionContext';
import type {Destination} from '../navigation';
import type {Action} from './actions';
import {oldestCopy,useConnection} from './connection';
import {rebase} from './send';
import {addAction,discardAction} from './storage';
import {useActions} from './useActions';
import {useLate} from './useLate';

const shownBy:Record<Destination,RegExp>={week:/^\/(?:plans|productions$|cooking|members)/,discover:/^\/rounds/,library:/^\/recipes$/,shopping:/^$/,account:/^$/,admin:/^$/};

/**
 * One icon beside the avatar, with a dot if something needs an answer. A fixed place in the header for the connection and for saved entries. It never takes part in
 * the page below, so losing or regaining the connection moves nothing. Details open in a sheet.
 */
export function OfflineStatus({destination,recipe}:{destination:Destination;recipe:string|null}){
 const {t,language}=useI18n();const {me,selected}=useSession();const {reach,copies}=useConnection();const {rows}=useActions();
 const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);const [open,setOpen]=useState(false);
 const conflicts=rows.filter(row=>row.status==='conflict');const saved=rows.filter(row=>row.status!=='conflict');
 // Shopping shows its own connection and entries at the list.
 const elsewhere=destination!=='shopping';
 const offline=reach==='offline'&&elsewhere&&destination!=='account'&&destination!=='admin';
 const late=useLate(saved.length>0);const waiting=elsewhere&&(reach==='offline'||late)?saved:[];
 if(!offline&&!waiting.length&&!conflicts.length)return null;
 const at=offline?oldestCopy(copies,recipe?new RegExp('^/recipes/'+recipe):shownBy[destination]):null;
 const timezone=me!.households.find(value=>value.id===selected)?.timezone??'Europe/Berlin';
 const name=(action:Action)=>t(`offline.entry.${action.kind}`,{label:action.label});
 async function resolve(work:()=>Promise<void>){if(busy)return;setBusy(true);setError(null);try{await work();if(conflicts.length<2)setOpen(false);}catch(reason){setError(reason);}finally{setBusy(false);}}
 const state=offline&&(at?t('offline.savedAt',{at:formatTimestamp(at,timezone,language)}):t('offline.noCopy'));
 const entries=waiting.length>0&&t('offline.waiting',{count:waiting.length});
 const summary=[state,entries,conflicts.length>0&&t('offline.review')].filter(Boolean).join(' ');
 return <>
  <button type="button" className={'offline-status'+(conflicts.length?' review':'')} title={summary} onClick={()=>setOpen(true)}>
   <Icon name={offline?'offline':'cloud'} size={19}/>
   <span className="sr" aria-live="polite">{summary}</span>
  </button>
  {open&&<Sheet title={conflicts.length?t('offline.review'):t('offline.title')} onClose={()=>setOpen(false)}>
   {state&&<p>{state}</p>}
   {conflicts.length>0&&<section aria-label={t('offline.review')}><p>{t('offline.reviewHint')}</p>
    {error!==null&&<p role="alert">{errorText(error)}</p>}
    {conflicts.map(action=><div key={action.id} className="offline-conflict" role="group" aria-label={name(action)}><h4>{name(action)}</h4><p>{translate('errors.'+(action.error??'unknown'))}</p>
     {!!action.reasons?.length&&<ul>{action.reasons.map(reason=><li key={reason}>{translate('cooking.reason.'+reason)}</li>)}</ul>}
     <div className="meal-controls"><button type="button" disabled={busy||reach==='offline'} onClick={()=>void resolve(async()=>{const fresh=await rebase('/households/'+selected,action);await addAction(fresh,[action.sequence!]).catch(()=>{throw new ApiError(0,'LOCAL_STORAGE_FAILED');});})}>{t('offline.keepMine')}</button>
      <button type="button" className="secondary" disabled={busy} onClick={()=>void resolve(()=>discardAction(action))}>{t('offline.discard')}</button></div>
    </div>)}</section>}
   {entries&&<><p>{entries}</p><ul>{waiting.map(action=><li key={action.id}>{name(action)}</li>)}</ul></>}
  </Sheet>}
 </>;
}

/** Keeps children, and anything typed into them, through a short interruption but never starts them offline. */
export function NeedsConnection({children}:{children:ReactNode}){
 const {t}=useI18n();const {reach}=useConnection();const [ready,setReady]=useState(reach!=='offline');
 if(!ready&&reach!=='offline')setReady(true);
 return <>{reach==='offline'&&<p className="muted">{t('offline.needsConnection')}</p>}{ready&&children}</>;
}
