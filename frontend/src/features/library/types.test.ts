import {expect,test} from 'vitest';
import {reviewOrder,withPrimary,type Facts} from './types';

test('a new leading type keeps additional types without duplicates',()=>{
  expect(withPrimary(['main'],'dessert')).toEqual(['dessert']);
  expect(withPrimary(['main','snack'],'breakfast')).toEqual(['breakfast','snack']);
  expect(withPrimary(['main','snack'],'snack')).toEqual(['snack']);
});
test('unreviewed recipes lead the sorting list',()=>{
  const item=(title:string,type_origin:Facts['type_origin']):Facts=>({recipe_id:title,title,revision:1,dish_types:['main'],treat:false,type_origin,cuisine:null,cuisine_origin:'suggested',servings_known:true});
  expect(reviewOrder([item('A','user'),item('C','suggested'),item('B','agent'),item('Ä','suggested')],'de').map(value=>value.title)).toEqual(['Ä','C','B','A']);
});
