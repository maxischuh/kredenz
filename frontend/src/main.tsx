import {createRoot} from 'react-dom/client';
import {App} from './App';
import {apiRequest} from './api/client';
import type {components} from './api/schema';
import {initializeI18n,setDefaultLanguage} from './i18n';
import './style.css';

initializeI18n();
void apiRequest<components['schemas']['InstallationSettings']>('/settings').then(settings=>setDefaultLanguage(settings.default_language),()=>{/* Offline, the last known default stays. */});
createRoot(document.getElementById('root')!).render(<App/>);

if(import.meta.env.PROD&&'serviceWorker' in navigator){window.addEventListener('load',()=>{void navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).catch(()=>{/* Shopping reports local availability independently. */});});}
