import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {useDecimalInput} from '../../i18n/useDecimalInput';
import {ErrorBox,Form,useAction,useRead} from '../shopping/common';

type Needs=components['schemas']['NeedsView'];
const kinds=['mains','breakfasts','snacks','desserts'] as const;

/** How much the household eats in a normal week. It sizes the voting deck and the filled plan. */
export function NeedsForm({root,csrf,onSaved}:{root:string;csrf:string;onSaved:()=>void}){
  const {t}=useI18n();const needs=useRead<Needs>(root+'/week-needs');const action=useAction();
  const lunch=useDecimalInput(),dinner=useDecimalInput();
  const [counts,setCounts]=useState({mains:0,breakfasts:0,snacks:0,desserts:0});
  useEffect(()=>{
    const value=needs.data;if(!value)return;
    lunch.reset(value.lunch_portions);dinner.reset(value.dinner_portions);
    setCounts({mains:value.mains,breakfasts:value.breakfasts,snacks:value.snacks,desserts:value.desserts});
  },[needs.data]);
  function save(){
    void action.run(()=>{
      let portions;
      try{portions={lunch_portions:lunch.parse(),dinner_portions:dinner.parse()};}catch{throw new ApiError(422,'INVALID_PORTIONS');}
      return apiRequest<Needs>(root+'/week-needs',{method:'PUT',body:JSON.stringify({expected_revision:needs.data!.revision,...portions,...counts})},csrf);
    },value=>{needs.setData(value);onSaved();});
  }
  return <details className="week-needs"><summary>{t('needs.title')}</summary>
    <p className="muted">{t('needs.hint')}</p><ErrorBox error={needs.error??action.error}/>
    {needs.data&&<Form label={t('needs.title')} onSubmit={save}>
      <div className="needs-fields">
        <label>{t('needs.lunch')}<input inputMode="decimal" required value={lunch.value} onChange={event=>lunch.change(event.target.value)}/></label>
        <label>{t('needs.dinner')}<input inputMode="decimal" required value={dinner.value} onChange={event=>dinner.change(event.target.value)}/></label>
        {kinds.map(kind=><label key={kind}>{t(`needs.${kind}`)}<select aria-label={t(`needs.${kind}`)} value={counts[kind]} onChange={event=>setCounts({...counts,[kind]:Number(event.target.value)})}>{[0,1,2,3,4,5,6,7].map(count=><option key={count} value={count}>{count}</option>)}</select></label>)}
      </div>
      <button className="secondary" disabled={action.busy}>{t('needs.save')}</button>
    </Form>}
  </details>;
}
