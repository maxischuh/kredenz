import {afterEach,beforeEach,expect,it,vi} from 'vitest';

const household='/households/11111111-1111-4111-8111-111111111111';
const copies=new Map<string,{value:unknown;savedAt:string}>();
vi.mock('../offline/storage',()=>({activeScope:()=>'user:household',hasCopy:async(_:string,path:string)=>copies.has(path),readCopy:async(_:string,path:string)=>copies.get(path),
 saveCopy:async(_:string,path:string,value:unknown)=>{copies.set(path,{value,savedAt:'2027-01-04T10:00:00.000Z'});}}));
type Client=typeof import('./client');type Connection=typeof import('../offline/connection');let client:Client;let connection:Connection;
const answer=(body:unknown,status=200)=>new Response(typeof body==='string'?body:JSON.stringify(body),{status});
/** Never answers, like a request to a home server while the VPN is off. */
const hanging=(_:unknown,options?:RequestInit)=>new Promise<Response>((_resolve,reject)=>{options!.signal!.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')));});
beforeEach(async()=>{copies.clear();vi.resetModules();vi.useFakeTimers();client=await import('./client');connection=await import('../offline/connection');});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});

it('opens the saved copy shortly after a hanging start and then without waiting',async()=>{
 copies.set('/plans',{value:['saved'],savedAt:'2027-01-03T10:00:00.000Z'});const request=vi.fn(hanging);vi.stubGlobal('fetch',request);
 const first=client.apiRequest(household+'/plans');await vi.advanceTimersByTimeAsync(2_500);
 expect(await first).toEqual(['saved']);expect(connection.getReach()).toBe('offline');
 expect(await client.apiRequest(household+'/plans')).toEqual(['saved']);expect(request).toHaveBeenCalledTimes(1);
 await expect(client.apiRequest(household+'/members')).rejects.toMatchObject({status:0,code:'OFFLINE_NOT_SAVED'});
});
it('waits patiently on a slow connection when nothing is saved',async()=>{
 vi.stubGlobal('fetch',()=>new Promise(resolve=>setTimeout(()=>resolve(answer(['slow'])),9_000)));
 const read=client.apiRequest(household+'/plans');await vi.advanceTimersByTimeAsync(9_000);expect(await read).toEqual(['slow']);expect(copies.get('/plans')?.value).toEqual(['slow']);
});
it('treats an unavailable proxy target as lost but keeps real server errors',async()=>{
 copies.set('/plans',{value:['saved'],savedAt:'2027-01-03T10:00:00.000Z'});vi.stubGlobal('fetch',async()=>answer('<html>Bad gateway</html>',502));
 expect(await client.apiRequest(household+'/plans')).toEqual(['saved']);expect(connection.getReach()).toBe('offline');
 vi.stubGlobal('fetch',async()=>answer({error:{code:'NOT_FOUND'}},404));
 await expect(client.apiRequest(household+'/plans',{},undefined,{live:true})).rejects.toMatchObject({status:404,code:'NOT_FOUND'});expect(connection.getReach()).toBe('online');
});
it('never sends a change into a connection known to be lost',async()=>{
 const request=vi.fn(async(..._parameters:unknown[])=>{throw new TypeError('Failed to fetch');});vi.stubGlobal('fetch',request);connection.unreachable();
 await expect(client.apiRequest(household+'/plans',{method:'POST',body:'{}'})).rejects.toMatchObject({status:0});
 expect(request.mock.calls.map(call=>call[0])).toEqual(['/api/v1/me']);
});
it('does not save private data outside the readable set and leaves a cancelled read alone',async()=>{
 vi.stubGlobal('fetch',async()=>answer({}));
 for(const path of ['/stores','/plans/1/shopping','/recipes?cursor=x','/recipes/1/nutrition','/nutrition/targets'])await client.apiRequest(household+path);
 await client.apiRequest('/me');expect([...copies.keys()]).toEqual([]);
 vi.stubGlobal('fetch',hanging);const controller=new AbortController();const read=client.apiRequest(household+'/plans',{signal:controller.signal});await vi.advanceTimersByTimeAsync(1);controller.abort();
 await expect(read).rejects.toMatchObject({name:'AbortError'});expect(connection.getReach()).toBe('online');
});
it('asks views to read again once a lost connection returns',async()=>{
 vi.stubGlobal('fetch',async()=>answer({}));await client.apiRequest('/me');expect(connection.getReach()).toBe('online');
 connection.unreachable();await client.apiRequest('/me');await client.apiRequest('/me');
 let epoch=0;const stop=connection.subscribe(()=>{});stop();const {renderHook}=await import('@testing-library/react');epoch=renderHook(()=>connection.useConnection()).result.current.epoch;expect(epoch).toBe(1);
});
