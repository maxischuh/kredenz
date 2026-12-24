import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {useConnection} from '../../offline/connection';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {RecipeContent} from '../library/RecipeContent';

type Detail=components['schemas']['RecipeDetail'];
export function PinnedDetails({path}:{path:string}){
  const {t}=useI18n();const [version,setVersion]=useState(0);const {epoch}=useConnection();
  const [detail,setDetail]=useState<Detail|null>(null);const [error,setError]=useState<unknown>(null);
  useEffect(()=>{
    const controller=new AbortController();setError(null);
    apiRequest<Detail>(path,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted)setDetail(value);},reason=>{if(!controller.signal.aborted)setError(reason);});
    return()=>controller.abort();
  },[version,path,epoch]);
  return <div className="pinned-details">
    {error!==null && <p role="alert">{errorText(error)} <button onClick={()=>setVersion(v=>v+1)}>{t('actions.retry')}</button></p>}
    {!detail && !error && <p role="status">{t('library.loadingDetail')}</p>}
    {detail && <>{detail.warnings.map((code,index)=><p className="notice" key={index}>{errorText({code})}</p>)}
      {detail.description&&<p>{detail.description}</p>}<RecipeContent ingredients={detail.ingredients} instructions={detail.instructions}/>
      {detail.notes && <p className="source-text">{detail.notes}</p>}{detail.source_url && <a href={detail.source_url} target="_blank" rel="noopener noreferrer">{detail.source_label||detail.source_url}</a>}
      </>}
  </div>;
}
