import {BrandMark} from '../../BrandMark';
import {useState} from 'react';
import {useI18n} from '../../i18n';

export function RecipePhoto({url,title,decorative=false}:{url:string|null;title:string;decorative?:boolean}) {
  const {t}=useI18n();const [failed,setFailed]=useState<string|null>(null);
  return <span className="recipe-photo">{url && failed!==url ? <img draggable={false} src={url} alt={decorative?'':t('library.photo',{title})} loading="lazy" decoding="async" onError={()=>setFailed(url)}/> :
    <span className="photo-placeholder"><BrandMark size={50}/><span>{t('library.noPhoto')}</span></span>}</span>;
}
