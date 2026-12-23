import {Icon} from '../../Icon';
import {useEffect,useRef,useState,type FormEvent} from 'react';
import {navigate,useNavigation} from '../../navigation';
import {pageTop,scrollPage} from '../../page';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {importMela} from '../../api/import';
import {errorText,useI18n} from '../../i18n';
import {useDecimalInput} from '../../i18n/useDecimalInput';
import {formatNumber,formatPercent} from '../../i18n/format';
import {useSession} from '../account/SessionContext';
import {KeyFacts} from './KeyFacts';
import {RecipeContent} from './RecipeContent';
import {RecipePhoto} from './RecipePhoto';
import {RecipeNutritionEditor} from '../nutrition/RecipeNutritionEditor';
import {NutritionSummary} from './NutritionSummary';
import {TypeEditor} from './TypeEditor';
import {TypeReview} from './TypeReview';
import {WebImport} from './WebImport';
import {dishTypes,type DishType} from './types';

type Card=components['schemas']['RecipeCard'];
type Detail=components['schemas']['RecipeDetail'];
type Listing=components['schemas']['RecipeList'];
type Report=components['schemas']['ImportReport'];

function Tags({item}:{item:Pick<Card,'tags'|'manual_tags'>&Partial<Pick<Card,'dish_types'>>}){
  const {t}=useI18n();
  const types=item.dish_types??[],manual=item.manual_tags??[];
  if(!types.length&&!item.tags.length&&!manual.length)return null;
  return <div className="tags">{types.map(value=><span key={'type:'+value} className="dish-type">{t(`dish.${value}`)}</span>)}{item.tags.map(tag=><span key={tag}>{tag}</span>)}{manual.map(tag=><span key={tag}>{t(`nutrition.manual.${tag}`)}</span>)}</div>;
}

