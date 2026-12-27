import {useCallback,useEffect,useRef,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';

type Update=components['schemas']['UpdateView'];
type Newest=components['schemas']['NewestView'];
/** So many answers without the updater in a row mean that it is gone. */
const GAP=20;
const GUIDE='https://github.com/maxischuh/kredenz/blob/main/docs/OPERATIONS.md#update-with-a-button';

export function UpdateSettings({pause=3000}:{pause?:number}){
  const {t}=useI18n();
  const [update,setUpdate]=useState<Update|null>(null);const [found,setFound]=useState<Newest|null>(null);
  const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
  // This page belongs to the version it was loaded from. When the server answers with another one, the update worked.
  const loaded=useRef<string|null>(null);const gap=useRef(0);
  const read=useCallback(async(signal?:AbortSignal)=>{
    const next=await apiRequest<Update>('/admin/updates',{signal},undefined,{wait:15_000});
    loaded.current??=next.version;
    // The update also replaces the updater. For a moment the old Kredenz answers without it.
    gap.current=next.state===null&&next.version===loaded.current?gap.current+1:0;
    setUpdate(before=>before?.state==='running'&&gap.current>0&&gap.current<GAP?{...before,output:''}:next);
  },[]);
  useEffect(()=>{void read().catch(setError);},[read]);
  const running=update?.state==='running';const done=!running&&update!==null&&update.version!==loaded.current;
  // Kredenz is away for a while during an update, so a missing answer only means asking again.
  useEffect(()=>{
    if(!running)return;
    const stop=new AbortController();let timer:number|undefined;
    const ask=async()=>{await read(stop.signal).catch(()=>{});if(!stop.signal.aborted)timer=window.setTimeout(()=>void ask(),pause);};
    timer=window.setTimeout(()=>void ask(),pause);
    return ()=>{stop.abort();clearTimeout(timer);};
  },[running,read,pause]);
  async function act(operation:()=>Promise<void>){
    setBusy(true);setError(null);
    try{await operation();}catch(reason){setError(reason);}finally{setBusy(false);}
  }
  const check=()=>act(async()=>{setFound(await apiRequest<Newest>('/admin/updates/newest'));if(update===null)await read();});
  const install=()=>act(async()=>{
    try{setUpdate(await apiRequest<Update>('/admin/updates',{method:'POST'}));setFound(null);}
    // The answer can get lost when Kredenz already pauses; then its state tells.
    catch(reason){if(reason instanceof ApiError&&reason.status===0)setUpdate(before=>before&&{...before,state:'running',output:''});else throw reason;}
  });
  const available=found!==null&&found.newest!==found.version;
  return <section className="admin-updates" aria-labelledby="admin-updates"><h3 id="admin-updates">{t('updates.title')}</h3>
    {error!==null&&<p role="alert">{errorText(error)}</p>}
    {done?<><p role="status">{t('updates.done',{version:update.version})}</p><button onClick={()=>location.reload()}>{t('updates.reload')}</button></>
    :running?<p role="status">{t('updates.running')}</p>:<>
      {update?.state==='failed'&&<><p role="alert">{t('updates.failed',{version:update.version})}</p>
        {update.output&&<details><summary>{t('updates.details')}</summary><pre lang="en" tabIndex={0}>{update.output}</pre></details>}</>}
      {!available?<>{found?<p role="status">{t('updates.current',{version:found.version})}</p>:update&&update.state!=='failed'&&<p role="status">{t('updates.installed',{version:update.version})}</p>}
        <button className="secondary" disabled={busy} onClick={()=>void check()}>{t('updates.check')}</button><p className="muted">{t('updates.checkHint')}</p></>
      :<><p role="status">{t('updates.available',{version:found.newest})}{found.page&&<> <a href={found.page} target="_blank" rel="noreferrer">{t('updates.notes')}</a></>}</p>
        {update?.state?<><button disabled={busy} onClick={()=>void install()}>{t('updates.install')}</button><p className="muted">{t('updates.installHint')}</p></>
        :<p>{t('updates.manual')} <a href={GUIDE} target="_blank" rel="noreferrer">{t('updates.guide')}</a></p>}</>}
    </>}
  </section>;
}
