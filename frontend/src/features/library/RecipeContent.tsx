import {useMemo,useState} from 'react';
import {Icon} from '../../Icon';
import type {components} from '../../api/schema';
import {useI18n} from '../../i18n';
import {parseIngredient,quantityText,splitFacts} from './ingredient';

type Group=components['schemas']['LineGroup'];

function StepText({text}:{text:string}){
  return <>{splitFacts(text).map((part,index)=>index%2?<b key={index}>{part}</b>:part)}</>;
}

/** Ingredients and steps. While cooking, lines can be ticked off and quantities converted; nothing of that is saved. */
export function RecipeContent({ingredients,instructions,servings=null,cooking=false}:{ingredients:Group[];instructions:Group[];servings?:number|null;cooking?:boolean}){
  const {t,language}=useI18n();
  const [target,setTarget]=useState(servings);const [done,setDone]=useState<ReadonlySet<string>>(new Set());
  const parsed=useMemo(()=>ingredients.map(group=>group.lines.map(parseIngredient)),[ingredients]);
  const factor=servings&&target?target/servings:1;
  const Heading=cooking?'h3':'h4',Subheading=cooking?'h4':'h5';
  const adjustable=cooking&&servings&&target&&parsed.flat().some(Boolean);
  const toggle=(key:string)=>setDone(previous=>{const next=new Set(previous);if(!next.delete(key))next.add(key);return next;});
  const tick=(key:string)=>cooking&&<input type="checkbox" className="tick" checked={done.has(key)} onChange={()=>toggle(key)}/>;
  return <div className="recipe-content">
    <div className="ingredients-heading"><Heading>{t('library.ingredients')}</Heading>
      {adjustable&&<div className="portion-stepper" role="group" aria-label={t('recipe.portions')}>
        <button className="icon-button" aria-label={t('recipe.fewer')} disabled={target<=1} onClick={()=>setTarget(Math.max(1,Math.ceil(target)-1))}><Icon name="minus" size={18}/></button>
        <output>{t('servings',{count:target})}</output>
        <button className="icon-button" aria-label={t('recipe.more')} disabled={target>=99} onClick={()=>setTarget(Math.floor(target)+1)}><Icon name="plus" size={18}/></button>
      </div>}
    </div>
    {adjustable&&factor!==1&&<p className="converted" role="status">{t('recipe.converted',{count:servings})} <button className="text-button" onClick={()=>setTarget(servings)}>{t('recipe.reset')}</button></p>}
    {!ingredients.length&&<p>{t('library.noIngredients')}</p>}
    {ingredients.map((group,index)=><div key={index}>{group.title&&<Subheading>{group.title}</Subheading>}
      <ul className="ingredient-list">{group.lines.map((line,position)=>{
        const value=parsed[index][position],key=`i${index}-${position}`;
        const text=value?<><strong className="amount">{quantityText(value,factor,language)}</strong>{' '}<span>{value.rest}</span></>:<span className="unmeasured">{line}</span>;
        return <li key={position}>{cooking?<label>{text}{tick(key)}</label>:<div>{text}</div>}</li>;
      })}</ul></div>)}
    <Heading>{t('library.instructions')}</Heading>
    {!instructions.length&&<p>{t('library.noInstructions')}</p>}
    {instructions.map((group,index)=><div key={index}>{group.title&&<Subheading>{group.title}</Subheading>}
      <ol className="step-list">{group.lines.map((line,position)=>{
        const key=`s${index}-${position}`,text=<span><StepText text={line}/></span>;
        return <li key={position}>{cooking?<label>{text}{tick(key)}</label>:text}</li>;
      })}</ol></div>)}
  </div>;
}
