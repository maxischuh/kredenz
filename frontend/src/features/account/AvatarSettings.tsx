import {useRef,useState,type ChangeEvent} from 'react';
import {apiRequest} from '../../api/client';
import {errorText,useI18n} from '../../i18n';
import {Avatar,avatarColors,type AvatarColor} from './Avatar';
import {squarePicture} from './picture';
import {useSession} from './SessionContext';

export function AvatarSettings(){
  const {t}=useI18n();const {me,refresh}=useSession();
  const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
  // Shows the tapped color at once; the saved one returns if saving fails.
  const [chosen,setChosen]=useState<AvatarColor|null>(null);
  const input=useRef<HTMLInputElement>(null);
  const {login,avatar}=me!;const color=chosen??avatar?.color??'orange';const pictureId=avatar?.picture_id;const taken=me!.taken_colors??[];
  async function save(options:()=>Promise<RequestInit>|RequestInit,path=''){
    if(busy)return;
    setBusy(true);setError(null);
    try{await apiRequest('/me/avatar'+path,await options(),me!.csrf_token);await refresh();}
    catch(reason){setError(reason);}finally{setBusy(false);setChosen(null);}
  }
  function choose(next:AvatarColor){if(!busy){setChosen(next);void save(()=>({method:'PUT',body:JSON.stringify({color:next})}));}}
  function upload(event:ChangeEvent<HTMLInputElement>){
    const file=event.target.files?.[0];event.target.value='';
    if(file)void save(async()=>({method:'PUT',body:await squarePicture(file),headers:{'Content-Type':'image/jpeg'}}),'/picture');
  }
  return <section className="avatar-settings" aria-labelledby="avatar-title">
    <h3 id="avatar-title">{t('avatar.title')}</h3>
    {error!==null&&<p role="alert">{errorText(error)}</p>}
    <div className="avatar-picture"><Avatar login={login} color={color} pictureId={pictureId} large/>
      <div className="avatar-actions">
        <button className="secondary" disabled={busy} onClick={()=>input.current?.click()}>{t(pictureId?'avatar.replace':'avatar.upload')}</button>
        {pictureId&&<button className="secondary" disabled={busy} onClick={()=>void save(()=>({method:'DELETE'}),'/picture')}>{t('avatar.remove')}</button>}
      </div>
      <input ref={input} type="file" hidden aria-label={t('avatar.upload')} accept="image/jpeg,image/png,image/webp,image/gif" onChange={upload}/>
    </div>
    <fieldset className="avatar-colors"><legend>{t('avatar.color',{color:t(`avatar.${color}`)})}</legend>
      {avatarColors.map(option=><label key={option} title={t(`avatar.${option}`)}><input type="radio" disabled={taken.includes(option)} name="avatar-color" aria-label={t(`avatar.${option}`)} checked={option===color} onChange={()=>choose(option)}/><Avatar login={login} color={option}/></label>)}
    </fieldset>
    <p className="muted">{t(taken.length?'avatar.colorTaken':'avatar.colorHint')}</p>
    <p className="sr" role="status">{busy?t('avatar.saving'):''}</p>
  </section>;
}
