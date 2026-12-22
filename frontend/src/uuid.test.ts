import {afterEach,expect,it,vi} from 'vitest';
import {randomUUID} from './uuid';

afterEach(()=>vi.unstubAllGlobals());

it('creates distinct version 4 UUIDs without a secure context',()=>{
  const real=globalThis.crypto;
  vi.stubGlobal('crypto',{getRandomValues:real.getRandomValues.bind(real)});
  const values=Array.from({length:50},()=>randomUUID());
  for(const value of values)expect(value).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  expect(new Set(values).size).toBe(50);
});
