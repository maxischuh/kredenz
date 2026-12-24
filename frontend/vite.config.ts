import { defineConfig } from 'vitest/config';
import type {Plugin} from 'vite';
import packageInfo from './package.json' with {type:'json'};
import react from '@vitejs/plugin-react';

function offlineShell():Plugin{return {
  name:'kredenz-public-offline-shell',apply:'build',
  generateBundle(_,bundle){
    const files=['/','/index.html',...Object.keys(bundle).filter(name=>/\.(?:js|css|woff2)$/.test(name)).map(name=>'/'+name)];
    const version='kredenz-shell-'+Object.keys(bundle).sort().join('-');
    this.emitFile({type:'asset',fileName:'sw.js',source:`
const CACHE=${JSON.stringify(version)}, FILES=${JSON.stringify(files)};
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(FILES))));
self.addEventListener('activate',event=>event.waitUntil(Promise.all([self.clients.claim(),caches.keys().then(keys=>Promise.all(keys.filter(key=>/^(kredenz|mise)-shell-/.test(key)&&key!==CACHE).map(key=>caches.delete(key))))])));
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url);
 if(request.method!=='GET'||url.origin!==self.location.origin||url.pathname==='/api'||url.pathname.startsWith('/api/'))return;
 // Away from home a request can hang instead of failing, so the saved shell opens after one second.
 if(request.mode==='navigate')event.respondWith((async()=>{
  const saved=await caches.match('/index.html',{ignoreVary:true});if(!saved)return fetch(request);
  const online=fetch(request).then(response=>response.status>=500?saved:response,()=>saved);
  return Promise.race([online,new Promise(resolve=>setTimeout(()=>resolve(saved),1000))]);
 })());
 else if(FILES.includes(url.pathname))event.respondWith(caches.open(CACHE).then(async cache=>(await cache.match(url.pathname,{ignoreVary:true}))||fetch(request)));
});
`});
  },
};}

export default defineConfig({
  define: {__APP_VERSION__: JSON.stringify(packageInfo.version)},
  plugins: [react(),offlineShell()],
  cacheDir: process.env.KREDENZ_VITE_CACHE_DIR ?? 'node_modules/.vite',
  server: {watch:process.env.KREDENZ_VITE_POLLING==='1'?{usePolling:true}:undefined, proxy: { '/api': {target:process.env.KREDENZ_DEV_API_TARGET ?? 'http://127.0.0.1:8000',ws:true} } },
  test: { environment: 'jsdom', include: ['src/**/*.test.tsx', 'src/**/*.test.ts'], restoreMocks: true },
});
