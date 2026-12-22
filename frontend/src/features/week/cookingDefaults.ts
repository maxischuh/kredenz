/** Editable starting values; the person recording an actual event confirms or replaces them. */
export function currentMinute(now=new Date()):string{
 // The whole minute is what the time field shows and never lies in the future.
 return new Date(Math.floor(now.getTime()/60_000)*60_000).toISOString();
}

/** Sums canonical decimals with at most four fraction digits exactly. */
export function mealPortions(meal:{diners:{portions:string}[]}):string{
 const total=meal.diners.reduce((sum,diner)=>sum+scaled(diner.portions),0n);
 return canonical(total);
}
export function suggestedPortions(planned:string,available:string):string{
 return scaled(planned)>0n&&scaled(planned)<scaled(available)?planned:available;
}
export function isFrozen(history:{frozen_at?:string|null;thawed_at?:string|null}):boolean{return !!history.frozen_at&&!history.thawed_at;}
export function latest(first:string,second:string):string{return Date.parse(first)>=Date.parse(second)?first:second;}
/** Freezing pauses the person's own deadline: the time left when frozen runs on after thawing. */
export function resumedDeadline(useBy:string,frozenAt:string,thawedAt:string):string{
 return new Date(Date.parse(thawedAt)+Date.parse(useBy)-Date.parse(frozenAt)).toISOString();
}
function scaled(value:string){const [whole,fraction='']=value.split('.');return BigInt(whole+fraction.slice(0,4).padEnd(4,'0'));}
function canonical(value:bigint){
 const text=value.toString().padStart(5,'0');const fraction=text.slice(-4).replace(/0+$/,'');
 return text.slice(0,-4)+(fraction?'.'+fraction:'');
}
