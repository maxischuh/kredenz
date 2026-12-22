import {expect,it} from 'vitest';
import {parseIngredient,quantityText,splitFacts} from './ingredient';

const show=(line:string,factor=1,language:'de'|'en'='de')=>{const value=parseIngredient(line);return value&&[quantityText(value,factor,language),value.rest];};

it('separates quantity and unit from the ingredient in both source languages',()=>{
  expect(show('400 g Tagliatelle')).toEqual(['400 g','Tagliatelle']);
  expect(show('80g Parmesan, gerieben')).toEqual(['80 g','Parmesan, gerieben']);
  expect(show('1 ½ TL Salz')).toEqual(['1 ½ TL','Salz']);
  expect(show('1/2 TL Chili')).toEqual(['1/2 TL','Chili']);
  expect(show('2-3 Knoblauchzehen')).toEqual(['2-3','Knoblauchzehen']);
  expect(show('ca. 200 ml Wasser')).toEqual(['ca. 200 ml','Wasser']);
  expect(show('1 kleine Gurke')).toEqual(['1','kleine Gurke']);
  expect(show('1 Dose (400 g) Tomaten')).toEqual(['1 Dose','(400 g) Tomaten']);
  expect(show('2 tbsp. olive oil')).toEqual(['2 tbsp.','olive oil']);
  expect(show('1 l Brühe')).toEqual(['1 l','Brühe']);
  // A unit is a whole word: "Glasnudeln" is not a glass and "große" is not a gram.
  expect(show('100 Glasnudeln')).toEqual(['100','Glasnudeln']);
  expect(show('2 große Zwiebeln')).toEqual(['2','große Zwiebeln']);
});
it('leaves lines without a clear leading quantity unchanged',()=>{
  for(const line of ['Salz und Pfeffer','etwas Öl','5-Minuten-Terrine','2er-Pack Hefe','100% Kakao','','12'])expect(parseIngredient(line)).toBeNull();
});
it('converts quantities to other portions with readable results',()=>{
  expect(show('400 g Nudeln',1.5)![0]).toBe('600 g');
  expect(show('325 ml Wasser',1/3)![0]).toBe('108 ml');
  expect(show('1 EL Essig',.5)![0]).toBe('½ EL');
  expect(show('1 ½ TL Salz',2)![0]).toBe('3 TL');
  expect(show('2-3 Zehen Knoblauch',2)![0]).toBe('4–6 Zehen');
  expect(show('3 EL Stärke',1/3)![0]).toBe('1 EL');
  expect(show('1 kg Mehl',1.25)![0]).toBe('1,25 kg');
  expect(show('1 kg flour',1.25,'en')![0]).toBe('1.25 kg');
  expect(show('1.000 g Mehl',.5)![0]).toBe('500 g');
  expect(show('0,125 l Milch',2)![0]).toBe('0,25 l');
  expect(show('1.125 kg Mehl',2)![0]).toBe('2,25 kg');
});
it('finds times and temperatures in steps without changing the text',()=>{
  const text='Bei 180 °C 25-30 Minuten backen, dann 5 min ruhen lassen. 2 Minuteneier dazu.';
  const parts=splitFacts(text);
  expect(parts.join('')).toBe(text);
  expect(parts.filter((_,index)=>index%2)).toEqual(['180 °C','25-30 Minuten','5 min']);
});
