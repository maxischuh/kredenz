import {useState} from 'react';
import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {RecipeContent} from '../library/RecipeContent';
import {ErrorBox,useRead} from '../shopping/common';

/** The recipe in the version that was planned. One read covers the whole plan, also without a connection. */
export function PlannedRecipe({root,plan,version}:{root:string;plan:string;version:string}){
  const {t}=useI18n();const [open,setOpen]=useState(false);
  const recipes=useRead<components['schemas']['RecipeDetail'][]>(open?`${root}/plans/${plan}/recipes`:null);
  const recipe=recipes.data?.find(value=>value.recipe_version_id===version);
  return <details className="planned-recipe" onToggle={event=>setOpen(event.currentTarget.open)}><summary>{t('week.recipe')}</summary>
    {!recipe&&<ErrorBox error={recipes.error}/>}{recipes.loading&&!recipe&&<p role="status">{t('library.loadingDetail')}</p>}
    {recipe&&<><p className="muted">{recipe.servings===null?t('library.unknownServings'):t('servings',{count:Number(recipe.servings)})}</p>
      <RecipeContent ingredients={recipe.ingredients} instructions={recipe.instructions}/>{recipe.notes&&<p className="source-text">{recipe.notes}</p>}</>}
  </details>;
}
