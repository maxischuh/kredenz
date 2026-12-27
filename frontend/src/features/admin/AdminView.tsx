import {useCallback,useEffect,useRef,useState,type FormEvent} from 'react';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {destinationHref,userHref} from '../../navigation';
import {errorText,setDefaultLanguage,useI18n} from '../../i18n';
import {languageOptions} from '../../i18n/LanguagePicker';
import {useSession} from '../account/SessionContext';
import {DemoSettings,type Demo} from './DemoSettings';
import {UpdateSettings} from './UpdateSettings';
import {WeekAmounts} from './WeekAmounts';

type Household=components['schemas']['AdminHousehold'];
type User=components['schemas']['UserResult'];
type Settings=components['schemas']['InstallationSettings'];

export function AdminView(){
  const {t}=useI18n();const {me,selected,refresh}=useSession();
  const [households,setHouseholds]=useState<Household[]|null>(null);const [users,setUsers]=useState<User[]|null>(null);
  const [settings,setSettings]=useState<Settings|null>(null);const [demo,setDemo]=useState<Demo|null>(null);
  const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
  const [householdName,setHouseholdName]=useState('');const [timezone,setTimezone]=useState(()=>Intl.DateTimeFormat().resolvedOptions().timeZone||'Europe/Berlin');
  const [login,setLogin]=useState('');const [target,setTarget]=useState('');
  const load=useCallback(async()=>{
    const [nextHouseholds,nextUsers,nextSettings,nextDemo]=await Promise.all([apiRequest<Household[]>('/admin/households'),apiRequest<User[]>('/users'),apiRequest<Settings>('/settings'),apiRequest<Demo>('/admin/demo')]);
    setHouseholds(nextHouseholds);setUsers(nextUsers.filter(user=>!user.demo));setSettings(nextSettings);setDemo(nextDemo);
  },[]);
  useEffect(()=>{void load().catch(setError);},[load]);
  // The forms are far below the message on a phone.
  const alert=useRef<HTMLParagraphElement>(null);
  useEffect(()=>{if(error!==null)alert.current?.scrollIntoView({block:'center'});},[error]);
  async function act(operation:()=>Promise<unknown>){
    setBusy(true);setError(null);
    try{await operation();await load();if(me)await refresh();}
    catch(reason){setError(reason);}finally{setBusy(false);}
  }
  const post=(path:string,body:object)=>apiRequest(path,{method:'POST',body:JSON.stringify(body)});
  function changeDefaultLanguage(default_language:string){void act(async()=>{setDefaultLanguage((await apiRequest<Settings>('/admin/settings',{method:'PUT',body:JSON.stringify({default_language})})).default_language);});}
  function createHousehold(event:FormEvent){event.preventDefault();void act(async()=>{await post('/admin/households',{name:householdName,timezone});setHouseholdName('');});}
  function createUser(event:FormEvent){event.preventDefault();void act(async()=>{await post('/admin/users',{login,household_id:target||null});setLogin('');});}
  const required={onInvalid:(event:FormEvent<HTMLInputElement>)=>event.currentTarget.setCustomValidity(t('validation.required')),onInput:(event:FormEvent<HTMLInputElement>)=>event.currentTarget.setCustomValidity('')};
  return <section className="account admin" aria-labelledby="admin-title">
    <h2 id="admin-title">{t('admin.title')}</h2>
    {error!==null&&<p role="alert" ref={alert}>{errorText(error)}</p>}
    {households===null||users===null||settings===null||demo===null?(error===null?<p role="status">{t('admin.loading')}</p>:<button onClick={()=>{setError(null);void load().catch(setError);}}>{t('actions.retry')}</button>):<>
      <section className="admin-general" aria-labelledby="admin-general"><h3 id="admin-general">{t('admin.general')}</h3>
        <div className="admin-field"><label htmlFor="default-language">{t('admin.defaultLanguage')}</label><select id="default-language" aria-describedby="default-language-hint" value={settings.default_language} disabled={busy} onChange={event=>changeDefaultLanguage(event.target.value)}>{languageOptions}</select></div>
        <p id="default-language-hint" className="muted">{t('admin.defaultLanguageHint')}</p>
      </section>
      <section aria-labelledby="admin-households"><h3 id="admin-households">{t('admin.households')}</h3>
        {households.length===0&&<p>{t('admin.noHouseholds')}</p>}
        {households.map(household=>{
          const outside=users.filter(user=>!household.members.some(member=>member.user_id===user.user_id));
          return <article key={household.id} className="admin-household" aria-labelledby={'household-'+household.id}><h4 id={'household-'+household.id}>{household.name}</h4><p className="muted">{household.timezone}</p>
            <ul>{household.members.map(member=><li key={member.membership_id}><span>{member.login}</span><button className="secondary" disabled={busy} aria-label={t('admin.removeMember',{login:member.login,household:household.name})} onClick={()=>void act(()=>apiRequest(`/admin/households/${household.id}/members/${member.membership_id}`,{method:'DELETE'}))}>{t('admin.remove')}</button></li>)}</ul>
            {outside.length>0&&<div className="admin-field"><label htmlFor={'add-'+household.id}>{t('admin.addMember')}</label><select id={'add-'+household.id} value="" disabled={busy} onChange={event=>{const name=event.target.value;void act(()=>post(`/admin/households/${household.id}/members`,{login:name}));}}><option value="">{t('admin.chooseUser')}</option>{outside.map(user=><option key={user.user_id} value={user.login}>{user.login}</option>)}</select></div>}
            <WeekAmounts household={household.id} name={household.name}/>
          </article>;
        })}
        <form onSubmit={createHousehold}><h4>{t('admin.newHousehold')}</h4>
          <label>{t('admin.householdName')}<input {...required} required maxLength={200} autoComplete="off" value={householdName} onChange={event=>setHouseholdName(event.target.value)}/></label>
          <label>{t('admin.timezone')}<input {...required} required maxLength={100} autoComplete="off" value={timezone} onChange={event=>setTimezone(event.target.value)}/></label>
          <button disabled={busy}>{t('admin.createHousehold')}</button></form>
      </section>
      <section aria-labelledby="admin-users"><h3 id="admin-users">{t('admin.users')}</h3>
        {users.length===0?<p>{t('admin.noUsers')}</p>:<><p className="muted">{t('admin.linkHint')}</p>
          <ul>{users.map(user=><li key={user.user_id}><span>{user.login}</span><a href={userHref(user.login)}>{location.origin+userHref(user.login)}</a></li>)}</ul></>}
        <form onSubmit={createUser}><h4>{t('admin.newUser')}</h4>
          <label>{t('admin.username')}<input {...required} required maxLength={200} autoComplete="off" autoCapitalize="none" value={login} onChange={event=>setLogin(event.target.value)}/></label>
          <div className="admin-field"><label htmlFor="user-household">{t('admin.userHousehold')}</label><select id="user-household" value={target} onChange={event=>setTarget(event.target.value)}><option value="">{t('admin.noHousehold')}</option>{households.map(household=><option key={household.id} value={household.id}>{household.name}</option>)}</select></div>
          <button disabled={busy}>{t('admin.createUser')}</button></form>
      </section>
      <DemoSettings demo={demo} busy={busy} act={operation=>void act(operation)}/>
      <UpdateSettings/>
    </>}
    <p><a href={destinationHref(me?'account':'library',selected)}>{t('admin.back')}</a></p>
  </section>;
}
