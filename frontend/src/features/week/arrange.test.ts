import {expect,test} from 'vitest';
import cases from '../../../../tests/fixtures/shared/arrange.json';
import type {components} from '../../api/schema';
import {applied,bodyOf,leftoverFor,rearranged,stillFits} from './arrange';

type Meal=components['schemas']['MealView'];type Plan=components['schemas']['PlanView'];
const date=(day:number)=>`2027-01-${String(4+day).padStart(2,'0')}`;
const meal=(slot:string,day:number,dish:string,more:Partial<Meal>={}):Meal=>({id:`${slot}-${day}-${dish}`,event_id:`event-${slot}-${day}-${dish}`,local_date:date(day),slot,production_id:dish,recipe_version_id:'version-'+dish,manual_title:null,title:dish,locked:false,diners:[],...more});
/** Seven dinners, and lunch from the evening before. */
const week=(dishes='ABCDEFG')=>[...dishes].flatMap((dish,day)=>[meal('dinner',day,dish),...(day<6?[meal('lunch',day+1,dish)]:[])]);
const planOf=(meals:Meal[])=>({week_start:date(0),meals,state:'draft'}) as Plan;
const read=(plan:Plan,slot:string)=>Array.from({length:7},(_,day)=>plan.meals.filter(item=>item.slot===slot&&item.local_date===date(day)).map(item=>item.title).join('+')||'-').join('');
// The iPhone app reads the same cases, so a week looks the same after a move on both.
const mealsOf=({dinner,lunch='',sides=''}:{dinner:string;lunch?:string;sides?:string})=>[...Array.from({length:7},(_,day)=>[['dinner',dinner],['lunch',lunch]].flatMap(([slot,dishes])=>(dishes[day]??'-')==='-'?[]:[meal(slot,day,dishes[day])])).flat(),
  ...[...sides].flatMap((dish,day)=>dish==='-'?[]:[meal('dinner',day,dish)])];
test.each(cases.moves)('$name',value=>{
  const plan=planOf(mealsOf(value).map(item=>({...item,locked:!!value.locked?.includes(item.id)})));
  const changed=rearranged(plan,plan.meals.find(item=>item.id===value.move)!,date(value.to));const after=applied(plan,{meals:changed.map(bodyOf)});
  expect([read(after,'dinner'),read(after,'lunch')]).toEqual(value.becomes);if(value.changed)expect(changed).toHaveLength(value.changed);
});
test('lunch suggests yesterday’s dinner, then the one before',()=>{
  const meals=mealsOf(cases.leftovers);expect(Array.from({length:7},(_,day)=>leftoverFor(date(day),meals)?.title??'-').join('')).toBe(cases.leftovers.days);
});
test('a change is sent again only while its meals look the same',()=>{
  const before=planOf(week()),change={meals:rearranged(before,before.meals[0],date(3)).map(bodyOf)};
  const other=applied(before,{locks:{'dinner-5-F':true}});expect(stillFits(change,before,other)).toBe(true);
  expect(stillFits(change,before,applied(before,{locks:{'dinner-3-D':true}}))).toBe(false);expect(stillFits(change,before,applied(before,{removed_meal_ids:['dinner-0-A']}))).toBe(false);
});
