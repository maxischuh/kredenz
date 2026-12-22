import {useEffect,useRef,useState} from 'react';
import {useI18n} from './index';
import {formatDecimalInput,parseDecimal} from './format';

export function useDecimalInput() {
  const {language}=useI18n();const currentLanguage=useRef(language);currentLanguage.current=language;const [value,setValue]=useState('');const inputLanguage=useRef(language);
  useEffect(()=>{
    if(inputLanguage.current===language)return;
    try {const canonical=parseDecimal(value,inputLanguage.current);setValue(formatDecimalInput(canonical,language));inputLanguage.current=language;}
    catch { /* Preserve incomplete drafts instead of guessing their meaning. */ }
  },[language]);
  return {value,change:(text:string)=>{setValue(text);inputLanguage.current=language;},
    reset:(canonical:string|null)=>{setValue(canonical===null?'':formatDecimalInput(canonical,currentLanguage.current));inputLanguage.current=currentLanguage.current;},
    parse:()=>parseDecimal(value,inputLanguage.current)};
}
