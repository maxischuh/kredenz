import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {ApiError,apiRequest} from '../../api/client';
import {destinationHref,navigate,userHref} from '../../navigation';
import {errorText,useI18n} from '../../i18n';
import {LanguagePicker} from '../../i18n/LanguagePicker';
import {actions,pending} from '../../offline/storage';
import {AvatarSettings} from './AvatarSettings';
import {useSession} from './SessionContext';

type Member=components['schemas']['MemberResult'];

export function AccountView(){
  const {t}=useI18n();const {me,selected,ownerKey,clear,refresh,select,leaveUser}=useSession();
  const [members,setMembers]=useState<Member[]|null>(null);const [unsent,setUnsent]=useState(0);
  const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
  useEffect(()=>{
    let active=true;
    const update=()=>{void Promise.all([pending(),actions()]).then(([ticks,entries])=>{const rows=[...ticks,...entries];if(active)setUnsent(rows.filter(row=>row.scope.startsWith(me!.user_id+':')).length);},()=>{});};
    update();window.addEventListener('kredenz-offline-change',update);
    return()=>{active=false;window.removeEventListener('kredenz-offline-change',update);};
  },[me!.user_id]);
  useEffect(()=>{
    setMembers(null);if(!selected)return;
    const controller=new AbortController();
    apiRequest<Member[]>(`/households/${selected}/members`,{signal:controller.signal}).then(result=>{setMembers(result);setError(null);},reason=>{
      if(controller.signal.aborted)return;
      setError(reason);
      if(reason instanceof ApiError&&reason.status===401)clear();
      if(reason instanceof ApiError&&reason.status===404)void refresh().catch(()=>{});
    });
    return()=>controller.abort();
  },[ownerKey]);
  async function leave(){
    setBusy(true);setError(null);
    try{await leaveUser();}catch(reason){setError(reason);setBusy(false);}
  }
  const personalLink=userHref(me!.login);
  return <section className="account" aria-labelledby="account-title">
    <h2 id="account-title">{t('settings.title')}</h2>
    {error!==null&&<p role="alert">{errorText(error)}</p>}
    <div className="settings-columns"><div className="group"><div className="settings-row"><span>{t('account.user')}</span><strong>{me!.login}</strong><button className="secondary" disabled={busy} onClick={()=>void leave()}>{t('account.switch')}</button></div>
    <AvatarSettings/></div>
    <div>
    {unsent>0&&<p className="notice">{t('sync.unsentNotice',{count:unsent})}</p>}
    <div className="group"><div className="settings-row"><LanguagePicker/></div>
    {me!.households.length===0?<p>{t('account.noHousehold')}</p>:<>
      <div className="settings-row"><label htmlFor="active-household">{t('account.household')}</label>
        <select id="active-household" value={selected} onChange={event=>{select(event.target.value);navigate('account',event.target.value);}}>
          {me!.households.map(household=><option key={household.id} value={household.id}>{household.name}</option>)}
        </select></div>
      <div className="settings-row"><span>{t('account.members')}</span>{members===null?<span role="status">{t('account.membersLoading')}</span>:<span>{members.map(member=>member.login).join(', ')}</span>}</div>
    </>}</div>
    <p className="muted">{t('account.linkHint')} <a href={personalLink}>{location.origin+personalLink}</a></p>
    <p><a href={destinationHref('admin')}>{t('admin.title')}</a></p>
    </div></div>
  </section>;
}
