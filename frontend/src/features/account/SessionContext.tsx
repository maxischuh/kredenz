import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import type { components } from '../../api/schema';
import { ApiError, apiRequest } from '../../api/client';
import { linkedUser, readNavigation, setLinkedUser } from '../../navigation';
import { setAccountLanguage, type Language } from '../../i18n';
import { useConnection } from '../../offline/connection';
import { rememberSession, rememberedSession } from '../../offline/storage';

type Me = components['schemas']['MeResult'];
type SessionState = { me: Me | null; selected: string; loading: boolean; error: unknown; generation: number };
type SessionValue = SessionState & {
  refresh: (signal?: AbortSignal) => Promise<void>;
  /** Call when a request was rejected as unidentified: reopens the linked user or asks who is there. */
  clear: () => void;
  select: (household: string) => void;
  chooseUser: (login: string) => Promise<void>;
  leaveUser: () => Promise<void>;
  ownerKey: string;
};
const SessionContext = createContext<SessionValue | null>(null);
const unidentified = (error: unknown) => error instanceof ApiError && error.status === 401;

async function openSession(login: string): Promise<Me> {
  await apiRequest('/sessions', {method:'POST', body:JSON.stringify({login})});
  try { return await apiRequest<Me>('/me'); }
  catch (error) { throw unidentified(error) ? new ApiError(401, 'SELECTION_NOT_SAVED') : error; }
}
/** followLink replaces the browser's current user with the one named in the address. */
async function identify(followLink: boolean, wait: number, signal?: AbortSignal): Promise<Me> {
  const linked = linkedUser();
  try {
    const me = await apiRequest<Me>('/me', {signal}, undefined, {wait});
    if (!followLink || !linked || linked === me.login) return me;
  } catch (error) { if (!linked || !unidentified(error)) throw error; }
  return openSession(linked);
}

export function SessionProvider({children}:{children:ReactNode}) {
  const epoch = useRef(0);
  const [state,setState] = useState<SessionState>({me:null,selected:'',loading:true,error:null,generation:0});
  const current = useRef(state); current.current = state;
  const askUser = useCallback((error: unknown = null) => {
    epoch.current += 1;
    setAccountLanguage(null);
    setLinkedUser(null);
    setState({me:null,selected:'',loading:false,error,generation:epoch.current});
  },[]);
  const adopt = useCallback((me: Me) => {
    const expected = epoch.current;
    const requested = readNavigation().household;
    setLinkedUser(me.login);
    setState(previous => ({me,selected:requested && me.households.some(h=>h.id===requested) ? requested : me.households.some(h=>h.id===previous.selected) ? previous.selected : me.households[0]?.id ?? '',loading:false,error:null,generation:expected}));
    setAccountLanguage(me.user_id,me.ui_language,async (language:Language) => {
      const saved = await apiRequest<{ui_language:Language}>('/me',{method:'PATCH',body:JSON.stringify({ui_language:language})},me.csrf_token);
      if (expected !== epoch.current) return;
      setState(previous => previous.me?.user_id===me.user_id ? {...previous,me:{...previous.me,ui_language:saved.ui_language}} : previous);
      const active=current.current.me;if(active?.user_id===me.user_id)await rememberSession({...active,ui_language:saved.ui_language}).catch(()=>{});
    });
  },[]);
  const load = useCallback(async (followLink: boolean, signal?: AbortSignal) => {
    const expected = epoch.current;
    const stale = () => signal?.aborted || expected !== epoch.current;
    let me: Me;
    // Opening the app waits only briefly when this device may continue without the server. Its
    // storage opens meanwhile, because that can be slow as well.
    const resumable = !current.current.me && !!linkedUser();
    const saved = resumable ? rememberedSession(linkedUser()).catch(()=>undefined) : undefined;
    try {
      me = await identify(followLink, resumable ? 2_500 : 8_000, signal);
      if (stale()) return;
      await rememberSession(me).catch(()=>{});
    } catch (error) {
      if (stale()) return;
      if (error instanceof ApiError && (error.status === 401 || error.code === 'USER_NOT_FOUND')) {
        askUser(error.code === 'AUTH_REQUIRED' ? null : error);
        return;
      }
      if (!(error instanceof ApiError && error.status === 0)) throw error;
      // An open session stays as it is, including the token needed after reconnecting.
      if (current.current.me) return;
      const remembered = await (saved ?? rememberedSession(linkedUser()).catch(()=>undefined));
      if (stale()) return;
      if (remembered) me = remembered;
      else if (resumable) { me = await identify(followLink, 8_000, signal); if (stale()) return; }
      else throw error;
    }
    if (!stale()) adopt(me);
  },[adopt,askUser]);
  const refresh = useCallback((signal?: AbortSignal) => load(false, signal),[load]);
  const clear = useCallback(() => { epoch.current += 1; void refresh().catch(()=>{}); },[refresh]);
  useEffect(() => {
    const controller = new AbortController();
    void load(true, controller.signal).catch(error => {
      if (!controller.signal.aborted) setState(previous=>({...previous,loading:false,error}));
    });
    return ()=>controller.abort();
  },[load]);
  useEffect(() => {
    if (!state.me) return;
    const controller = new AbortController();
    const update = () => { void refresh(controller.signal).catch(()=>{}); };
    window.addEventListener('focus',update); const interval=window.setInterval(update,30000);
    return ()=>{controller.abort();window.removeEventListener('focus',update);window.clearInterval(interval);};
  },[state.me?.user_id,refresh]);
  useEffect(()=>{
    const controller=new AbortController();
    const reconnect=()=>{void refresh(controller.signal).catch(()=>{});};
    window.addEventListener('online',reconnect);
    return()=>{controller.abort();window.removeEventListener('online',reconnect);};
  },[refresh]);
  // The server answers again: a session restored from this device needs its current token.
  const {epoch:connected}=useConnection();
  useEffect(()=>{if(connected)void refresh().catch(()=>{});},[connected,refresh]);
  // Ask the browser to keep saved entries when the phone runs low on space.
  useEffect(()=>{if(state.me)void navigator.storage?.persist?.().catch(()=>{});},[state.me?.user_id]);
  async function chooseUser(login: string) {
    epoch.current += 1; const expected = epoch.current;
    const me = await openSession(login);
    await rememberSession(me).catch(()=>{});
    if (expected === epoch.current) adopt(me);
  }
  async function leaveUser() {
    try { await apiRequest('/sessions/current',{method:'DELETE'},current.current.me?.csrf_token); }
    catch (error) { if (!unidentified(error)) throw error; }
    askUser();
  }
  const select = (household:string) => setState(previous=>({...previous,selected:household==='' || previous.me?.households.some(h=>h.id===household) ? household : previous.selected}));
  const value={...state,refresh,clear,select,chooseUser,leaveUser,ownerKey:`${state.generation}:${state.me?.user_id??''}:${state.selected}`};
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const value=useContext(SessionContext);
  if (!value) throw new Error('SessionProvider is required');
  return value;
}
