import {useEffect,useState} from 'react';

/** True once something has lasted for a while. What finishes in a moment is not worth showing. */
export function useLate(active:boolean,after=4_000){
 const [late,setLate]=useState(false);
 useEffect(()=>{if(!active){setLate(false);return;}const timer=window.setTimeout(()=>setLate(true),after);return()=>window.clearTimeout(timer);},[active,after]);
 return active&&late;
}
