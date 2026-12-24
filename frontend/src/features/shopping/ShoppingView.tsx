import {Icon} from '../../Icon';
import {useEffect,useRef,useState,useId,type CSSProperties,type ReactNode} from 'react';
import {useShoppingSync} from '../../offline/useShoppingSync';
import {decide,withAnswers} from '../../offline/settle';
import type {Action} from '../../offline/actions';
import {changeAction,discardAction,type Pending} from '../../offline/storage';
import {useActions,useOperationId} from '../../offline/useActions';
import {useLate} from '../../offline/useLate';
import {initial as initialOf,pictureOf,type AvatarColor,type Person} from '../account/Avatar';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {locales,translate,useI18n} from '../../i18n';
import {formatAmount,formatDate,formatTimestamp} from '../../i18n/format';
import {destinationHref} from '../../navigation';
import {useSession} from '../account/SessionContext';
import {Amount,amountText,CategoryPicker,ErrorBox,Form,passing,SectionName,StateName,UnitPicker,sections,useAction,useRead,type Component,type Lot,type Shopping,type Store} from './common';
import {ComponentsPanel} from './ComponentsPanel';
import {InventoryPanel,type PurchaseOption} from './InventoryPanel';
import {PurchasesPanel} from './PurchasesPanel';
import {QuantityField} from './QuantityField';
import {StoresPanel} from './StoresPanel';

type Summary=components['schemas']['PlanSummary'];type Item=components['schemas']['ShoppingItemView'];type Batch=components['schemas']['ProductionSummary'];
type Pane='list'|'purchases'|'inventory'|'components'|'stores';

function ManualForm({root,csrf,onSaved,initial,itemNumber}:{root:string;csrf:string;onSaved:()=>void;initial:Item|null;itemNumber?:number}){
 const {t}=useI18n();const action=useAction();const {record}=useActions();const operation=useOperationId();const [label,setLabel]=useState(initial?.label??'');const [quantity,setQuantity]=useState(initial?.required_qty??null);
 const [unit,setUnit]=useState(initial?.unit??'count');const [category,setCategory]=useState(()=>sections.find(value=>value===initial?.category)??'miscellaneous');const [invalid,setInvalid]=useState(false);
 return <Form label={initial?t('shopping.editManualNamed',{label:initial.label,number:itemNumber??1}):t('shopping.addManual')} onSubmit={()=>void action.run(async()=>{
  if(invalid||!quantity)throw new ApiError(422,'INVALID_QUANTITY');
  const body={label,quantity,unit,category};
  if(!initial)return record({kind:'manual_item',id:operation(body),label,body,checked:false,touches:[]});
  await apiRequest<Item>(root+'/shopping-items/'+initial.id+'/manual',{method:'PATCH',body:JSON.stringify({...body,expected_revision:initial.revision})},csrf);
 },onSaved)}><ErrorBox error={action.error}/><label>{t('shopping.label')}<input value={label} onChange={event=>setLabel(event.target.value)} required maxLength={300}/></label>
  <QuantityField label={t('shopping.quantity')} initial={quantity} positive required onChange={(value,valid)=>{setQuantity(value);setInvalid(!valid);}}/>
  <UnitPicker value={unit} onChange={setUnit}/><CategoryPicker value={category} onChange={setCategory}/><button disabled={action.busy}>{t(initial?'shopping.save':'shopping.addManual')}</button>
 </Form>;
}

