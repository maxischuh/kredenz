import { getLanguage, locales, type Language } from './index';

export function formatNumber(value: number | string, language: Language = getLanguage(), digits = 2): string {
  return new Intl.NumberFormat(locales[language], {maximumFractionDigits: digits}).format(Number(value));
}
export function formatPercent(value: number, language: Language = getLanguage()): string {
  return new Intl.NumberFormat(locales[language], {style: 'percent', maximumFractionDigits: 2}).format(value);
}
/** SI style: a number, a non-breaking space, then the unit symbol without a period. */
export function withUnit(value: string, unit: string): string {
  return `${value}\u00a0${unit}`;
}
export function formatQuantity(value: string | number, unit: 'g' | 'kg' | 'ml' | 'l', language: Language = getLanguage()): string {
  return withUnit(formatNumber(value, language, 4), unit);
}
export function formatDate(value: string, language: Language = getLanguage()): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) throw new Error('Invalid calendar date');
  const date = new Date(value + 'T12:00:00Z');
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0,10) !== value) throw new Error('Invalid calendar date');
  return new Intl.DateTimeFormat(locales[language], {dateStyle: 'medium', timeZone: 'UTC'}).format(date);
}
export function formatTime(value: string, timeZone: string, language: Language = getLanguage()): string {
  return new Intl.DateTimeFormat(locales[language], {hour:'2-digit', minute:'2-digit', hour12:false, timeZone}).format(new Date(value));
}
export function formatTimestamp(value:string,timeZone:string,language:Language=getLanguage()):string {
  return new Intl.DateTimeFormat(locales[language],{dateStyle:'medium',timeStyle:'medium',timeZone}).format(new Date(value));
}
export function parseDecimal(value: string, language: Language = getLanguage()): string {
  const separator = language === 'de' ? ',' : '.';
  const trimmed = value.trim();
  const pattern = language === 'de' ? /^-?\d+(?:,\d+)?$/ : /^-?\d+(?:\.\d+)?$/;
  if (!pattern.test(trimmed)) throw new Error('Invalid localized decimal');
  const normalized = trimmed.replace(separator, '.');
  const [whole, fraction] = normalized.split('.');
  const integer = whole.replace(/^(-?)0+(?=\d)/, '$1');
  const decimal = fraction?.replace(/0+$/, '');
  return `${integer}${decimal ? '.'+decimal : ''}`.replace(/^-0$/, '0');
}

export function formatDecimalInput(value:string,language:Language=getLanguage()):string {
  if(!/^-?\d+(?:\.\d+)?$/.test(value))throw new Error('Invalid canonical decimal');
  return language==='de' ? value.replace('.',',') : value;
}

export function mondayForInstant(instant:Date,timeZone:string):string {
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(instant);
  const part=(name:string)=>parts.find(value=>value.type===name)!.value;
  const date=new Date(`${part('year')}-${part('month')}-${part('day')}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate()-(date.getUTCDay()+6)%7);
  return date.toISOString().slice(0,10);
}

/** Monday is 0. */
export function weekdayForInstant(instant:Date,timeZone:string):number {
  return ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].indexOf(new Intl.DateTimeFormat('en-US',{timeZone,weekday:'short'}).format(instant));
}
export function addDays(value:string,days:number):string {
  const date=new Date(value+'T12:00:00Z');
  date.setUTCDate(date.getUTCDate()+days);
  return date.toISOString().slice(0,10);
}
/** The days of a week from its Monday, such as 4–10 Jan. */
export function formatWeek(monday:string,language:Language=getLanguage()):string {
  const day=(value:string)=>new Date(value+'T12:00:00Z');
  const format=new Intl.DateTimeFormat(locales[language],{day:'numeric',month:'short',timeZone:'UTC'});const [first,last]=[day(monday),day(addDays(monday,6))];
  // A range across New Year would add both years.
  return first.getUTCFullYear()===last.getUTCFullYear()?format.formatRange(first,last):`${format.format(first)} – ${format.format(last)}`;
}

/** An amount to buy or use. Scaling a recipe for 11 to 2 people leaves an endless fraction; only the display is shortened. */
export function formatAmount(value:string,unit:string,language:Language=getLanguage()):string {
  if(!/\.\d{3}/.test(value))return formatExactDecimal(value,language);
  const number=Number(value);
  const whole=(unit==='g'||unit==='ml')&&Math.abs(number)>=10;
  const digits=Math.max(3,value.replace('-','').indexOf('.'));
  return new Intl.NumberFormat(locales[language],whole?{maximumFractionDigits:0}:{maximumSignificantDigits:digits}).format(number);
}
export function formatExactDecimal(value:string,language:Language=getLanguage()):string {
  const match=/^(-?)(\d+)(?:\.(\d+))?$/.exec(value);
  if(!match)throw new Error('Invalid canonical decimal');
  const integer=new Intl.NumberFormat(locales[language],{maximumFractionDigits:0}).format(BigInt(match[2]));
  const separator=new Intl.NumberFormat(locales[language]).formatToParts(1.1).find(part=>part.type==='decimal')!.value;
  return match[1]+integer+(match[3]?separator+match[3]:'');
}
