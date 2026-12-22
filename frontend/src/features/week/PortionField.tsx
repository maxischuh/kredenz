import {useEffect,useId} from 'react';
import {useI18n} from '../../i18n';
import {parseDecimal} from '../../i18n/format';
import {useDecimalInput} from '../../i18n/useDecimalInput';

export function PortionField({label,initial,onChange}:{label:string;initial:string;onChange:(value:string|null)=>void}){
  const {t,language}=useI18n();const input=useDecimalInput();const id=useId();
  useEffect(()=>{input.reset(initial);},[]);
  return <label htmlFor={id}>{label}<input id={id} inputMode="decimal" value={input.value} required
    onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_PORTIONS'))} onInput={event=>event.currentTarget.setCustomValidity('')}
    onChange={event=>{
      const raw=event.target.value;input.change(raw);
      try{const canonical=parseDecimal(raw,language);onChange(Number(canonical)>0 && Number(canonical)<1e10 && (canonical.split('.')[1]?.length??0)<=4?canonical:null);}catch{onChange(null);}
    }}/></label>;
}
