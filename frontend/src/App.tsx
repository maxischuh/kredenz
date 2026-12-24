import {Icon} from './Icon';
import {BrandMark} from './BrandMark';
import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {destinationHref,navigate,useNavigation} from './navigation';
import {pageTop,scrollPage} from './page';
import {useI18n} from './i18n';
import {AccountView} from './features/account/AccountView';
import {Avatar} from './features/account/Avatar';
import {UserPicker} from './features/account/UserPicker';
import {SessionProvider,useSession} from './features/account/SessionContext';
import {AdminView} from './features/admin/AdminView';
import {StatusView} from './features/status/StatusView';
import {WeekView} from './features/week/WeekView';
import {DiscoverView} from './features/discover/DiscoverView';
import {LibraryView} from './features/library/LibraryView';
import {ShoppingView} from './features/shopping/ShoppingView';
import {OfflineStatus} from './offline/OfflineStatus';
import {VersionLabel} from './Version';

function Workspace() {
  const {t}=useI18n();const {me,selected,select,ownerKey}=useSession();
  const [statusOpen,setStatusOpen]=useState(false);
  const [libraryRevision,setLibraryRevision]=useState(0);
  const route=useNavigation();
  // Settings and administration open on top of the last view, so a language switch keeps its unsaved input.
  const settingsOpen=route.destination==='account'||route.destination==='admin';
  const lastView=useRef(route.destination);
  if(!settingsOpen)lastView.current=route.destination;
  useEffect(()=>{
    if(!me || route.destination==='admin')return;
    if(route.household && me.households.some(h=>h.id===route.household)){
      if(selected!==route.household)select(route.household);
    }else if(route.household || selected){navigate(route.destination,selected,null,true);}
  },[route.hash,me?.user_id,selected]);
  // Library, shopping and the view behind settings stay mounted, so they also keep their place.
  const places=useRef<Record<string,number>>({});
  const previous=useRef({destination:route.destination,selected});
  useLayoutEffect(()=>{
    const from=previous.current;previous.current={destination:route.destination,selected};
    if(from.selected!==selected)places.current={};
    const kept=route.destination==='library'||route.destination==='shopping'||from.destination==='account'||from.destination==='admin';
    scrollPage(kept?places.current[route.destination]??0:0);
  },[route.destination,selected]);
  const account=route.destination==='admin'||!me||route.destination==='account'||!selected;
  return <><div className="app-scroll" onScroll={()=>{places.current[previous.current.destination]=pageTop();}}><div className={'app-shell'+(!me?' signed-out':'')+(route.destination==='discover'?' discover-active':'')}>
    <header className="app-header"><div className="brand"><a href={destinationHref('library',selected)} aria-label="Kredenz"><BrandMark/><h1>Kredenz</h1></a></div>
      {me && selected && <OfflineStatus key={'offline:'+ownerKey} destination={route.destination} recipe={route.recipe}/>}
      {me && <a className="profile-link" href={destinationHref('account',selected)} title={me.login+' · '+t('settings.title')}><span className="sr">{me.login} · {t('settings.title')}</span><Avatar login={me.login} color={me.avatar?.color} pictureId={me.avatar?.picture_id}/></a>}
    </header>
    <main className="workspace">
      {me && selected && <div hidden={route.destination!=='library'}><LibraryView key={ownerKey} dataRevision={libraryRevision}/></div>}
      {me && selected && lastView.current==='discover' && <div hidden={settingsOpen}><DiscoverView key={ownerKey}/></div>}
      {me && selected && lastView.current==='week' && <div hidden={settingsOpen}><WeekView key={ownerKey}/></div>}
      {me && selected && <div hidden={route.destination!=='shopping'}><ShoppingView key={ownerKey} active={route.destination==='shopping'} onRecipesChanged={()=>setLibraryRevision(value=>value+1)}/></div>}
      {route.destination==='admin' ? <AdminView/> : !me ? <UserPicker/> : (route.destination==='account' || !selected) && <AccountView key={me.user_id}/>}
      {account&&<details className="system-information" onToggle={event=>setStatusOpen(event.currentTarget.open)}><summary>{t('status.title')}</summary>{statusOpen && <StatusView/>}</details>}
    </main>
    <footer className="app-footer">{me?.households.find(household=>household.id===selected)?.demo&&<a href={destinationHref('admin')}>{t('demo.active')}</a>}<VersionLabel/></footer>
  </div></div>
    {me && <nav className="main-navigation" aria-label={t('nav.main')}>
      {(['discover','week','shopping','library'] as const).map(name=>
        <a key={name} href={destinationHref(name,selected)} aria-current={route.destination===name?'page':undefined}
          onClick={()=>{if(route.destination===name&&!route.recipe)scrollPage(0,true);}}>
          <Icon name={name==='library'?'books':name==='shopping'?'shop':name} size={23}/><span>{t(`nav.${name}`)}</span>
        </a>)}
    </nav>}
  </>;
}
export function App(){return <SessionProvider><Workspace/></SessionProvider>;}
