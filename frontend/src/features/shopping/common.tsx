import {useEffect,useRef,useState,type ReactNode} from 'react';
import {ApiError,apiRequest} from '../../api/client';
import {errorText,useI18n,translate,type Language} from '../../i18n';
import {formatAmount,withUnit} from '../../i18n/format';
import {useConnection} from '../../offline/connection';
import {useSession} from '../account/SessionContext';
import type {components} from '../../api/schema';

export type Ingredient=components['schemas']['IngredientView'];
export type Component=components['schemas']['ComponentView'];
export type Lot=components['schemas']['LotView'];
export type Store=components['schemas']['StoreView'];
export type Shopping=components['schemas']['ShoppingView'];
export type PanelProps={root:string;csrf:string;onSaved:()=>void};
export const sections=['produce','bakery','dry_goods','canned_goods','refrigerated','meat_fish','miscellaneous','frozen'] as const;
export const states=['unknown','raw','cooked','dry','drained','as_sold','frozen'] as const;

export function useAction(){
 const {clear,refresh}=useSession();const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
 const alive=useRef(true);const busyRef=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 async function run<T,>(action:()=>Promise<T>,complete?:(result:T)=>void){
  if(busyRef.current)return;busyRef.current=true;setBusy(true);setError(null);
  try{const result=await action();if(alive.current)complete?.(result);}
  catch(reason){if(alive.current){setError(reason);if(reason instanceof ApiError&&reason.status===401)clear();if(reason instanceof ApiError&&reason.status===404)void refresh().catch(()=>{});}}
  finally{busyRef.current=false;if(alive.current)setBusy(false);}
 }
 return {busy,error,run};
}

export function useRead<T>(path:string|null,version=0){
 const {clear,refresh}=useSession();const {epoch}=useConnection();const [data,setData]=useState<T|null>(null);const [error,setError]=useState<unknown>(null);const [loading,setLoading]=useState(!!path);const [loadedPath,setLoadedPath]=useState<string|null>(null);const previous=useRef(path);
 useEffect(()=>{
  const controller=new AbortController();
  if(previous.current!==path){setData(null);setError(null);previous.current=path;}
  if(!path){setData(null);setError(null);setLoading(false);return;}
  // A lasting error stays visible while reading again, instead of flickering with every refresh.
  setLoading(true);apiRequest<T>(path,{signal:controller.signal}).then(value=>{if(!controller.signal.aborted){setData(value);setError(null);setLoadedPath(path);}},reason=>{
   if(controller.signal.aborted)return;setError(reason);if(reason instanceof ApiError&&reason.status===401)clear();if(reason instanceof ApiError&&reason.status===404)void refresh().catch(()=>{});
  }).finally(()=>{if(!controller.signal.aborted)setLoading(false);});return()=>controller.abort();
 },[path,version,epoch]);
 return {data:previous.current===path?data:null,setData,error,loading,
  // Stays true during a background refresh, so an open form keeps its unsaved input.
  loaded:path!==null&&loadedPath===path};
}

/** The server or the connection will recover by itself. With a list on the screen that needs no message. */
export function passing(error:unknown){return error instanceof ApiError&&(error.status===0||error.status>=500)&&error.code!=='LOCAL_STORAGE_FAILED';}
export function ErrorBox({error}:{error:unknown}){return error!=null?<p role="alert">{errorText(error)}</p>:null;}
export function Form({children,onSubmit,label}:{children:ReactNode;onSubmit:()=>void;label?:string}){
 const {t}=useI18n();return <form aria-label={label} onSubmit={event=>{event.preventDefault();onSubmit();}}
  onInvalid={event=>{const target=event.target as HTMLInputElement;if(target.validity.valueMissing)target.setCustomValidity(t('validation.required'));}}
  onInput={event=>{const target=event.target as HTMLInputElement;if(typeof target.setCustomValidity==='function')target.setCustomValidity('');}}>{children}</form>;
}
export function SectionName({code,label}:{code:string;label?:string|null}){
 const {t}=useI18n();const known=sections.find(value=>value===code);return <>{label??t(known?`shopping.section.${known}`:'shopping.customSection')}</>;
}
export function StateName({value}:{value:string}){const {t}=useI18n();const known=states.find(state=>state===value);return <>{known?t(`nutrition.state.${known}`):value}</>;}
export function CategoryPicker({value,onChange}:{value:string;onChange:(category:typeof sections[number])=>void}){const {t}=useI18n();return <label>{t('shopping.category')}<select aria-label={t('shopping.category')} value={value} onChange={event=>onChange(event.target.value as typeof sections[number])}>{sections.map(code=><option key={code} value={code}>{t(`shopping.section.${code}`)}</option>)}</select></label>;}
export function UnitPicker({value,onChange,label,disabled=false}:{value:string;onChange:(unit:string)=>void;label?:string;disabled?:boolean}){
 const {t}=useI18n();return <label>{label??t('shopping.unit')}<select disabled={disabled} aria-label={label??t('shopping.unit')} value={value} onChange={event=>onChange(event.target.value)}>
  {['g','kg','ml','l','count'].map(unit=><option key={unit} value={unit}>{unit==='count'?t('nutrition.unit.count'):unit}</option>)}
  {!['g','kg','ml','l','count'].includes(value)&&<option value={value}>{value}</option>}
 </select></label>;
}
export function amountText(value:string,unit:string,language:Language){return withUnit(formatAmount(value,unit,language),unit==='count'?translate('shopping.unit.count',{},language):unit);}
export function Amount({value,unit}:{value:string;unit:string}){const {language}=useI18n();return <span className="exact-quantity">{amountText(value,unit,language)}</span>;}
