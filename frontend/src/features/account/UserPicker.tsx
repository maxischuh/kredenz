import {useEffect,useState} from 'react';
import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {destinationHref,navigate,readNavigation} from '../../navigation';
import {errorText,useI18n} from '../../i18n';
import {LanguagePicker} from '../../i18n/LanguagePicker';
import {useSession} from './SessionContext';

type User=components['schemas']['UserResult'];

export function UserPicker(){
  const {t}=useI18n();const {loading,error:sessionError,chooseUser}=useSession();
  const [users,setUsers]=useState<User[]|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState<unknown>(null);
  useEffect(()=>{
    if(loading)return;
    const controller=new AbortController();
    apiRequest<User[]>('/users',{signal:controller.signal}).then(result=>{setUsers(result);setError(null);},reason=>{if(!controller.signal.aborted)setError(reason);});
    return()=>controller.abort();
  },[loading]);
  async function choose(login:string){
    setBusy(true);setError(null);
    try{await chooseUser(login);if(readNavigation().destination==='account')navigate('library',null,null,true);}
    catch(reason){setError(reason);setBusy(false);}
  }
  if(loading)return <section className="account"><p role="status">{t('account.loading')}</p></section>;
  const failure=error??sessionError;
  return <section className="account user-picker" aria-labelledby="picker-title">
    <h2 id="picker-title">{t('account.who')}</h2>
    <div className="user-choice">{failure!==null&&<p role="alert">{errorText(failure)}</p>}
    {users===null?(error===null?<p role="status">{t('account.usersLoading')}</p>:<button onClick={()=>location.reload()}>{t('actions.retry')}</button>)
      :users.length===0?<p>{t('account.noUsers')}</p>
      :<ul className="user-list">{users.map(user=><li key={user.user_id}><button className="secondary" disabled={busy} onClick={()=>void choose(user.login)}>{user.login}</button></li>)}</ul>}</div>
    <div className="settings-row"><LanguagePicker/></div>
    <p><a href={destinationHref('admin')}>{t('admin.title')}</a></p>
  </section>;
}
