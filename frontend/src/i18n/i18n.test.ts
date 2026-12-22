import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { catalogs, changeLanguage, getLanguage, initializeI18n, setAccountLanguage, setDefaultLanguage, translate, errorText } from './index';
import { ApiError, apiRequest } from '../api/client';
import { formatDate, formatNumber, formatPercent, formatQuantity, formatTime, parseDecimal } from './format';

afterEach(() => vi.unstubAllGlobals());

beforeEach(() => { localStorage.clear(); setAccountLanguage(null); initializeI18n(); vi.restoreAllMocks(); });

it('has identical nonempty keys, interpolation names and plural families', () => {
  expect(Object.keys(catalogs.en).sort()).toEqual(Object.keys(catalogs.de).sort());
  for (const key of Object.keys(catalogs.de) as (keyof typeof catalogs.de)[]) {
    expect(catalogs.de[key].trim()).not.toBe('');
    expect(catalogs.en[key].trim()).not.toBe('');
    const variables = (text: string) => [...text.matchAll(/{{(\w+)}}/g)].map(match => match[1]).sort();
    expect(variables(catalogs.en[key])).toEqual(variables(catalogs.de[key]));
    if (key.endsWith('_one')) expect(key.replace(/_one$/, '_other') in catalogs.de).toBe(true);
  }
  expect(translate('not.present.in.either.catalog', {}, 'en')).toBe('Something went wrong.');
  expect(translate('constructor', {}, 'de')).toBe('Etwas ist schiefgelaufen.');
});

it('defaults to English without browser detection and persists only explicit anonymous choices', async () => {
  vi.spyOn(navigator, 'language', 'get').mockReturnValue('de-DE');
  initializeI18n();
  expect(getLanguage()).toBe('en');
  await changeLanguage('de');
  setAccountLanguage(null); initializeI18n();
  expect(getLanguage()).toBe('de');
  expect(document.documentElement.lang).toBe('de');
});

it('applies the installation default until a person chooses', async () => {
  setDefaultLanguage('de');
  expect(getLanguage()).toBe('de');
  initializeI18n();
  expect(getLanguage()).toBe('de');
  setAccountLanguage('first', 'en');
  setDefaultLanguage('de');
  expect(getLanguage()).toBe('en');
  setAccountLanguage(null);
  await changeLanguage('en');
  setDefaultLanguage('de');
  expect(getLanguage()).toBe('en');
});

it('isolates anonymous and account choices and ignores stale account saves', async () => {
  await changeLanguage('en');
  let finish: (() => void) | undefined;
  setAccountLanguage('first', 'de', () => new Promise(resolve => { finish = resolve; }));
  expect(getLanguage()).toBe('de');
  const pending = changeLanguage('en');
  expect(getLanguage()).toBe('en');
  setAccountLanguage('second', 'de', async () => {});
  finish!(); await pending;
  expect(getLanguage()).toBe('de');
  setAccountLanguage(null);
  expect(getLanguage()).toBe('en');
});

it('rolls back failed persistence and allows an unsaved offline display change', async () => {
  setAccountLanguage('first', 'de', async () => { throw new Error('test failure'); });
  await changeLanguage('en');
  expect(getLanguage()).toBe('de');
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
  await changeLanguage('en');
  expect(getLanguage()).toBe('en');
});

it('formats explicit locales and calendar days without changing business values', () => {
  expect(formatNumber('0.72','de')).toBe('0,72');
  expect(formatNumber('0.72','en')).toBe('0.72');
  expect(formatQuantity('1.5','kg','de')).toBe('1,5\u00a0kg');
  expect(formatPercent(0.25,'en')).toBe('25%');
  expect(formatPercent(0.25,'de')).toContain('25');
  expect(translate('servings',{count:1},'de')).toBe('1 Portion');
  expect(translate('servings',{count:2},'en')).toBe('2 servings');
  expect(translate('servings',{count:0},'de')).toBe('0 Portionen');
  expect(translate('servings',{count:0.0001},'de')).toBe('0,0001 Portionen');
  expect(translate('servings',{count:1.0001},'en')).toBe('1.0001 servings');
  expect(parseDecimal('1,5','de')).toBe('1.5');
  expect(parseDecimal('1.5','en')).toBe('1.5');
  expect(parseDecimal('123456789012.1234','en')).toBe('123456789012.1234');
  expect(() => parseDecimal('1,234.5','en')).toThrow();
  expect(() => parseDecimal('1.234,5','de')).toThrow();
  expect(() => parseDecimal('1.5','de')).toThrow();
  expect(formatDate('2027-01-04','en')).toContain('4 Jan 2027');
  expect(formatDate('2027-01-04','de')).toContain('04.01.2027');
  expect(() => formatDate('2027-02-31')).toThrow();
  expect(formatTime('2027-01-04T12:30:00Z','Europe/Berlin','de')).toBe('13:30');
});


it('localizes structured limits and never uses raw diagnostic prose', async () => {
  setDefaultLanguage('de');
  const limit = new ApiError(413,'IMPORT_LIMIT',{limit:'upload_bytes',maximum:1024});
  expect(errorText(limit)).toContain('Dateigröße in Bytes');
  expect(errorText(limit)).toContain('1.024');
  expect(errorText(limit)).not.toContain('upload_bytes');
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ok:false,status:503,json:async()=>({error:{code:'DATABASE_UNAVAILABLE',params:null,message:'PRIVATE DIAGNOSTIC'}})}));
  try { await apiRequest('/me'); throw new Error('Expected request failure'); }
  catch (error) {
    expect(error).toBeInstanceOf(ApiError);
    expect(errorText(error)).toBe('Die Datenbank ist derzeit nicht erreichbar.');
    expect(errorText(error)).not.toContain('PRIVATE');
  }
});
