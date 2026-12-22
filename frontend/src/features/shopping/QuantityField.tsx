import {useEffect,useId} from 'react';
import {useI18n} from '../../i18n';
import {parseDecimal} from '../../i18n/format';
import {useDecimalInput} from '../../i18n/useDecimalInput';

export function validQuantity(value:string,positive=false){
 if(!/^\d+(?:\.\d+)?$/.test(value))return false;
 const [whole,fraction='']=value.split('.');
 return whole.replace(/^0+/,'').length<=10&&fraction.replace(/0+$/,'').length<=4&&(!positive||!/^0+(?:\.0*)?$/.test(value));
}

export function QuantityField({label,initial,positive=false,required=false,readOnly=false,onChange}:{label:string;initial:string|null;positive?:boolean;required?:boolean;readOnly?:boolean;onChange:(value:string|null,valid:boolean)=>void}){
 const {t,language}=useI18n();const field=useDecimalInput();const id=useId();const invalid=field.value.trim()!==''&&(()=>{try{return !validQuantity(field.parse(),positive);}catch{return true;}})();
 useEffect(()=>{field.reset(initial);},[]);
 return <label htmlFor={id}>{label}<input id={id} inputMode="decimal" value={field.value} required={required} readOnly={readOnly} aria-invalid={invalid||undefined}
  onInvalid={event=>event.currentTarget.setCustomValidity(t('errors.INVALID_QUANTITY'))} onInput={event=>event.currentTarget.setCustomValidity('')}
  onChange={event=>{const input=event.currentTarget;const value=input.value;field.change(value);input.setCustomValidity('');if(!value.trim()){onChange(null,!required);return;}try{const canonical=parseDecimal(value,language);const valid=validQuantity(canonical,positive);if(!valid)input.setCustomValidity(t('errors.INVALID_QUANTITY'));onChange(canonical,valid);}catch{input.setCustomValidity(t('errors.INVALID_QUANTITY'));onChange(null,false);}}}/></label>;
}
