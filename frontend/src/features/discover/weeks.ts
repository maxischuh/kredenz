import {addDays,mondayForInstant,weekdayForInstant} from '../../i18n/format';

let wished:{household:string;monday:string}|null=null;
/** Opens Discover on the week a dish was just wished for. */
export function rememberWish(household:string,monday:string){wished={household,monday};}
/** The two weeks people choose for. From Friday on they shop and cook for the week after. */
export function votingWeeks(household:string,timezone:string){
  const monday=mondayForInstant(new Date(),timezone);const weeks=[monday,addDays(monday,7)];
  const suggested=weeks[weekdayForInstant(new Date(),timezone)>=4?1:0];
  return {weeks,first:wished?.household===household&&weeks.includes(wished.monday)?wished.monday:suggested};
}
