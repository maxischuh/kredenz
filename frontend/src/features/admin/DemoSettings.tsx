import type {components} from '../../api/schema';
import {apiRequest} from '../../api/client';
import {useI18n} from '../../i18n';
import {userHref} from '../../navigation';
import {WeekAmounts} from './WeekAmounts';

export type Demo=components['schemas']['DemoView'];
const RECIPES=42;

export function DemoSettings({demo,busy,act}:{demo:Demo;busy:boolean;act:(operation:()=>Promise<unknown>)=>void}){
  const {t,language}=useI18n();
  const start=()=>act(()=>apiRequest('/admin/demo',{method:'POST',body:JSON.stringify({language})}));
  return <section className="admin-demo" aria-labelledby="admin-demo"><h3 id="admin-demo">{t('demo.title')}</h3>
    <p>{t('demo.hint',{count:RECIPES})}</p>
    {demo.login===null||demo.household_id===null?<button disabled={busy} onClick={start}>{t('demo.start')}</button>:<>
      <p><a className="button" href={userHref(demo.login)}>{t('demo.open')}</a></p>
      <WeekAmounts key={demo.household_id} household={demo.household_id} name={t('demo.active')} heading="h4"/>
      <div className="demo-actions"><button className="secondary" disabled={busy} onClick={start}>{t('demo.reset')}</button>
        <button className="secondary remove" disabled={busy} onClick={()=>act(()=>apiRequest('/admin/demo',{method:'DELETE'}))}>{t('demo.stop')}</button></div>
      <p className="muted">{t('demo.resetHint')}</p></>}
  </section>;
}
