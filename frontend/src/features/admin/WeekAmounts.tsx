import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {formatNumber} from '../../i18n/format';
import {rangeText} from '../discover/Deck';
import {ErrorBox,useAction,useRead} from '../shopping/common';
import {useState} from 'react';

type Needs=components['schemas']['NeedsView'];
const kinds=['mains','sides','breakfasts','snacks','desserts'] as const;
const meals=['lunch','dinner'] as const;
const portions=Array.from({length:21},(_,index)=>String(index/2));

/** How much a household eats in a normal week. Each change is saved at once and shows what it costs in votes. */
export function WeekAmounts({household,name,heading:Heading='h5'}:{household:string;name:string;heading?:'h4'|'h5'}){
  const {t,language}=useI18n();const action=useAction();const [version,setVersion]=useState(0);
  const path=`/admin/households/${household}/week-needs`;const read=useRead<Needs>(path,version);const needs=read.data;
  function change(values:Partial<Needs>){
    const {revision,members:_members,swipes:_swipes,...body}=needs!;
    void action.run(async()=>{
      try{return await apiRequest<Needs>(path,{method:'PUT',body:JSON.stringify({...body,...values,expected_revision:revision})});}
      // Someone else changed the amounts: show theirs.
      catch(reason){if(reason instanceof ApiError&&reason.status===409)setVersion(value=>value+1);throw reason;}
    },read.setData);
  }
  const row=(label:string,value:string,values:string[],save:(value:string)=>void)=><div className="settings-row" key={label}>
    <label htmlFor={label+household}>{label}</label>
    <select id={label+household} value={value} disabled={action.busy} onChange={event=>save(event.target.value)}>
      {(values.includes(value)?values:[...values,value].sort((a,b)=>Number(a)-Number(b))).map(option=><option key={option} value={option}>{formatNumber(option,language,4)}</option>)}</select></div>;
  return <section className="week-amounts" aria-label={`${t('needs.title')}: ${name}`}><Heading>{t('needs.title')}</Heading>
    <ErrorBox error={read.error??action.error}/>
    {needs&&<><div className="group">
      {kinds.map(kind=>row(t(`needs.${kind}`),String(needs[kind]),['0','1','2','3','4','5','6','7'],value=>change({[kind]:Number(value)})))}
      {meals.map(meal=>row(t(`needs.${meal}`),needs[`${meal}_portions`],portions,value=>change({[`${meal}_portions`]:value})))}
      <div className="settings-row"><span>{t('needs.swipes')}</span><strong role="status">{rangeText(needs.swipes)}</strong></div>
    </div><p className="muted">{t('needs.hint')}</p></>}
  </section>;
}
