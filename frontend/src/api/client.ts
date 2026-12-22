import type { paths } from './schema';

type HealthPath = '/api/v1/health/live' | '/api/v1/health/ready';
type Health = paths['/api/v1/health/live']['get']['responses'][200]['content']['application/json'];

export async function getHealth(path: HealthPath, signal: AbortSignal): Promise<Health> {
  const response = await fetch(path, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('Health unavailable');
  const body: Health = await response.json();
  if (body.status !== 'ok') throw new Error('Invalid health response');
  return body;
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, public params: Record<string, string | number> = {},
    /** Stable codes from a list-valued `reasons` parameter; never displayed untranslated. */
    public reasons: string[] = []) { super(code); }
}

export async function apiRequest<T>(path: string, options: RequestInit = {}, csrfToken?: string): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (csrfToken) headers.set('X-CSRF-Token', csrfToken);
  let response: Response;
  try { response = await fetch('/api/v1' + path, { ...options, headers, credentials: 'same-origin', cache: 'no-store' }); }
  catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'NETWORK_ERROR');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw responseError(response.status,body);
  }
  return response.status === 204 ? undefined as T : response.json();
}


export function responseError(status:number,body:unknown):ApiError {
  const envelope=body && typeof body==='object' ? body as {error?:unknown} : {};
  const detail=envelope.error && typeof envelope.error==='object' ? envelope.error as {code?:unknown;params?:unknown} : {};
  const raw=detail.params;
  const params=raw && typeof raw==='object' && !Array.isArray(raw) ? Object.fromEntries(Object.entries(raw).filter(([,value])=>typeof value==='string' || typeof value==='number')) as Record<string,string|number> : {};
  const listed=raw && typeof raw==='object' ? (raw as {reasons?:unknown}).reasons : null;
  const reasons=Array.isArray(listed) ? listed.filter(value=>typeof value==='string') : [];
  return new ApiError(status,typeof detail.code==='string' ? detail.code : 'unknown',params,reasons);
}
