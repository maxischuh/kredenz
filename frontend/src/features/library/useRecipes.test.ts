import {describe,expect,it} from 'vitest';
import {filtering,noFilters,recipeQuery} from './useRecipes';

describe('recipe filters',()=>{
  it('ask for the plain list without a choice',()=>{expect(recipeQuery(noFilters)).toBe('');expect(filtering({...noFilters,text:'  '})).toBe(false);});
  it('combine words, type, cuisine and time',()=>{
    const filters={text:' Käse & Ei ',type:'main',cuisine:'asian',minutes:'30'} as const;
    expect(filtering(filters)).toBe(true);
    expect(Object.fromEntries(new URLSearchParams(recipeQuery(filters,'next')))).toEqual({cursor:'next',q:'Käse & Ei',dish_type:'main',cuisine:'asian',max_min:'30'});
  });
});
