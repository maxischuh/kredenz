import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {formatNumber,formatExactDecimal,withUnit} from '../../i18n/format';

type Nutrition=components['schemas']['NutritionView'];
export function NutritionSummary({value,details=false}:{value:Nutrition;details?:boolean}) {
 const {t,language}=useI18n();
 if(value.status==='unknown')return <p className="muted">{t('nutrition.unknown')}</p>;
 const nutrients=details?['kcal','protein_g','fibre_g','carbs_g','fat_g'] as const:['kcal','protein_g','fibre_g'] as const;
 const intake=value.basis?.endsWith('_intake');
 const source=value.source==='calculated'?'nutrition.sourceCalculated':value.source==='mixed'?'nutrition.sourceMixed':value.source==='planned_intake'?'nutrition.sourcePlanned':'nutrition.sourceMela';
 return <div className="nutrition-summary">
  <p className="eyebrow">{t(intake?'nutrition.intake':value.basis==='source_serving'?'nutrition.sourceServing':'nutrition.perServing')}</p>
  <dl className="nutrients">{nutrients.map(key=><div key={key}><dt>{t(`nutrition.${key}`)}</dt><dd>{value[key]==null?t('values.unknown'):withUnit(formatNumber(value[key]!,language,value.estimated?0:2),key==='kcal'?'kcal':'g')}</dd></div>)}</dl>
  {value.protein_score!=null&&<p className={value.protein_tags_enabled===false?'muted':`protein-band band-${value.protein_band}`} data-testid="protein-score">
   {t('nutrition.proteinScore',{score:value.protein_score_display?formatExactDecimal(value.protein_score_display,language):formatNumber(value.protein_score,language)})}{value.protein_tags_enabled!==false&&value.protein_band&&<> · {t(`nutrition.band.${value.protein_band}`)}</>}
  </p>}
  {(details||value.fibre_tags_enabled!==false)&&value.fibre_score!=null&&<p className={value.fibre_tags_enabled===false?'muted':`protein-band band-${value.fibre_band}`}>{t('nutrition.fibreScore',{score:value.fibre_score_display?formatExactDecimal(value.fibre_score_display,language):formatNumber(value.fibre_score,language)})}{value.fibre_tags_enabled!==false&&value.fibre_band&&<> · {t(`nutrition.fibreBand.${value.fibre_band}`)}</>}</p>}
  {details&&value.protein_rounding_crosses_threshold&&value.protein_score&&<p className="notice">{t('nutrition.roundingNote',{score:formatExactDecimal(value.protein_score,language)})}</p>}
  {value.status==='needs_review'&&<p className="notice">{t('nutrition.review')}</p>}
  {value.estimated&&<p className="muted">{t('nutrition.estimated')}</p>}
  {details&&!value.estimated&&<p className="muted">{t(source)}</p>}
 </div>;
}
