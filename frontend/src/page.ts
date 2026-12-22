/** The page scrolls inside this element, so the fixed navigation never moves with browser bars or rubber-banding. */
const page=()=>document.querySelector<HTMLElement>('.app-scroll');
export const pageTop=()=>page()?.scrollTop??0;
export function scrollPage(top:number,smooth=false){
  page()?.scrollTo({top,behavior:smooth&&!matchMedia('(prefers-reduced-motion: reduce)').matches?'smooth':'auto'});
}
