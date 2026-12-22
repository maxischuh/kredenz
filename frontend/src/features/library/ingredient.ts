import {formatNumber} from '../../i18n/format';
import type {Language} from '../../i18n';

/** A source ingredient line split for display only. Nutrition and shopping use the reviewed mappings instead. */
export type Ingredient={prefix:string;values:number[];amount:string;unit:string;rest:string};

const fractions:Record<string,number>={'½':1/2,'⅓':1/3,'⅔':2/3,'¼':1/4,'¾':3/4,'⅛':1/8,'⅜':3/8,'⅝':5/8,'⅞':7/8,'⅕':1/5};
const glyphs=Object.keys(fractions).join('');
const number=`(?:\\d+\\s+\\d+/\\d+|\\d+/\\d+|\\d+(?:[.,]\\d+)?(?:\\s*[${glyphs}])?|[${glyphs}])`;
const units=[
  'kg','g','mg','ml','cl','dl','l','liter','litre','gramm','el','tl','esslöffel','teelöffel','msp\\.?','messerspitzen?','prisen?','bund','bd\\.?',
  'stück','stk\\.?','dosen?','glas','gläser','packung(?:en)?','pck\\.?','pkg\\.?','päckchen','becher','tassen?','zehen?','scheiben?','zweige?','stangen?',
  'handvoll','hände voll','würfel','beutel','tüten?','blatt','blätter','kopf','köpfe','cm','tropfen','spritzer','schuss','flaschen?','knollen?','stiele?','kugeln?','rollen?',
  'tsp\\.?','tbsp\\.?','teaspoons?','tablespoons?','cups?','oz\\.?','ounces?','lbs?\\.?','pounds?','cans?','jars?','cloves?','pinch(?:es)?','bunch(?:es)?','slices?',
  'sprigs?','sticks?','packages?','handfuls?','dash(?:es)?','pieces?','stalks?','heads?','quarts?','pints?',
].join('|');
const pattern=new RegExp(`^\\s*((?:ca\\.?|circa|etwa|about|approx\\.?)\\s+)?(${number})(?:(\\s*(?:-|–|bis|to)\\s*)(${number})(?![\\d]))?(?:\\s*(${units})(?=[\\s,;(]|$)|(?=\\s))\\s*(.*)$`,'iu');

function numeric(text:string,unit:string):number{
  const glyph=[...text].find(character=>character in fractions);
  if(glyph){const whole=text.replace(glyph,'').trim();return (whole?numeric(whole,unit):0)+fractions[glyph];}
  const [last,whole]=text.trim().split(/\s+/).reverse();
  if(last.includes('/')){const [top,bottom]=last.split('/').map(Number);return (whole?Number(whole):0)+top/bottom;}
  // "1.000 g" and "1,500 g" are thousands; "0,125 l" and "1.125 kg" are decimals.
  if(/^[1-9]\d{0,2}[.,]\d{3}$/.test(last)&&!/^(kg|l|liter|litre)$/i.test(unit))return Number(last.replace(/[.,]/,''));
  return Number(last.replace(',','.'));
}

/** Returns null when the line does not start with a clear quantity; such lines are shown unchanged. */
export function parseIngredient(line:string):Ingredient|null{
  const match=pattern.exec(line);
  if(!match)return null;
  const [,prefix='',from,separator='',to='',unit='',rest]=match;
  if(!rest&&!unit)return null;
  const values=[from,to].filter(Boolean).map(value=>numeric(value,unit));
  if(values.some(value=>!Number.isFinite(value)))return null;
  return {prefix:prefix.trim(),values,amount:from+separator+to,unit,rest};
}

function scaled(value:number,unit:string,language:Language):string{
  if(/^(g|gramm|mg|ml)$/i.test(unit))return formatNumber(value,language,value>=10?0:1);
  if(!/^(kg|l|liter|litre|cl|dl|cm)$/i.test(unit)){
    const whole=Math.floor(value+.02),part=value-whole;
    const glyph=['¼','⅓','½','⅔','¾'].find(key=>Math.abs(fractions[key]-part)<.02);
    if(glyph)return whole?`${formatNumber(whole,language)} ${glyph}`:glyph;
  }
  return formatNumber(value,language,2);
}
/** The highlighted quantity with its unit. At factor 1 it keeps the wording of the source. */
export function quantityText({prefix,values,amount,unit}:Ingredient,factor:number,language:Language):string{
  const text=factor===1?amount:values.map(value=>scaled(value*factor,unit,language)).join('–');
  return [prefix,text,unit].filter(Boolean).join(' ');
}

const facts=/(\d+(?:[.,]\d+)?(?:\s*(?:-|–|bis|to)\s*\d+(?:[.,]\d+)?)?\s*(?:sekunden?|sek\.|minuten?|min\.|min\b|stunden?|std\.|seconds?|minutes?|mins?\b|hours?|°\s?[CF]?|grad)(?![\p{L}]))/iu;
/** Splits a step so that times and temperatures, at the odd positions, can be highlighted. */
export const splitFacts=(text:string)=>text.split(facts);
