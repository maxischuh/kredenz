import {useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {ApiError} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {DecimalField} from './DecimalField';

type Settings=components['schemas']['SettingsView'];type Body=components['schemas']['SettingsPatch'];
export function NutritionSettings({value,busy,onSave}:{value:Settings;busy:boolean;onSave:(body:Body)=>Promise<void>}){
 const {t}=useI18n();const [error,setError]=useState<unknown>(null);const [protein,setProtein]=useState(value.protein_thresholds);const [fibre,setFibre]=useState(value.fibre_thresholds);const [invalid,setInvalid]=useState<Record<string,boolean>>({});
 const [proteinTags,setProteinTags]=useState(value.protein_tags);const [fibreTags,setFibreTags]=useState(value.fibre_tags);
 async function save(event:FormEvent){event.preventDefault();if(Object.values(invalid).some(Boolean))throw new ApiError(422,'INVALID_NUTRIENT');await onSave({expected_revision:value.revision,protein_thresholds:protein,fibre_thresholds:fibre,protein_tags:proteinTags,fibre_tags:fibreTags});}
 return <form onSubmit={event=>{setError(null);void save(event).catch(setError);}}>
  {error!==null&&<p role="alert">{errorText(error)}</p>}
  {protein.map((initial,index)=><DecimalField key={'p'+index} label={t('nutrition.proteinThreshold',{index:index+1})} initial={initial} places={4} positive required onChange={(amount,valid)=>{setProtein(previous=>previous.map((item,i)=>i===index?amount??'':item));setInvalid(previous=>({...previous,['p'+index]:!valid}));}}/>)}
  {fibre.map((initial,index)=><DecimalField key={'f'+index} label={t('nutrition.fibreThreshold',{index:index+1})} initial={initial} places={4} positive required onChange={(amount,valid)=>{setFibre(previous=>previous.map((item,i)=>i===index?amount??'':item));setInvalid(previous=>({...previous,['f'+index]:!valid}));}}/>)}
  <label className="checkbox-row"><input type="checkbox" checked={proteinTags} onChange={event=>setProteinTags(event.target.checked)}/>{t('nutrition.proteinTags')}</label><label className="checkbox-row"><input type="checkbox" checked={fibreTags} onChange={event=>setFibreTags(event.target.checked)}/>{t('nutrition.fibreTags')}</label><button disabled={busy}>{t('nutrition.saveSettings')}</button>
 </form>;
}
