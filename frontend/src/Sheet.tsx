import {useEffect,useRef,type ReactNode} from 'react';
import {Icon} from './Icon';
import {useI18n} from './i18n';

/** Read-only or immediately actionable content. Keep unsaved forms on their page. */
export function Sheet({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}){
  const {t}=useI18n();
  const ref=useRef<HTMLDialogElement>(null);
  const start=useRef<number|null>(null);
  useEffect(()=>{
    const dialog=ref.current!;
    dialog.showModal();
    // Start at the sheet itself: iOS would draw a focus ring around the close button.
    dialog.tabIndex=-1;dialog.focus();
    return ()=>dialog.close();
  },[]);
  function reset(){
    start.current=null;
    ref.current!.style.translate='';
  }
  return <dialog ref={ref} className="sheet" aria-label={title} onCancel={onClose}
    onClick={e=>{if(e.target===e.currentTarget)onClose();}}>
    <div className="sheet-panel">
      <div className="handle" aria-hidden="true" onPointerDown={e=>{
        if(!e.isPrimary)return;
        start.current=e.clientY;
        e.currentTarget.setPointerCapture(e.pointerId);
      }} onPointerMove={e=>{
        if(start.current!==null)ref.current!.style.translate='0 '+Math.max(0,e.clientY-start.current)+'px';
      }} onPointerCancel={reset} onPointerUp={e=>{
        if(start.current!==null&&e.clientY-start.current>65)onClose();
        reset();
      }}/>
      <div className="sheet-title"><h3>{title}</h3>
        <button type="button" className="icon-button" aria-label={t('actions.close')} onClick={onClose}><Icon name="no" size={18}/></button>
      </div>
      <div className="sheet-content">{children}</div>
    </div>
  </dialog>;
}