/** A choice the server rejected and that needs a person, shown where the choice was made. */
function SyncConflict({item,rejected,desired,stale,offline,onResolve}:{item?:Item;rejected:Pending;desired:boolean;stale:boolean;offline:boolean;onResolve:(keepLocal:boolean)=>void}){
 const {t,language}=useI18n();const {seen}=rejected;const Heading=item?'h5':'h3';
 // The need can change while the amount to buy stays the same, for example after buying more than needed.
 const bought=!!item&&seen?.quantity===item.purchase_qty;const before=seen&&amountText(bought?seen.needed:seen.quantity,seen.unit,language);const after=item&&amountText(bought?item.required_qty:item.purchase_qty,item.unit,language);
 return <section className="sync-conflicts" aria-label={t('sync.conflicts')} tabIndex={-1}><Heading>{item?t('sync.conflicts'):seen?.label??t('sync.removedItem')}</Heading><p>{translate('errors.'+(rejected.error??'REVISION_CONFLICT'))}</p>
  {item&&before&&after&&before!==after&&<p>{t('sync.amountChanged',{before,after})}</p>}
  <p>{t('sync.yourState',{state:t(desired?'sync.checked':'sync.unchecked')})}</p>{item&&<p>{t('sync.serverState',{state:t(item.checked?'sync.checked':'sync.unchecked')})}</p>}
  <button className="secondary" type="button" onClick={()=>onResolve(false)}>{t('sync.useServer')}</button>
  {item&&<button type="button" disabled={offline||item.required_qty==='0'||item.revision<(rejected.serverRevision??0)||(!item.manual&&stale)} onClick={()=>onResolve(true)}>{t('sync.useMine')}</button>}
 </section>;
}

type Buyer={own:boolean;login:string;color:AvatarColor;initial:string;picture:string|null};
function ShoppingRow({root,csrf,onSaved,item,batches,itemNumber,onCheck,waiting,choice,blocked,conflict,asks,onAsk,buyer}:{root:string;csrf:string;onSaved:()=>void;item:Item;batches:Batch[];itemNumber:number;onCheck:(checked:boolean)=>void;waiting:boolean;choice?:boolean;blocked:boolean;conflict?:ReactNode;asks:boolean;onAsk:()=>void;buyer:Buyer|null}){
 const {t}=useI18n();const action=useAction();const input=useId();
 const checked=choice??item.checked;const by=checked?buyer:null;const boughtBy=by&&(by.own?t('shopping.boughtByMe'):t('shopping.boughtBy',{login:by.login}));
 return <li className={waiting?'shopping-item waiting':'shopping-item'} data-item-id={item.id}>
  <div className="item-line">
    {asks?<button type="button" id={input} className="tick ask" aria-label={t('sync.ask',{label:item.label})} onClick={onAsk}>?</button>:
    <input id={input} type="checkbox" className={by&&!by.own?'tick theirs':'tick'} aria-label={t('sync.checkItem',{label:item.label,number:itemNumber})} title={boughtBy||undefined}
      data-color={by?.color} data-initial={by?.initial} style={by?.picture?{'--picture':`url("${by.picture}")`} as CSSProperties:undefined}
      checked={checked} disabled={blocked||item.required_qty==='0'} onChange={event=>onCheck(event.target.checked)}/>}
    <div><h4><label htmlFor={input}>{item.label}</label></h4>
      {!item.manual&&<small><StateName value={item.state}/></small>}
      {/* A waiting change shows at the tick: a line that comes and goes would move the list. */}
      <span className={item.required_qty==='0'?'item-status':'sr'}>{t(waiting?'sync.pending':item.checked?'shopping.covered':'shopping.outstanding')}</span>
    </div>
    <label htmlFor={input} className="purchase-amount"><Amount value={item.purchase_qty} unit={item.unit}/>{item.packages!==null&&<span className="package-count">{t('shopping.packages',{count:item.packages})}</span>}</label>
  </div>
  {conflict}
  <details className="item-details">
    <summary aria-label={t('shopping.lineDetails',{label:item.label})}><Icon name="next" size={17}/></summary>
    <h5>{t('shopping.details')}</h5>{boughtBy&&<p>{boughtBy}</p>}
  <dl className="shopping-metrics"><div><dt>{t('shopping.net')}</dt><dd><Amount value={item.required_qty} unit={item.unit}/></dd></div><div><dt>{t('shopping.stockUsed')}</dt><dd><Amount value={item.stock_qty} unit={item.unit}/></dd></div><div><dt>{t('shopping.leftover')}</dt><dd><Amount value={item.leftover_qty} unit={item.unit}/></dd></div></dl>
  <dl className="shopping-metrics"><div><dt>{t('shopping.gross')}</dt><dd><Amount value={item.gross_qty} unit={item.unit}/></dd></div><div><dt>{t('shopping.bought')}</dt><dd><Amount value={item.purchased_qty} unit={item.unit}/></dd></div></dl>
   {!!item.production_ids.length&&<ul>{item.production_ids.map(id=><li key={id}>{batches.find(batch=>batch.id===id)?.title??item.label}</li>)}</ul>}
  {item.manual&&<details><summary>{t('shopping.editManual')}</summary><ManualForm key={item.id+':'+item.revision} root={root} csrf={csrf} onSaved={onSaved} initial={item} itemNumber={itemNumber}/><ErrorBox error={action.error}/><button type="button" className="secondary" disabled={action.busy} onClick={()=>void action.run(()=>apiRequest<void>(root+'/shopping-items/'+item.id+'/manual?expected_revision='+item.revision,{method:'DELETE'},csrf),onSaved)}>{t('shopping.remove')}</button></details>}
  </details>
 </li>;
}

