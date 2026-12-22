import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {useRead} from '../shopping/common';

type Part=components['schemas']['SharedPart'];
/** Preparation that appears in several dishes of the week and only needs to be done once. */
export function SharedParts({root,planId,revision}:{root:string;planId:string;revision:number}){
  const {t}=useI18n();const parts=useRead<Part[]>(`${root}/plans/${planId}/shared-parts`,revision);
  if(!parts.data?.length)return null;
  return <details className="shared-parts"><summary>{t('parts.title',{count:parts.data.length})}</summary><p className="muted">{t('parts.hint')}</p>
    <ul>{parts.data.map(part=><li key={part.name}><strong>{part.name}</strong><p className="muted">{part.titles.join(' · ')}</p></li>)}</ul></details>;
}
