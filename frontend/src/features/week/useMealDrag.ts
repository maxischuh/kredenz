import {useEffect,useRef,type PointerEvent} from 'react';
import {glide,rememberPlaces} from './glide';

type Drag={pointer:number;row:HTMLElement;id:string;day:string;startX:number;startY:number;y:number;scroll:number;lifted:boolean;hold?:number;frame?:number;target:string|null};
const holdFor=230,slack=8,edge=76;

/**
 * Moves a row under the finger, either from its grip at once or from anywhere after a short hold.
 * Everything during the drag changes the page directly: waiting for a render would make the row lag.
 */
export function useMealDrag(onDrop:(id:string,day:string)=>void){
  const list=useRef<HTMLDivElement>(null);const drag=useRef<Drag|null>(null);const suppress=useRef(false);
  const drop=useRef(onDrop);drop.current=onDrop;
  const days=()=>[...list.current!.querySelectorAll<HTMLElement>('[data-day]')];
  function mark(target:string|null){for(const day of days())day.toggleAttribute('data-target',day.dataset.day===target);}

  function lift(){
    const current=drag.current!;current.lifted=true;suppress.current=true;
    current.row.classList.add('lifting');list.current!.classList.add('dragging');
    navigator.vibrate?.(8);current.frame=requestAnimationFrame(follow);
  }
  // Runs every frame, because the page also scrolls while the finger rests near its edge.
  function follow(){
    const current=drag.current;if(!current?.lifted)return;
    if(!current.row.isConnected){end(false);return;}
    const page=list.current!.closest<HTMLElement>('.app-scroll')!;const frame=page.getBoundingClientRect();
    const bar=document.querySelector('.main-navigation')?.getBoundingClientRect();
    const top=Math.max(frame.top,bar&&bar.top<frame.top+edge?bar.bottom:frame.top),bottom=bar&&bar.top>frame.top+edge?bar.top:frame.bottom;
    const pull=current.y<top+edge?current.y-top-edge:current.y>bottom-edge?current.y-bottom+edge:0;
    if(pull)page.scrollTop+=Math.max(-edge,Math.min(edge,pull))/6;
    current.row.style.translate=`0 ${current.y-current.startY+page.scrollTop-current.scroll}px`;
    const target=days().find(day=>{const box=day.getBoundingClientRect();return current.y>=box.top&&current.y<box.bottom;})?.dataset.day??null;
    if(target!==current.target){current.target=target;mark(target===current.day?null:target);}
    current.frame=requestAnimationFrame(follow);
  }
  function end(dropped:boolean){
    const current=drag.current;if(!current)return;drag.current=null;
    window.clearTimeout(current.hold);if(current.frame)cancelAnimationFrame(current.frame);
    if(!current.lifted)return;
    mark(null);rememberPlaces();
    const moved=dropped&&!!current.target&&current.target!==current.day;
    if(moved)drop.current(current.id,current.target!);
    current.row.classList.remove('lifting');current.row.style.translate='';list.current?.classList.remove('dragging');
    if(!moved)glide();
    // The click that ends a drag comes shortly after it and must not open anything.
    window.setTimeout(()=>{suppress.current=false;},200);
  }
  useEffect(()=>{
    const element=list.current!;
    // Only a listener that is not passive can keep the page from scrolling away with a lifted row.
    const block=(event:Event)=>{if(drag.current?.lifted)event.preventDefault();};
    const menu=(event:Event)=>{if(drag.current)event.preventDefault();};
    const click=(event:Event)=>{if(suppress.current){event.preventDefault();event.stopPropagation();}};
    element.addEventListener('touchmove',block,{passive:false});element.addEventListener('contextmenu',menu);element.addEventListener('click',click,true);
    return()=>{element.removeEventListener('touchmove',block);element.removeEventListener('contextmenu',menu);element.removeEventListener('click',click,true);const current=drag.current;drag.current=null;window.clearTimeout(current?.hold);if(current?.frame)cancelAnimationFrame(current.frame);};
  },[]);
  function start(event:PointerEvent<HTMLElement>,id:string,day:string){
    // Pressing again is a new intention, even right after a drag.
    suppress.current=false;if(!event.isPrimary||event.button!==0||drag.current)return;
    const grip=(event.target as Element).closest('.grip');if(!grip&&event.pointerType!=='touch')return;
    const row=event.currentTarget.closest<HTMLElement>('.planned-meal')!;
    drag.current={pointer:event.pointerId,row,id,day,startX:event.clientX,startY:event.clientY,y:event.clientY,scroll:list.current!.closest('.app-scroll')!.scrollTop,lifted:false,target:null};
    // Capturing keeps a mouse attached that leaves the grip. The grip itself has to do it, or its click would go elsewhere.
    if(grip)grip.setPointerCapture(event.pointerId);
    else drag.current.hold=window.setTimeout(()=>{const current=drag.current;if(current&&!current.lifted)lift();},holdFor);
  }
  function move(event:PointerEvent<HTMLElement>){
    const current=drag.current;if(current?.pointer!==event.pointerId)return;
    current.y=event.clientY;if(current.lifted)return;
    const far=Math.hypot(event.clientX-current.startX,event.clientY-current.startY)>slack;
    if(far&&current.hold===undefined)lift();
    // Moving before the hold is over means scrolling.
    else if(far)end(false);
  }
  return {list,row:(id:string,day:string)=>({onPointerDown:(event:PointerEvent<HTMLElement>)=>start(event,id,day),onPointerMove:move,
    onPointerUp:(event:PointerEvent<HTMLElement>)=>{if(drag.current?.pointer===event.pointerId){drag.current.y=event.clientY;end(true);}},
    onPointerCancel:(event:PointerEvent<HTMLElement>)=>{if(drag.current?.pointer===event.pointerId)end(false);}})};
}