/** Items added without a connection. They can be ticked right away and join the shared list later. */
function WaitingItems({rows}:{rows:Action[]}){
 const {t}=useI18n();const [ticks,setTicks]=useState<Map<string,boolean>>(new Map());
 // Shows the tick at once and takes it back if this device cannot save it.
 function tick(item:Action,checked:boolean){
  setTicks(previous=>new Map(previous).set(item.id,checked));
  void changeAction(item.sequence!,{checked}).catch(()=>setTicks(previous=>{const next=new Map(previous);next.delete(item.id);return next;}));
 }
 const items=rows.flatMap(row=>row.kind==='manual_item'&&row.status!=='conflict'?[row]:[]);
 if(!items.length)return null;
 return <section className="shopping-section waiting-items" aria-label={t('offline.pendingItems')}><h3>{t('offline.pendingItems')}</h3><p className="muted">{t('offline.pendingItemsHint')}</p>
  <ul className="shopping-items">{items.map(item=><li key={item.id} className="shopping-item waiting"><div className="item-line">
    <input id={'waiting-'+item.id} type="checkbox" className="tick" aria-label={t('offline.bought',{label:item.label})} checked={ticks.get(item.id)??item.checked} onChange={event=>tick(item,event.target.checked)}/>
    <div><h4><label htmlFor={'waiting-'+item.id}>{item.label}</label></h4></div>
    <label htmlFor={'waiting-'+item.id} className="purchase-amount"><Amount value={item.body.quantity} unit={item.body.unit}/></label></div>
   <button type="button" className="icon-button remove-waiting" title={t('offline.removeItem',{label:item.label})} aria-label={t('offline.removeItem',{label:item.label})} onClick={()=>void discardAction(item)}><Icon name="no" size={17}/></button>
  </li>)}</ul>
 </section>;
}

