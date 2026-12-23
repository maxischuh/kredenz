import type {components} from '../../api/schema';

type Filled=components['schemas']['FilledPlan'];
export type Gap=components['schemas']['WeekGap'];
let last:{household:string;planId:string;gaps:Gap[]}|null=null;
/** Hands a freshly filled plan from the vote to the week, which opens it and explains what is missing. */
export function rememberFilled(household:string,value:Filled){last={household,planId:value.plan.id,gaps:value.gaps};}
export function filledPlan(household:string){return last?.household===household?last.planId:'';}
export function gapsFor(planId:string):Gap[]{return last?.planId===planId?last.gaps:[];}
/** Opens this plan in the week, not simply the latest one. */
export function openPlan(household:string,planId:string){last={household,planId,gaps:gapsFor(planId)};}
