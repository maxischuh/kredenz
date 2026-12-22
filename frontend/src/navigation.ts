import {useEffect,useState} from 'react';

export type Destination='library'|'account'|'discover'|'week'|'shopping'|'admin';
const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export function readNavigation() {
  const [name,household,recipe]=location.hash.slice(1).split('/');
  const destination:Destination=name==='account'?'account':name==='discover'?'discover':name==='week'?'week':name==='shopping'?'shopping':name==='admin'?'admin':'library';
  return {destination,household:household && uuid.test(household)?household:null,
    recipe:destination==='library' && recipe && uuid.test(recipe)?recipe:null};
}
export function destinationHref(destination:Destination,household?:string|null,recipe?:string|null) {
  return '#'+destination+(household&&uuid.test(household)?'/'+household:'')+(household&&recipe&&uuid.test(recipe)?'/'+recipe:'');
}
export function navigate(destination:Destination,household?:string|null,recipe?:string|null,replace=false) {
  const href=destinationHref(destination,household,recipe);
  if(replace){history.replaceState(null,'',href);window.dispatchEvent(new Event('hashchange'));}
  else location.hash=href;
}
/** The username in a personal link such as /?user=alex, normalized like the server does. */
export function linkedUser():string|null {
  return new URLSearchParams(location.search).get('user')?.normalize('NFKC').trim().toLowerCase()||null;
}
export function userHref(login:string){return '/?user='+encodeURIComponent(login);}
/** Keep the address bar bookmarkable: it always names the current user. */
export function setLinkedUser(login:string|null) {
  const next=(login?userHref(login):'/')+location.hash;
  if(location.pathname+location.search+location.hash!==next)history.replaceState(null,'',next);
}
export function useNavigation(){
  const [hash,setHash]=useState(()=>location.hash);
  useEffect(()=>{const update=()=>setHash(location.hash);window.addEventListener('hashchange',update);return()=>window.removeEventListener('hashchange',update);},[]);
  return {hash,...readNavigation()};
}
