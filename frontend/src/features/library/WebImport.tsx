import {useEffect,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';

type Result=components['schemas']['WebImportResult'];

/** Imports one recipe from a pasted web address. The server reads the page, never the browser. */
export function WebImport({root,csrf,onImported,onOpen,onFailure}:{root:string;csrf:string;onImported:()=>void;onOpen:(recipe:string)=>void;onFailure:(reason:unknown)=>void}){
  const {t}=useI18n();
  const [url,setUrl]=useState('');const [busy,setBusy]=useState(false);
  const [result,setResult]=useState<Result|null>(null);const [error,setError]=useState<unknown>(null);
  const controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  async function submit(event:FormEvent){
    event.preventDefault();if(busy)return;
    const current=new AbortController();controller.current=current;
    setBusy(true);setError(null);setResult(null);
    try{
      const imported=await apiRequest<Result>(root+'/imports/url',{method:'POST',body:JSON.stringify({url:url.trim()}),signal:current.signal},csrf);
      if(current.signal.aborted)return;
      setResult(imported);setUrl('');if(imported.result!=='unchanged')onImported();
    }catch(reason){if(!current.signal.aborted){setError(reason);onFailure(reason);}}
    finally{if(!current.signal.aborted)setBusy(false);}
  }
  return <>
    <form onSubmit={submit}>
      <label>{t('webImport.address')}
        <input type="text" inputMode="url" autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="off" maxLength={2000} aria-describedby="web-import-hint" value={url} onChange={event=>setUrl(event.target.value)}/>
      </label>
      <p id="web-import-hint" className="muted">{t('webImport.hint')}</p>
      <button disabled={busy||!url.trim()}>{t('webImport.start')}</button>
    </form>
    {busy&&<p role="status">{t('webImport.reading')}</p>}
    {error!==null&&<p role="alert">{errorText(error)}</p>}
    {result&&<div className="web-import-result" role="status">
      <p>{t(`webImport.${result.result}`,{title:result.title})}</p>
      {result.warnings.map(code=><p key={code} className="notice">{errorText({code})}</p>)}
      <button className="secondary" type="button" onClick={()=>onOpen(result.recipe_id)}>{t('webImport.open')}</button>
    </div>}
  </>;
}
