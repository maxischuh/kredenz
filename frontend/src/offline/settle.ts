import type {components} from '../api/schema';
import type {Pending,Seen,Shopping} from './storage';

type Item=components['schemas']['ShoppingItemView'];

/** What a person saw when choosing. A choice may only follow an item that still looks like this. */
export function seenItem(item:Item,checked=item.checked):Seen{return {label:item.label,unit:item.unit,quantity:item.purchase_qty,needed:item.required_qty,checked};}

/**
 * Shows answers to own changes until the shared list includes them. Without this, a sent tick
 * would disappear for a moment: it has left the queue, but the loaded list is still the old one.
 */
export function withAnswers(list:Shopping,answers:ReadonlyMap<string,Item>):Shopping{
 const newer=(item:Item)=>{const answer=answers.get(item.id);return answer&&answer.revision>item.revision?answer:item;};
 if(!list.sections.some(section=>section.items.some(item=>newer(item)!==item)))return list;
 return {...list,sections:list.sections.map(section=>({...section,items:section.items.map(newer)}))};
}

/**
 * Decides about a rejected choice, given all waiting changes of one item and the current list.
 * - `wait`: the loaded list is older than the rejection.
 * - `drop`: the shared state already is what the person wanted.
 * - `resend`: only the revision moved, for example after a recalculation. Nothing the person saw changed.
 * - `ask`: the item changed visibly, is gone, or needs a review first. Never overwrite silently.
 */
export function decide(rows:Pending[],item:Item|undefined,stale:boolean):'wait'|'drop'|'resend'|'ask'{
 const [rejected]=rows;const desired=rows.at(-1)!.checked;
 if(!item||!['REVISION_CONFLICT','SHOPPING_STALE'].includes(rejected.error??''))return 'ask';
 if(item.revision<(rejected.serverRevision??0))return 'wait';
 if(item.checked===desired)return 'drop';
 const seen=rejected.seen;if(!seen||item.required_qty==='0'||(!item.manual&&stale))return 'ask';
 const current=seenItem(item);
 return seen.checked===current.checked&&seen.label===current.label&&seen.unit===current.unit&&seen.quantity===current.quantity&&seen.needed===current.needed?'resend':'ask';
}
