import {expect,test} from 'vitest';
import type {components} from '../../api/schema';
import {applied,bodyOf,leftoverFor,rearranged,stillFits} from './arrange';

type Meal=components['schemas']['MealView'];type Plan=components['schemas']['PlanView'];
const date=(day:number)=>`2027-01-${String(4+day).padStart(2,'0')}`;
const meal=(slot:string,day:number,dish:string,more:Partial<Meal>={}):Meal=>({id:`${slot}-${day}-${dish}`,event_id:`event-${slot}-${day}-${dish}`,local_date:date(day),slot,production_id:dish,recipe_version_id:'version-'+dish,manual_title:null,title:dish,locked:false,diners:[],...more});
/** Seven dinners, and lunch from the evening before. */
const week=(dishes='ABCDEFG')=>[...dishes].flatMap((dish,day)=>[meal('dinner',day,dish),...(day<6?[meal('lunch',day+1,dish)]:[])]);
const planOf=(meals:Meal[])=>({week_start:date(0),meals,state:'draft'}) as Plan;
const read=(plan:Plan,slot:string)=>Array.from({length:7},(_,day)=>plan.meals.filter(item=>item.slot===slot&&item.local_date===date(day)).map(item=>item.title).join('+')||'-').join('');
function move(meals:Meal[],id:string,day:number){const plan=planOf(meals);const changed=rearranged(plan,meals.find(item=>item.id===id)!,date(day));return {plan:applied(plan,{meals:changed.map(bodyOf)}),changed};}

test('two dinners trade places and lunch stays what the evening before left',()=>{
  const {plan,changed}=move(week(),'dinner-0-A',3);
  expect([read(plan,'dinner'),read(plan,'lunch')]).toEqual(['DBCAEFG','-DBCAEF']);expect(changed).toHaveLength(4);
});
test('a dinner from Sunday, which leaves no lunch in this week, trades as well',()=>{
  const {plan}=move(week(),'dinner-6-G',1);expect([read(plan,'dinner'),read(plan,'lunch')]).toEqual(['AGCDEFB','-AGCDEF']);
});
test('a dish for two evenings keeps its other evening',()=>{
  const meals=[meal('dinner',0,'A'),meal('dinner',1,'A'),meal('dinner',2,'B'),meal('lunch',1,'A'),meal('lunch',2,'A'),meal('lunch',3,'B')];
  const {plan}=move(meals,'dinner-1-A',2);expect([read(plan,'dinner'),read(plan,'lunch')]).toEqual(['ABA----','-ABA---']);
});
test('leftovers go along to a free evening',()=>{
  const {plan}=move([meal('dinner',0,'A'),meal('lunch',1,'A')],'dinner-0-A',3);expect([read(plan,'dinner'),read(plan,'lunch')]).toEqual(['---A---','----A--']);
});
test('without room for its leftovers, lunch uses an earlier dinner or stays',()=>{
  const {plan}=move([meal('dinner',0,'A'),meal('lunch',1,'A'),meal('dinner',1,'B'),meal('lunch',2,'B')],'dinner-1-B',6);
  expect([read(plan,'dinner'),read(plan,'lunch')]).toEqual(['A-----B','-AA----']);
});
test('locked meals never move or change',()=>{
  const meals=week().map(item=>item.id==='dinner-3-D'||item.id==='lunch-1-A'?{...item,locked:true}:item);const {plan}=move(meals,'dinner-0-A',3);
  expect(read(plan,'dinner')).toBe('-BCA+DEFG');
  expect(plan.meals.find(item=>item.id==='lunch-1-A')).toMatchObject({title:'A',local_date:date(1)});
});
test('a side dish trades with a side dish and never with the main one',()=>{
  const meals=[...week(),meal('dinner',0,'s'),meal('dinner',2,'t')];
  expect(read(move(meals,'dinner-0-s',2).plan,'dinner')).toBe('A+tBC+sDEFG');expect(read(move(meals,'dinner-0-s',1).plan,'dinner')).toBe('AB+sC+tDEFG');
  expect(read(move(meals,'dinner-0-A',2).plan,'dinner')).toBe('C+sBA+tDEFG');
});
test('moving a lunch leaves dinners alone',()=>{expect(read(move(week(),'lunch-1-A',3).plan,'dinner')).toBe('ABCDEFG');});
test('lunch suggests yesterday’s dinner, then the one before',()=>{
  const meals=[meal('dinner',0,'A'),meal('dinner',2,'C')];expect([1,2,3,4,5].map(day=>leftoverFor(date(day),meals)?.title)).toEqual(['A','A','C','C',undefined]);
});
test('a change is sent again only while its meals look the same',()=>{
  const before=planOf(week()),change={meals:rearranged(before,before.meals[0],date(3)).map(bodyOf)};
  const other=applied(before,{locks:{'dinner-5-F':true}});expect(stillFits(change,before,other)).toBe(true);
  expect(stillFits(change,before,applied(before,{locks:{'dinner-3-D':true}}))).toBe(false);expect(stillFits(change,before,applied(before,{removed_meal_ids:['dinner-0-A']}))).toBe(false);
});
