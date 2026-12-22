import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {formatExactDecimal,formatNumber,withUnit} from '../../i18n/format';

type Nutrition=components['schemas']['NutritionView'];
/** Time, energy and protein density in equal columns, or only the known ones on one line when compact. Spans only, because the Discover card is a button. */
export function KeyFacts({minutes,nutrition,compact=false}:{minutes:number|null;nutrition:Nutrition;compact?:boolean}){
  const {t,language}=useI18n();
  const missing=<><span aria-hidden="true">–</span><span className="sr">{t('values.unknown')}</span></>;
  const score=nutrition.protein_score_display?formatExactDecimal(nutrition.protein_score_display,language):nutrition.protein_score==null?null:formatNumber(nutrition.protein_score,language);
  const band=score!==null&&nutrition.protein_tags_enabled!==false?nutrition.protein_band:null;
  const about=nutrition.estimated?'≈ ':'';
  return <span className={'key-facts'+(compact?' compact':'')}>
    {!(compact&&minutes===null)&&<span className="fact"><span className="fact-value">{minutes===null?missing:t('time.short',{count:minutes})}</span>{' '}<span className="fact-label">{t('facts.time')}</span></span>}{' '}
    {!(compact&&nutrition.kcal==null)&&<span className="fact"><span className="fact-value">{nutrition.kcal==null?missing:about+withUnit(formatNumber(nutrition.kcal,language,0),'kcal')}</span>{' '}<span className="fact-label">{t('nutrition.kcal')}</span></span>}{' '}
    {!(compact&&score===null)&&<span className={'fact'+(band?` protein-band band-${band}`:'')} data-testid="protein-ratio"><span className="fact-value">{compact&&score!==null&&t('nutrition.protein_g')+' '}{score===null?missing:about+score}</span>{' '}<span className="fact-label">{t('facts.protein')}</span>{band&&<span className="sr"> {t(`nutrition.band.${band}`)}</span>}</span>}
  </span>;
}
