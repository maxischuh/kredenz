import {useSyncExternalStore} from 'react';

export type Reach='checking'|'online'|'offline';
/** `epoch` rises whenever views should read again: after a lost connection returns or saved changes were sent. */
type Connection={reach:Reach;epoch:number;copies:ReadonlyMap<string,string>};
// A phone away from home still has internet, so only answers from the server count as a connection.
let lost=typeof navigator!=='undefined'&&!navigator.onLine;
let state:Connection={reach:lost?'offline':'checking',epoch:0,copies:new Map()};
const listeners=new Set<()=>void>();
function update(changes:Partial<Connection>){state={...state,...changes};for(const listener of [...listeners])listener();}
export function getReach(){return state.reach;}
export function reached(){if(state.reach==='online')return;const returned=lost;lost=false;update({reach:'online',epoch:state.epoch+(returned?1:0)});}
export function unreachable(){lost=true;if(state.reach!=='offline')update({reach:'offline'});}
export function readAgain(){update({epoch:state.epoch+1});}
/** Remembers which visible data came from this device and when it was saved. */
export function usedCopy(path:string,savedAt:string|null){
 if((state.copies.get(path)??null)===savedAt)return;
 const copies=new Map(state.copies);if(savedAt)copies.set(path,savedAt);else copies.delete(path);update({copies});
}
export function subscribe(listener:()=>void){listeners.add(listener);return()=>{listeners.delete(listener);};}
export function useConnection(){return useSyncExternalStore(subscribe,()=>state);}
export function oldestCopy(copies:ReadonlyMap<string,string>,shown:RegExp){return [...copies].filter(([path])=>shown.test(path)).map(([,at])=>at).sort()[0]??null;}
if(typeof window!=='undefined')window.addEventListener('offline',unreachable);
