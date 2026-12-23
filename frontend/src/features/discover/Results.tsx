import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {destinationHref} from '../../navigation';
import {RecipePhoto} from '../library/RecipePhoto';
import type {Round} from './Deck';

type Card=components['schemas']['RecipeCard'];
function Tile({recipe}:{recipe:Card}){return <><RecipePhoto url={recipe.thumbnail_url} title={recipe.title} decorative/><span>{recipe.title}</span></>;}

/** What everyone agreed on, by category and against what the week needs. */
export function Matches({round,household}:{round:Round;household:string}){
  const {t}=useI18n();
  return <div className="matches">{round.groups.map(group=><section key={group.dish_type} aria-label={t(`discover.goal.${group.dish_type}`)}>
    <h4>{t(`discover.goal.${group.dish_type}`)}<span>{t('discover.count',{found:group.found.length,needed:group.needed})}</span></h4>
    {group.found.length>0&&<ul className="dish-tiles">{group.found.map(recipe=><li key={recipe.id}><a href={destinationHref('library',household,recipe.id)}><Tile recipe={recipe}/></a></li>)}</ul>}
  </section>)}</div>;
}

/** Everything this person said, folded away and sorted by answer. */
export function OwnChoices({round,onChange}:{round:Round;onChange?:(recipe:string)=>void}){
  const {t}=useI18n();
  if(!round.own_choices.length)return null;
  return <details className="own-choices"><summary>{t('discover.own',{count:round.own_choices.length})}</summary>
    {(['favorite','yes','maybe','no'] as const).map(choice=>({choice,items:round.own_choices.filter(item=>item.choice===choice)})).filter(group=>group.items.length).map(({choice,items})=>
      <section key={choice} aria-label={t(`discover.${choice}`)}><h4>{t(`discover.${choice}`)}<span>{items.length}</span></h4>
        <ul className="dish-tiles">{items.map(({recipe})=><li key={recipe.id}>{onChange?<button aria-label={t('discover.editChoice',{title:recipe.title})} onClick={()=>onChange(recipe.id)}><Tile recipe={recipe}/></button>:<div><Tile recipe={recipe}/></div>}</li>)}</ul>
      </section>)}
  </details>;
}