export function ShoppingView({active,onRecipesChanged}:{active:boolean;onRecipesChanged?:()=>void}){
 const {t,language}=useI18n();const {me,selected}=useSession();const root=`/households/${selected}`;const csrf=me!.csrf_token;
 const [pane,setPane]=useState<Pane>('list');const [version,setVersion]=useState(0);const [planId,setPlanId]=useState('');const [storeChoice,setStoreChoice]=useState<string|null>(null);const [manualGeneration,setManualGeneration]=useState(0);
 // This view stays mounted on every screen so the list remains synchronized and available
 // offline. Only the plans and the list are kept fresh in the background; everything else
 // loads on the first visit, refreshes on return and stays put while hidden to keep drafts.
 const [visited,setVisited]=useState(false);const [setupVersion,setSetupVersion]=useState(0);const activeRef=useRef(active);activeRef.current=active;
 useEffect(()=>{if(active){setVisited(true);setSetupVersion(value=>value+1);}},[active]);
 const [reviewed,setReviewed]=useState(false);useEffect(()=>{if(pane==='purchases')setReviewed(true);},[pane]);
 const setup=visited?root:null;
 const plans=useRead<Summary[]>(root+'/plans',version);const stores=useRead<Store[]>(setup&&setup+'/stores',setupVersion);const definitions=useRead<Component[]>(setup&&setup+'/components',setupVersion);
 const lots=useRead<Lot[]>(setup&&setup+'/lots',setupVersion);const batches=useRead<Batch[]>(setup&&setup+'/productions',setupVersion);const action=useAction();
 const shopping=useRead<Shopping>(planId?root+'/plans/'+planId+'/shopping':null,version);
 const reload=()=>{setVersion(value=>value+1);if(activeRef.current)setSetupVersion(value=>value+1);};
 const {rows:waiting}=useActions();const sync=useShoppingSync(shopping.data,plans.data,reload);const availablePlans=plans.data??sync.cache?.plans??[];const confirmed=availablePlans.filter(value=>value.state==='confirmed');
 useEffect(()=>{if(!availablePlans.length)return;setPlanId(previous=>availablePlans.some(value=>value.id===previous&&value.state==='confirmed')?previous:availablePlans.find(value=>value.id===sync.cache?.value.plan_id&&value.state==='confirmed')?.id??availablePlans.find(value=>value.state==='confirmed')?.id??'');},[plans.data,sync.cache?.plans]);
 useEffect(()=>{if(shopping.data&&storeChoice===null)setStoreChoice(shopping.data.store_id??'');},[shopping.data,storeChoice]);
 const loaded=shopping.data??(sync.cache?.value.plan_id===planId?sync.cache.value:null);const value=loaded&&withAnswers(loaded,sync.answers);const offline=sync.connection==='offline';const chosenStore=storeChoice??value?.store_id??'';const stale=!!value&&(value.stale||chosenStore!==(value.store_id??''));
 // A list that was outdated from the start explains itself. One that becomes outdated while someone reads it only says so in the status line.
 const [announced,setAnnounced]=useState(false);const loadedOnce=!!value&&active;const staleNow=useRef(false);staleNow.current=!!value?.stale;
 useEffect(()=>{setAnnounced(loadedOnce&&staleNow.current);},[loadedOnce,planId]);
 const explained=stale&&(announced||chosenStore!==(value?.store_id??''));
 // What is sent within a moment needs no message; only a lasting wait shows.
 const late=useLate(sync.rows.length>0);const waits=offline||late;
 const people=useRead<Person[]>(setup&&setup+'/members',setupVersion);
 function buyerOf(item:Item):Buyer|null{
  const mine=sync.choices.get(item.id)===true&&!item.checked;const id=mine?me!.user_id:item.purchased_by;if(!id)return null;
  if(id===me!.user_id)return {own:true,login:me!.login,color:me!.avatar?.color??'orange',initial:'',picture:null};
  const person=people.data?.find(value=>value.user_id===id);
  return person?{own:false,login:person.login,color:person.avatar.color,initial:initialOf(person.login),picture:pictureOf(selected,person)}:null;
 }
 const purchases:PurchaseOption[]=[];
 for(const section of value?.sections??[])for(const item of section.items)if(item.ingredient_id&&item.purchased_qty!=='0')purchases.push({id:item.id,ingredientId:item.ingredient_id,label:item.label,unit:item.unit,quantity:item.purchased_qty});
 for(const conflict of value?.conflicts??[])if(conflict.code==='SHOPPING_RETAINED_PURCHASE'&&conflict.source_id&&conflict.params?.ingredient_id&&!purchases.some(item=>item.id===conflict.source_id))purchases.push({id:conflict.source_id,ingredientId:conflict.params.ingredient_id,label:conflict.params.label,unit:conflict.params.unit,quantity:conflict.params.quantity});
 function calculate(){if(!value)return;void action.run(()=>apiRequest<Shopping>(root+'/plans/'+value.plan_id+'/shopping/recalculate',{method:'POST',body:JSON.stringify({expected_revision:value.plan_revision,expected_list_revision:value.revision,store_id:chosenStore||null})},csrf),result=>{shopping.setData(result);setStoreChoice(result.store_id??'');reload();});}
 const positions=new Map((value?.sections.flatMap(section=>section.items)??[]).map((item,index)=>[item.id,index+1]));
 const listed=new Map((value?.sections.flatMap(section=>section.items)??[]).map(item=>[item.id,item]));
 // Rejected choices that settle themselves with the next list are only waiting, so no question flashes up.
 const conflicts=new Map([...sync.conflicts].filter(([id])=>decide(sync.rows.filter(row=>row.itemId===id),listed.get(id),!!value?.stale)==='ask'));
 const conflictFor=(id:string,item?:Item)=>conflicts.has(id)?<SyncConflict key={id} item={item} rejected={conflicts.get(id)!} desired={sync.pendingByItem.get(id)!.checked} stale={!!value?.stale} offline={offline} onResolve={keepLocal=>void sync.resolve(id,keepLocal,item)}/>:undefined;
 // Questions open on request, so no box pushes the list away while someone is ticking.
 const [asking,setAsking]=useState(false);useEffect(()=>{if(!conflicts.size)setAsking(false);},[conflicts.size]);
 function review(){setPane('list');setAsking(true);requestAnimationFrame(()=>{const first=document.querySelector<HTMLElement>('.sync-conflicts');first?.focus({preventScroll:true});first?.scrollIntoView({block:'center'});});}
 const collator=new Intl.Collator(locales[language],{numeric:true});
 const [tools,setTools]=useState(false);
 const items=value?.sections.flatMap(section=>section.items)??[];
 const done=items.filter(item=>sync.choices.get(item.id)??item.checked).length;
 const complete=done>0&&done===items.length&&!stale&&!value?.conflicts.length&&!conflicts.size;
 const calculateButton=<button className="recalculate-shopping" disabled={action.busy||!value||offline} onClick={calculate}>{t('shopping.recalculate')}</button>;
 return <section className="shopping-view" aria-labelledby="shopping-title">
  <div className="section-heading">
    <h2 id="shopping-title">{t('nav.shopping')}</h2>
    <div className="toolbar">
      {pane!=='list'&&<button className="secondary" onClick={()=>setPane('list')}><Icon name="back" size={16}/>{t('shopping.list')}</button>}
      <button className="icon-button" title={t('shopping.reload')} aria-label={t('shopping.reload')} onClick={reload}><Icon name="reset" size={19}/></button>
      <button className="icon-button tools-toggle" title={t('shopping.tools')} aria-label={t('shopping.tools')} aria-expanded={tools} onClick={()=>setTools(!tools)}><Icon name="sliders" size={20}/></button>
    </div>
  </div>
  {tools&&<nav className="shopping-tools" aria-label={t('shopping.tools')}>{(['list','purchases','inventory','components','stores'] as const).filter(name=>name!==pane&&name!=='list').map(name=>
    <button type="button" key={name} className="secondary" disabled={offline} onClick={()=>{setPane(name);setTools(false);}}>{t(`shopping.${name}`)}<Icon name="next" size={17}/></button>)}</nav>}
  <ErrorBox error={[plans,stores,definitions,lots,batches].map(read=>read.error).find(error=>error!==null&&!(value&&passing(error)))}/>
  <div className="sync-status" aria-live="polite">
    <div className="sync-line">
      {/* The count takes the place of the hint, so it can come and go without moving the list below. */}
      {conflicts.size>0?<button type="button" className="review-changes" onClick={review}>{t('sync.reviewCount',{count:conflicts.size})}</button>
        :stale&&!explained?<button type="button" className="review-changes" disabled={action.busy||offline} title={t('shopping.stale')} onClick={calculate}>{t('shopping.staleShort')}</button>
        :waits&&sync.rows.length>0?<span>{t('sync.queuedCount',{count:sync.rows.length})}</span>
        :offline&&sync.cache?<span>{t('offline.copy',{at:formatTimestamp(sync.cache.savedAt,me!.households.find(value=>value.id===selected)!.timezone,language)})}</span>
        :<span>{pane==='list'&&t('shopping.scope')}</span>}
      <button type="button" className="sync-now" title={t('sync.retry')} onClick={sync.retry}>
        <Icon name={offline?'offline':'cloud'} size={17}/>{t(`sync.connection.${sync.connection}`)}<span className="sr">{t('sync.retry')}</span>
      </button>
    </div>
    <ErrorBox error={passing(sync.error)?null:sync.error}/>
  </div>
  {asking&&[...conflicts.keys()].filter(id=>!listed.has(id)).map(id=>conflictFor(id))}
  <div className="shopping-list" hidden={pane!=='list'}><h3 className="sr">{t('shopping.list')}</h3><ErrorBox error={value&&passing(shopping.error)?action.error:shopping.error??action.error}/>
   {plans.loading&&!plans.data&&<p role="status">{t('shopping.loading')}</p>}
   {!plans.loading&&!confirmed.length&&<div className="empty-library"><p>{t('shopping.noPlans')}</p><a href={destinationHref('week',selected)}>{t('shopping.openWeek')}</a></div>}
   {!!confirmed.length&&<>
    {items.length>0&&<div className="list-progress">
      <progress value={done} max={items.length} aria-label={t('shopping.progress',{done,total:items.length})}/>
      <span>{complete&&<Icon name="spark" size={15}/>}{done} / {items.length}{complete&&' · '+t('shopping.done')}</span>
    </div>}
    <details className="list-options"><summary>{t('shopping.options')}{chosenStore&&' · '+(stores.data?.find(store=>store.id===chosenStore)?.name??t('values.unknown'))}</summary>
    <label>{t('shopping.choosePlan')}<select disabled={offline} aria-label={t('shopping.choosePlan')} value={planId} onChange={event=>setPlanId(event.target.value)}>{confirmed.map(plan=><option key={plan.id} value={plan.id}>{t('shopping.weekOption',{date:formatDate(plan.week_start,language)})}</option>)}</select></label>
    <p className="muted">{t('shopping.sharedScope')}</p>
    <label>{t('shopping.chooseStore')}<select disabled={offline} aria-label={t('shopping.chooseStore')} value={chosenStore} onChange={event=>setStoreChoice(event.target.value)}><option value="">{t('shopping.defaultStore')}</option>{(stores.data??[]).map(store=><option key={store.id} value={store.id}>{store.name}</option>)}</select></label>
    {!explained&&<>{stale&&<p>{t('shopping.stale')}</p>}{calculateButton}</>}
    </details>
    {shopping.loading&&!value&&<p role="status">{t('shopping.loading')}</p>}
    {explained&&<p className="notice" role="status">{t('shopping.stale')}</p>}
    {explained&&calculateButton}
    {value&&<>
     {!!value.conflicts.length&&<details className="shopping-conflicts" open><summary>{t('shopping.conflicts')}</summary><ul>{value.conflicts.map((conflict,index)=>{
      const params={...conflict.params};if(params.quantity)params.quantity=formatAmount(params.quantity,params.unit??'',language);if(params.unit==='count')params.unit=t('nutrition.unit.count');
      const lot=lots.data?.find(item=>item.id===conflict.lot_id);const batch=batches.data?.find(item=>item.id===conflict.production_id);
      return <li key={conflict.code+':'+(conflict.source_id??'')+index}><p>{translate('errors.'+conflict.code,params)}</p>{conflict.raw_line&&<p className="original-line">{conflict.raw_line}</p>}{lot&&<p>{lot.label} · {lot.location}</p>}{batch&&<p>{batch.title}</p>}
       {['SHOPPING_SOURCE_VERSION_CHANGED','SHOPPING_PLAN_BASIS_CHANGED'].includes(conflict.code)?<a href={destinationHref('week',selected)}>{t('shopping.openWeek')}</a>:<button type="button" className="secondary" disabled={offline} onClick={()=>setPane(conflict.lot_id?'inventory':'purchases')}>{t('shopping.review')}</button>}
      </li>;
     })}</ul></details>}
     {!!value.components.length&&<details className="shopping-card"><summary>{t('shopping.componentProduction')}</summary>{value.components.map(component=><div key={component.batch_key}><h4>{component.name}</h4><dl className="shopping-metrics"><div><dt>{t('shopping.gross')}</dt><dd><Amount value={component.required_qty} unit={component.unit}/></dd></div><div><dt>{t('shopping.stockUsed')}</dt><dd><Amount value={component.stock_qty} unit={component.unit}/></dd></div><div><dt>{t('shopping.residual')}</dt><dd><Amount value={component.residual_qty} unit={component.unit}/></dd></div></dl></div>)}</details>}
     {!value.sections.some(section=>section.items.length)&&<div className="empty-library"><h4>{t('shopping.empty')}</h4><p>{t('shopping.emptyHint')}</p></div>}
     {value.sections.filter(section=>section.items.length>0).map(section=><section className="shopping-section" key={section.code} aria-label={section.label??translate('shopping.section.'+section.code)}><h3><SectionName code={section.code} label={section.label}/></h3>
      <ul className="shopping-items">{[...section.items].sort((a,b)=>collator.compare(a.label,b.label)||a.id.localeCompare(b.id)).map(item=><ShoppingRow key={item.id} root={root} csrf={csrf} onSaved={reload} item={item} itemNumber={positions.get(item.id)!} batches={batches.data??[]} onCheck={checked=>void sync.enqueue(item,checked)} waiting={waits&&sync.pendingByItem.has(item.id)} choice={sync.choices.get(item.id)} blocked={conflicts.has(item.id)||(!item.manual&&stale)} conflict={asking&&conflictFor(item.id,item)} asks={conflicts.has(item.id)&&!asking} onAsk={review} buyer={buyerOf(item)}/>)}</ul>
     </section>)}
     <WaitingItems rows={waiting}/>
     {offline&&<p className="muted">{t('sync.offlineHint')}</p>}
     <details className="manual-add" onToggle={event=>{
       if(event.currentTarget.open)event.currentTarget.scrollIntoView({block:'start'});
     }}><summary><Icon name="plus" size={18}/>{t('shopping.addManual')}</summary><p>{t('shopping.manualHint')}</p><ManualForm key={manualGeneration} root={root} csrf={csrf} onSaved={()=>{setManualGeneration(previous=>previous+1);reload();}} initial={null}/></details>
    </>}
   </>}
  </div>
  <div hidden={pane!=='purchases'}>{reviewed&&<PurchasesPanel root={root} csrf={csrf} onSaved={reload} onRecipesChanged={onRecipesChanged} components={definitions.data??[]} version={setupVersion}/>}</div>
  <div hidden={pane!=='components'}><ComponentsPanel root={root} csrf={csrf} onSaved={reload} values={definitions.data??[]}/></div>
  <div hidden={pane!=='inventory'}><InventoryPanel root={root} csrf={csrf} onSaved={reload} values={lots.data??[]} definitions={definitions.data??[]} batches={batches.data??[]} purchases={purchases}/></div>
  <div hidden={pane!=='stores'}><StoresPanel root={root} csrf={csrf} onSaved={reload} values={stores.data??[]} version={setupVersion}/></div>
 </section>;
}
