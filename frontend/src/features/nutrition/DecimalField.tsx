import {useEffect,useId} from 'react';
import {useI18n} from '../../i18n';
import {parseDecimal} from '../../i18n/format';
import {useDecimalInput} from '../../i18n/useDecimalInput';

export function DecimalField({label,initial,places=8,positive=false,required=false,onChange}:{label:string;initial:string|null;places?:number;positive?:boolean;required?:boolean;onChange:(value:string|null,valid:boolean)=>void}){
 const {t,language}=useI18n();const field=useDecimalInput();const id=useId();
 useEffect(()=>{field.reset(initial);},[]);
 return <label htmlFor={id}>{label}<input id={id} inputMode="decimal" value={field.value} required={required}
  onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_NUTRIENT'))} onInput={event=>event.currentTarget.setCustomValidity('')}
  onChange={event=>{const value=event.target.value;field.change(value);if(!value.trim()){onChange(null,!required);return;}
   try{const canonical=parseDecimal(value,language);const number=Number(canonical);onChange(canonical,number>=0&&number<1e10&&(!positive||number>0)&&(canonical.split('.')[1]?.length??0)<=places);}catch{onChange(null,false);}
  }}/></label>;
}