export function LibraryView({dataRevision=0}:{dataRevision?:number}) {
  const {me,selected,clear,refresh}=useSession();const {t,language}=useI18n();
  const [items,setItems]=useState<Card[]>([]);const [cursor,setCursor]=useState<string|null>(null);
  const [total,setTotal]=useState(0);
  const [loading,setLoading]=useState(true);const [error,setError]=useState<unknown>(null);
  const [version,setVersion]=useState(0);const route=useNavigation();
  // An open recipe stays open, with its unsaved input, while another destination such as settings is shown.
  const lastRecipe=useRef<string|null>(null);
  if(route.destination==='library')lastRecipe.current=route.household===selected ? route.recipe : null;
  const recipeId=lastRecipe.current;
  const listScroll=useRef(0);
  const [type,setType]=useState<DishType|''>('');const [sorting,setSorting]=useState(false);const [stale,setStale]=useState(false);
  const [detail,setDetail]=useState<Detail|null>(null);const [detailError,setDetailError]=useState<unknown>(null);
  const servings=useDecimalInput();
  const [saving,setSaving]=useState(false);const [file,setFile]=useState<File|null>(null);
  const [progress,setProgress]=useState<number|null>(null);const [report,setReport]=useState<Report|null>(null);
  const [importError,setImportError]=useState<unknown>(null);const fileInput=useRef<HTMLInputElement>(null);
  const alive=useRef(true);const uploadController=useRef<AbortController|null>(null);
  const prefix=`/households/${selected}`;
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;uploadController.current?.abort();};},[]);
  function authenticationFailure(reason:unknown) {
    if(reason instanceof ApiError && reason.status===401)clear();
    if(reason instanceof ApiError && reason.status===404)void refresh().catch(()=>{});
  }
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);setError(null);
    apiRequest<Listing>(prefix+'/recipes'+(type?'?dish_type='+type:''),{signal:controller.signal}).then(result=>{
      if(!controller.signal.aborted){setItems(result.items);setCursor(result.next_cursor);setTotal(result.total);}
    },reason=>{if(!controller.signal.aborted){setError(reason);authenticationFailure(reason);}}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[selected,version,dataRevision,type]);
  useEffect(()=>{
    setDetail(null);setDetailError(null);if(!recipeId)return;
    const controller=new AbortController();
    apiRequest<Detail>(prefix+'/recipes/'+recipeId,{signal:controller.signal}).then(result=>{
      if(controller.signal.aborted)return;
      setDetail(result);servings.reset(result.servings);
    },reason=>{if(!controller.signal.aborted){setDetailError(reason);authenticationFailure(reason);}});
    return ()=>controller.abort();
  },[recipeId,version,selected]);
  async function more() {
    if(!cursor || loading)return;setLoading(true);setError(null);
    try {const result=await apiRequest<Listing>(prefix+'/recipes?cursor='+encodeURIComponent(cursor)+(type?'&dish_type='+type:''));if(alive.current){setItems(previous=>[...previous,...result.items]);setCursor(result.next_cursor);setTotal(result.total);}}
    catch(reason){if(alive.current){setError(reason);authenticationFailure(reason);}}
    finally {if(alive.current)setLoading(false);}
  }
  async function upload(event:FormEvent) {
    event.preventDefault();if(!file || !me)return;
    const controller=new AbortController();uploadController.current=controller;
    setProgress(0);setImportError(null);setReport(null);
    try {const result=await importMela(selected,file,me.csrf_token,setProgress,controller.signal);if(alive.current){setReport(result);setVersion(value=>value+1);}}
    catch(reason){if(alive.current){setImportError(reason);authenticationFailure(reason);}}
    finally {if(alive.current)setProgress(null);}
  }
  async function save(event:FormEvent) {
    event.preventDefault();if(!detail || !me)return;setSaving(true);setDetailError(null);
    try {
      let amount:string;
      try {amount=servings.parse();}catch{throw new ApiError(422,'INVALID_SERVINGS');}
      const result=await apiRequest<Detail>(prefix+'/recipes/'+detail.id,{method:'PATCH',body:JSON.stringify({expected_revision:detail.revision,overrides:{servings:amount}})},me.csrf_token);
      if(alive.current){setDetail(result);setItems(previous=>previous.map(item=>item.id===result.id ? result : item));}
    }catch(reason){if(alive.current){setDetailError(reason);authenticationFailure(reason);}}
    finally {if(alive.current)setSaving(false);}
  }
  useEffect(()=>{requestAnimationFrame(()=>scrollPage(recipeId?0:listScroll.current));},[recipeId]);
  if(recipeId) return <section className="recipe-detail">
    <button className="secondary back" onClick={()=>navigate('library',selected)}><Icon name="back" size={18}/>{t('library.back')}</button>
    {detailError!==null && <p role="alert">{errorText(detailError)} <button onClick={()=>setVersion(value=>value+1)}>{t('actions.retry')}</button></p>}
    {!detail ? <p role="status">{t('library.loadingDetail')}</p> : <>
      <RecipePhoto url={detail.media[0]?.url??null} title={detail.title}/>
      <Tags item={detail}/>
      <h2>{detail.title}</h2>
      {detail.description&&<p className="recipe-intro">{detail.description}</p>}
      <KeyFacts minutes={detail.total_min} nutrition={detail.nutrition}/>
      {(detail.active_min!=null||detail.servings===null)&&<p className="recipe-facts">
        {detail.active_min!=null&&<span>{t('library.activeTime',{time:t('time.minutes',{count:detail.active_min})})}</span>}
        {detail.servings===null&&<span>{t('library.unknownServings')}</span>}</p>}
      {detail.warnings.map((code,index)=><p className="notice" key={index}>{errorText({code})}</p>)}
      {detail.needs_review && <p className="notice">{t('library.overrideReview')}</p>}
      {detail.servings_estimated && <p className="notice">{t('dish.servingsEstimated')}</p>}
      {detail.questions.length>0 && <div className="notice"><p>{t('dish.questions')}</p><ul>{detail.questions.map((question,index)=><li key={index}>{question}</li>)}</ul></div>}
      <RecipeContent key={detail.id+':'+detail.recipe_version_id+':'+detail.servings} ingredients={detail.ingredients} instructions={detail.instructions} servings={detail.servings===null?null:Number(detail.servings)} cooking/>
      {detail.notes && <><h3>{t('library.notes')}</h3><p className="source-text recipe-notes">{detail.notes}</p></>}
      <TypeEditor key={detail.id+':'+detail.facts_revision} root={prefix} csrf={me!.csrf_token} recipe={detail} onSaved={facts=>{
        const changed={dish_types:facts.dish_types,treat:facts.treat,type_origin:facts.type_origin};
        setDetail(previous=>previous?{...previous,...changed,facts_revision:facts.revision}:previous);
        setItems(previous=>previous.map(item=>item.id===facts.recipe_id?{...item,...changed}:item));
      }}/>
      <h3>{t('recipe.nutrition')}</h3>
      <NutritionSummary value={detail.nutrition} details/>
      <RecipeNutritionEditor household={selected} recipeId={detail.id} csrf={me!.csrf_token} onChanged={value=>{
        if(value.recipe_version_id!==detail.recipe_version_id){setVersion(previous=>previous+1);return;}
        setDetail(previous=>previous?{...previous,nutrition:value.effective,revision:value.revision,manual_tags:value.manual_tags as Detail['manual_tags']}:previous);
        setItems(previous=>previous.map(item=>item.id===value.recipe_id?{...item,nutrition:value.effective,revision:value.revision,manual_tags:value.manual_tags as Card['manual_tags']}:item));
      }}/>
      <details className="yield" open={detail.needs_review}>
        <summary>{t('library.editYield')}</summary>
      <form className="servings-form" onSubmit={save}>
        <label htmlFor="recipe-servings">{t('library.servings')}</label>
        <input id="recipe-servings" inputMode="decimal" value={servings.value} placeholder={t('library.servingExample')} onChange={event=>servings.change(event.target.value)} onInvalid={event=>event.currentTarget.setCustomValidity(t('validation.required'))} onInput={event=>event.currentTarget.setCustomValidity('')} required/>
        <button disabled={saving}>{t(saving?'library.saving':'library.saveServings')}</button>
      </form>
      </details>
      <details className="source-information"><summary>{t('library.source')}</summary>
        {detail.source_title && <p>{t('library.sourceTitle',{title:detail.source_title})}</p>}
        <p>{t('library.sourceYield',{yield:detail.source_yield??t('values.unknown')})}</p>
        {detail.source_url ? <a href={detail.source_url} target="_blank" rel="noopener noreferrer">{detail.source_label||detail.source_url}</a> : <p>{detail.source_label||t('library.noSource')}</p>}
        {detail.nutrition_raw && <p className="source-text">{detail.nutrition_raw}</p>}

      </details>
    </>}
  </section>;
  return <section className="library-view" aria-labelledby="library-title">
    <div className="section-heading"><h2 id="library-title">{t('nav.library')}</h2><span className="recipe-count">{t('library.recipeCount',{count:total})}</span></div>
    <details className="import-panel"><summary><Icon name="upload" size={18}/>{t('import.title')}</summary>
      <WebImport key={selected} root={prefix} csrf={me!.csrf_token} onImported={()=>setVersion(value=>value+1)} onOpen={recipe=>{listScroll.current=pageTop();navigate('library',selected,recipe);}} onFailure={authenticationFailure}/>
      <h3>{t('import.fileTitle')}</h3>
      <p id="import-hint">{t('import.hint')}</p>
      <form onSubmit={upload}>
        <input hidden ref={fileInput} type="file" accept=".melarecipe,.melarecipes,.json" aria-label={t('import.choose')} onChange={event=>setFile(event.target.files?.[0]??null)}/>
        <button className="secondary" type="button" aria-describedby="import-hint" disabled={progress!==null} onClick={()=>fileInput.current?.click()}>{t('import.choose')}</button>
        <p className="file-name">{file?.name??t('import.noFile')}</p>
        <button disabled={!file||progress!==null}>{t('import.start')}</button>
      </form>
      {progress!==null && <div role="status"><p>{progress>=1?t('import.processing'):t('import.uploading',{percent:formatPercent(progress,language)})}</p><progress value={progress} max={1} aria-label={t('import.progress')}/></div>}
      {importError!==null && <p role="alert">{errorText(importError)}</p>}
      {report && <div className="import-report" role="status" data-testid="import-report"><h3>{t('import.complete')}</h3><dl>
        {(['created','updated','unchanged','failed','warnings'] as const).map(key=><div key={key}><dt>{t(`import.${key}`)}</dt><dd data-testid={`import-${key}`}>{formatNumber(report[key],language,0)}</dd></div>)}
      </dl>{report.errors.map((message,index)=><p key={index} className={message.severity==='error'?'notice':''}>{t('import.entryMessage',{index:message.entry_index,message:errorText(message)})}</p>)}</div>}
    </details>
    {(items.length>0||type)&&<div className="library-tools">
      {!sorting&&<label><span className="sr">{t('dish.filter')}</span><select value={type} onChange={event=>setType(event.target.value as DishType|'')}><option value="">{t('dish.all')}</option>{dishTypes.map(value=><option key={value} value={value}>{t(`dish.${value}`)}</option>)}</select></label>}
      <button className="secondary" aria-expanded={sorting} onClick={()=>{setSorting(!sorting);if(sorting&&stale){setStale(false);setVersion(value=>value+1);}}}>{t(sorting?'dish.done':'dish.sort')}</button>
    </div>}
    {sorting&&<TypeReview root={prefix} csrf={me!.csrf_token} onChanged={()=>setStale(true)}/>}
    {error!==null && <p role="alert">{errorText(error)} <button onClick={()=>setVersion(value=>value+1)}>{t('actions.retry')}</button></p>}
    {loading && <p role="status">{t('library.loading')}</p>}
    {!loading && !error && !items.length && type && <p className="muted">{t('dish.none')}</p>}
    {!loading && !error && !items.length && !type && <div className="empty-library"><Icon name="books" size={48}/><h3>{t('library.emptyTitle')}</h3><p>{t('library.emptyDescription')}</p></div>}
    <div className="recipe-grid" hidden={sorting}>{items.map((item,index)=><article key={item.id} className="recipe-card">
      {index===0&&<Tags item={item}/>}
      <h3 className="recipe-title"><button className="card-open" onClick={()=>{listScroll.current=pageTop();navigate('library',selected,item.id);}} title={t('library.open',{title:item.title})}>{item.title}</button></h3>
      <RecipePhoto url={item.thumbnail_url} title={item.title} decorative/>
      <div className="card-information"><KeyFacts minutes={item.total_min} nutrition={item.nutrition} compact={index>0}/>
        {index>0&&<Tags item={item}/>}
        {item.nutrition.status!=='complete'&&<p className={item.nutrition.status==='needs_review'?'review':'muted'}>{t(item.nutrition.status==='needs_review'?'nutrition.review':item.nutrition.status==='partial'?'nutrition.partialDay':'nutrition.unknown')}</p>}
      </div>
    </article>)}</div>
    {cursor && !sorting && <button className="load-more" disabled={loading} onClick={()=>void more()}>{t('library.more')}</button>}
  </section>;
}
