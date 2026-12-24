import {useEffect,useRef,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {getReach,useConnection} from '../../offline/connection';
import {useSession} from '../account/SessionContext';
import type {Cuisine,DishType} from './types';

export type Card=components['schemas']['RecipeCard'];
type Listing=components['schemas']['RecipeList'];
export type Filters={text:string;type:DishType|'';cuisine:Cuisine|'';minutes:string};
export const noFilters:Filters={text:'',type:'',cuisine:'',minutes:''};
export function filtering(filters:Filters){return !!(filters.text.trim()||filters.type||filters.cuisine||filters.minutes);}
export function recipeQuery(filters:Filters,cursor=''){
  const query=new URLSearchParams();
  for(const [key,value] of [['cursor',cursor],['q',filters.text.trim()],['dish_type',filters.type],['cuisine',filters.cuisine],['max_min',filters.minutes]])if(value)query.set(key,value);
  const text=query.toString();return text&&'?'+text;
}

/** Recipes that fit the filters. The earlier results stay in place until the new ones arrive, so nothing jumps while typing. */
export function useRecipes(root:string,filters:Filters,version:unknown){
  const {clear,refresh}=useSession();
  const [items,setItems]=useState<Card[]>([]);const [cursor,setCursor]=useState<string|null>(null);const [total,setTotal]=useState(0);
  const [loading,setLoading]=useState(true);const [loaded,setLoaded]=useState(false);const [error,setError]=useState<unknown>(null);
  const wanted=recipeQuery(filters);const [query,setQuery]=useState(wanted);const latest=useRef('');
  // After a reconnect only saved or missing content is read again, so loaded pages stay.
  const {epoch}=useConnection();const read=useRef({key:'',current:false});
  // Typing waits for a short pause, a choice from a list applies at once.
  const typed=useRef(filters.text);
  useEffect(()=>{
    const typing=typed.current!==filters.text;typed.current=filters.text;
    if(!typing||!filters.text.trim()){setQuery(wanted);return;}
    const timer=window.setTimeout(()=>setQuery(wanted),250);return()=>window.clearTimeout(timer);
  },[wanted,filters.text]);
  function failed(reason:unknown){
    setError(reason);
    if(reason instanceof ApiError&&reason.status===401)clear();
    if(reason instanceof ApiError&&reason.status===404)void refresh().catch(()=>{});
  }
  useEffect(()=>{
    const path=root+'/recipes'+query;const key=path+' '+version;latest.current=path;
    if(read.current.key===key&&read.current.current)return;read.current={key,current:false};
    const controller=new AbortController();setLoading(true);setError(null);
    apiRequest<Listing>(path,{signal:controller.signal}).then(result=>{
      if(!controller.signal.aborted){read.current.current=getReach()!=='offline';setItems(result.items);setCursor(result.next_cursor);setTotal(result.total);setLoaded(true);}
    },reason=>{if(!controller.signal.aborted)failed(reason);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return()=>{if(!read.current.current)controller.abort();};
  },[root,query,version,epoch]);
  async function more(){
    if(!cursor||loading)return;
    const path=latest.current;setLoading(true);setError(null);
    try{
      const result=await apiRequest<Listing>(path+(query?'&':'?')+'cursor='+encodeURIComponent(cursor));
      if(latest.current===path){setItems(previous=>[...previous,...result.items]);setCursor(result.next_cursor);setTotal(result.total);}
    }catch(reason){if(latest.current===path)failed(reason);}
    finally{if(latest.current===path)setLoading(false);}
  }
  return {items,setItems,total,more:cursor?more:null,loading,loaded,error};
}
