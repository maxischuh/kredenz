import type { paths } from './schema';
import { getReach, reached, subscribe, unreachable, usedCopy } from '../offline/connection';
import { activeScope, hasCopy, readCopy, saveCopy } from '../offline/storage';

type HealthPath = '/api/v1/health/live' | '/api/v1/health/ready';
type Health = paths['/api/v1/health/live']['get']['responses'][200]['content']['application/json'];

export async function getHealth(path: HealthPath, signal: AbortSignal): Promise<Health> {
  const response = await fetch(path, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('Health unavailable');
  const body: Health = await response.json();
  if (body.status !== 'ok') throw new Error('Invalid health response');
  return body;
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, public params: Record<string, string | number> = {},
    /** Stable codes from a list-valued `reasons` parameter; never displayed untranslated. */
    public reasons: string[] = []) { super(code); }
}

// Household data that stays readable without a connection. Photos, imports, settings and
// the shopping list are absent on purpose; the list has its own snapshot.
const readable=/^\/households\/([^/]+)(\/(?:plans(?:\/[^/?]+(?:\/(?:outcomes|recipes))?)?|members|productions(?:\/[^/]+\/cooking-inputs)?|cooking\/finished-food|lots|rounds(?:\/week\?week_start=[\d-]+|\/[^/?]+(?:\/recipes\/[^/?]+)?)?|recipes(?:\/[^/?]+|\?limit=100)?))$/;
const shortWait=2_500, longWait=20_000;
type Transport={/** Longest wait in milliseconds. */wait?:number;/** Never answer from the copy on this device. */live?:boolean};
const networkError=()=>new ApiError(0,'NETWORK_ERROR');

async function exchange<T>(path:string,options:RequestInit,csrfToken:string|undefined,wait:number|undefined,hasFallback:boolean):Promise<T>{
  const headers = new Headers(options.headers);
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (csrfToken) headers.set('X-CSRF-Token', csrfToken);
  // Requests can hang for minutes when the VPN is off, so waiting has its own limit.
  const limit=new AbortController();const cancel=()=>limit.abort();const {signal}=options;
  if(signal?.aborted)cancel();else signal?.addEventListener('abort',cancel);
  const timer=wait===undefined?undefined:setTimeout(cancel,wait);
  const stop=hasFallback?subscribe(()=>{if(getReach()==='offline')cancel();}):undefined;
  try{
    const response=await fetch('/api/v1'+path,{...options,headers,credentials:'same-origin',cache:'no-store',signal:limit.signal});
    const body=response.status===204?undefined:await response.json().catch(error=>{if(response.ok||limit.signal.aborted)throw error;return null;});
    // A proxy answering for an unavailable server is not a connection to Kredenz.
    if([502,503,504].includes(response.status)&&!body?.error)throw networkError();
    reached();
    if(!response.ok)throw responseError(response.status,body);
    return body as T;
  }catch(error){
    if(error instanceof ApiError&&error.status!==0)throw error;
    if(signal?.aborted)throw new DOMException('Aborted','AbortError');
    unreachable();throw networkError();
  }finally{clearTimeout(timer);stop?.();signal?.removeEventListener('abort',cancel);}
}

export async function apiRequest<T>(path: string, options: RequestInit = {}, csrfToken?: string, {wait,live=false}:Transport={}): Promise<T> {
  const read=!options.method||options.method==='GET';
  if(!read){
    // Find out first, so an entry is never sent into a connection known to be lost.
    if(getReach()==='offline'&&path.startsWith('/households/'))await exchange('/me',{signal:options.signal},undefined,shortWait,false);
    const result=await exchange<T>(path,options,csrfToken,wait,false);
    if(path.startsWith('/households/')&&!path.includes('/shopping-items/'))window.dispatchEvent(new Event('kredenz-data-saved'));
    return result;
  }
  const match=live?null:readable.exec(path);const scope=match&&activeScope(match[1]);
  if(!match||!scope)return exchange<T>(path,options,csrfToken,wait??longWait,false);
  const local=match[2];const saved=await hasCopy(scope,local).catch(()=>false);
  if(getReach()!=='offline'){
    try{
      const value=await exchange<T>(path,options,csrfToken,wait??(saved&&getReach()==='checking'?shortWait:longWait),saved);
      usedCopy(local,null);void saveCopy(scope,local,value).catch(()=>{/* The answer itself is unaffected. */});
      return value;
    }catch(error){if(!(error instanceof ApiError&&error.status===0)||!saved)throw error;}
  }
  const copy=saved?await readCopy(scope,local).catch(()=>undefined):undefined;
  if(options.signal?.aborted)throw new DOMException('Aborted','AbortError');
  if(!copy||activeScope(match[1])!==scope)throw new ApiError(0,'OFFLINE_NOT_SAVED');
  usedCopy(local,copy.savedAt);
  return copy.value as T;
}


export function responseError(status:number,body:unknown):ApiError {
  const envelope=body && typeof body==='object' ? body as {error?:unknown} : {};
  const detail=envelope.error && typeof envelope.error==='object' ? envelope.error as {code?:unknown;params?:unknown} : {};
  const raw=detail.params;
  const params=raw && typeof raw==='object' && !Array.isArray(raw) ? Object.fromEntries(Object.entries(raw).filter(([,value])=>typeof value==='string' || typeof value==='number')) as Record<string,string|number> : {};
  const listed=raw && typeof raw==='object' ? (raw as {reasons?:unknown}).reasons : null;
  const reasons=Array.isArray(listed) ? listed.filter(value=>typeof value==='string') : [];
  return new ApiError(status,typeof detail.code==='string' ? detail.code : 'unknown',params,reasons);
}
