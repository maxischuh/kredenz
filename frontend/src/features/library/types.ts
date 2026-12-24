import type {components} from '../../api/schema';

export type Facts=components['schemas']['FactsView'];
export type DishType=Facts['dish_types'][number];
export type Cuisine=NonNullable<Facts['cuisine']>;
export const cuisines:Cuisine[]=['asian','indian','middle_eastern','mediterranean','italian','european','mexican','american'];
export const dishTypes:DishType[]=['main','breakfast','snack','dessert','side','sauce','drink'];
/** Makes `next` the leading type and keeps deliberate additional types. */
export function withPrimary(types:DishType[],next:DishType):DishType[]{return [next,...types.slice(1).filter(type=>type!==next)];}
/** Uncertain suggestions first, so a person only checks what nobody has looked at. */
export function reviewOrder(items:Facts[],language:string):Facts[]{
  const rank={suggested:0,agent:1,user:2} as const;const collator=new Intl.Collator(language);
  return [...items].sort((a,b)=>rank[a.type_origin]-rank[b.type_origin]||collator.compare(a.title,b.title));
}
