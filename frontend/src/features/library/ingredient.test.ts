import {expect,it} from 'vitest';
import cases from '../../../../tests/fixtures/shared/ingredient.json';
import {parseIngredient,quantityText,splitFacts} from './ingredient';

// The iPhone app reads the same cases, so both show the same recipe.
it('separates quantity and unit from the ingredient in both source languages',()=>{
  for(const [line,quantity,rest] of cases.split){const value=parseIngredient(line)!;expect([quantityText(value,1,'de'),value.rest]).toEqual([quantity,rest]);}
});
it('leaves lines without a clear leading quantity unchanged',()=>{for(const line of cases.unchanged)expect(parseIngredient(line)).toBeNull();});
it('converts quantities to other portions with readable results',()=>{
  for(const [line,portions,original,language,quantity] of cases.scaled as [string,number,number,'de'|'en',string][])
    expect(quantityText(parseIngredient(line)!,portions/original,language)).toBe(quantity);
});
it('finds times and temperatures in steps without changing the text',()=>{
  for(const [text,found] of cases.facts as [string,string[]][]){const parts=splitFacts(text);expect(parts.join('')).toBe(text);expect(parts.filter((_,index)=>index%2)).toEqual(found);}
});
