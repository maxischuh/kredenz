import {pageTop} from '../../page';

// Meals change their day at once and then glide there, so a person sees what traded places.
let places:Map<string,number>|null=null;
const rows=()=>document.querySelectorAll<HTMLElement>('[data-meal-id]');
const still=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
/** Call before the plan changes. A lifted row is remembered where the finger holds it. */
export function rememberPlaces(){places=new Map([...rows()].map(row=>[row.dataset.mealId!,row.getBoundingClientRect().top+pageTop()]));}
export function glide(){
  const before=places;places=null;if(!before||still())return;
  for(const row of rows()){
    const from=before.get(row.dataset.mealId!);const distance=from===undefined?0:from-row.getBoundingClientRect().top-pageTop();
    if(Math.abs(distance)>1)row.animate([{translate:`0 ${distance}px`},{translate:'0 0'}],{duration:240,easing:'cubic-bezier(.2,.8,.2,1)'});
  }
}
