import {createRoot} from 'react-dom/client';
import {App} from './App';
import {initializeI18n} from './i18n';
import './style.css';

initializeI18n();
createRoot(document.getElementById('root')!).render(<App/>);

if(import.meta.env.PROD&&'serviceWorker' in navigator){window.addEventListener('load',()=>{void navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).catch(()=>{/* Shopping reports local availability independently. */});});}
