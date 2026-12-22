import type { components } from './schema';
import { ApiError, responseError } from './client';

type Report = components['schemas']['ImportReport'];
export function importMela(household:string,file:File,csrf:string,onProgress:(value:number)=>void,signal:AbortSignal):Promise<Report> {
  return new Promise((resolve,reject)=>{
    const request=new XMLHttpRequest();
    const abort=()=>request.abort();
    request.open('POST',`/api/v1/households/${household}/imports`);
    request.responseType='json'; request.withCredentials=true;
    request.setRequestHeader('X-CSRF-Token',csrf);
    request.upload.onprogress=event=>{if(event.lengthComputable) onProgress(event.loaded/event.total);};
    request.upload.onload=()=>onProgress(1);
    request.onerror=()=>reject(new ApiError(0,'NETWORK_ERROR'));
    request.onabort=()=>reject(new ApiError(0,'REQUEST_CANCELLED'));
    request.onload=()=>{
      if(request.status<200 || request.status>=300){reject(responseError(request.status,request.response));return;}
      const report=request.response as Report | null;
      if(!report || typeof report.import_id!=='string' || !Array.isArray(report.errors) || !['created','updated','unchanged','failed','warnings'].every(key=>typeof (report as unknown as Record<string,unknown>)[key]==='number')) {
        reject(new ApiError(502,'INVALID_RESPONSE'));return;
      }
      resolve(report);
    };
    request.onloadend=()=>signal.removeEventListener('abort',abort);
    if(signal.aborted){reject(new ApiError(0,'REQUEST_CANCELLED'));return;}
    signal.addEventListener('abort',abort,{once:true});
    const body=new FormData();body.append('file',file);request.send(body);
  });
}
