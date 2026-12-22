import { useSyncExternalStore } from 'react';
import de from './de.json';
import en from './en.json';

export type Language = 'de' | 'en';
export type TranslationKey = keyof typeof de;
type PluralBase<Key> = Key extends `${infer Base}_one` ? Base : never;
export type PluralKey = PluralBase<TranslationKey>;
export type Parameters = Record<string, string | number>;
export const locales = { de: 'de-DE', en: 'en-GB' } as const;
export const catalogs = { de, en: en satisfies Record<TranslationKey, string> };
const anonymousKey = 'mise.anonymous-language';
const defaultKey = 'mise.default-language';
const listeners = new Set<() => void>();
let generation = 0;
let saveAccount: ((language: Language) => Promise<void>) | null = null;
let savedLanguage: Language = 'en';
let state: {
  language: Language; accountId: string | null; pending: boolean;
  unsaved: boolean; failed: boolean; retryLanguage: Language | null;
} = { language: 'en', accountId: null, pending: false, unsaved: false, failed: false, retryLanguage: null };

export function isLanguage(value: unknown): value is Language { return value === 'de' || value === 'en'; }
/** What this browser chose, else the default set in administration as last seen, else English. */
function anonymousLanguage(): Language {
  try { return [anonymousKey, defaultKey].map(key => localStorage.getItem(key)).find(isLanguage) ?? 'en'; }
  catch { return 'en'; }
}
function update(changes: Partial<typeof state>) {
  state = { ...state, ...changes };
  if (typeof document !== 'undefined') document.documentElement.lang = state.language;
  for (const listener of listeners) listener();
}
export function initializeI18n() {
  update({ language: anonymousLanguage() });
}
/** Applies the default from administration. It never replaces a choice made in this browser or by the user. */
export function setDefaultLanguage(language: Language) {
  try { localStorage.setItem(defaultKey, language); } catch { /* Storage is optional. */ }
  if (state.accountId === null) update({ language: anonymousLanguage() });
}
export function getLanguage() { return state.language; }
export function translate(key: string, params: Parameters = {}, language: Language = state.language): string {
  let actual = key;
  if (typeof params.count === 'number' && `${key}_one` in de) {
    actual += '_' + new Intl.PluralRules(locales[language],{maximumFractionDigits:4}).select(params.count);
  }
  const dictionary = catalogs[language] as Record<string, string>;
  const fallback = en as Record<string, string>;
  const lookup = (resource: Record<string, string>) => Object.hasOwn(resource, actual) ? resource[actual] : undefined;
  const template = lookup(dictionary) ?? lookup(fallback) ?? dictionary['errors.unknown'];
  return template.replace(/{{(\w+)}}/g, (_, name: string) => {
    const value = params[name];
    if (value === undefined) return dictionary['errors.unknown'];
    return typeof value === 'number' ? new Intl.NumberFormat(locales[language],{maximumFractionDigits:4}).format(value) : value;
  });
}
export function t(key: TranslationKey | PluralKey, params?: Parameters): string { return translate(key, params); }
export function errorText(error: unknown): string {
  const code = error && typeof error === 'object' && 'code' in error ? String(error.code) : 'NETWORK_ERROR';
  const params = error && typeof error === 'object' && 'params' in error ? error.params as Parameters : {};
  return translate(`errors.${code}`, code === 'IMPORT_LIMIT' ? {...params,limit:translate(`limits.${params.limit}`)} : params);
}

export function useI18n() {
  const snapshot = useSyncExternalStore(
    listener => { listeners.add(listener); return () => { listeners.delete(listener); }; },
    () => state,
  );
  return { ...snapshot, t };
}

export function setAccountLanguage(accountId: string | null, language: Language = 'en', save?: (value: Language) => Promise<void>) {
  if (accountId === state.accountId && accountId !== null) {
    saveAccount = save ?? saveAccount;
    if (!state.unsaved && !state.pending) { savedLanguage = language; update({ language }); }
    return;
  }
  generation += 1;
  saveAccount = save ?? null;
  savedLanguage = language;
  update({ accountId, language: accountId ? language : anonymousLanguage(), pending: false, failed: false, unsaved: false, retryLanguage: null });
}

export async function changeLanguage(language: Language) {
  const previous = savedLanguage;
  const owner = generation;
  const saver = saveAccount;
  update({ language, failed: false, retryLanguage: null });
  if (!state.accountId || !saver) {
    try { localStorage.setItem(anonymousKey, language); } catch { /* Storage is optional. */ }
    update({ pending: false, unsaved: false });
    return;
  }
  if (!navigator.onLine) { update({ unsaved: true, retryLanguage: language }); return; }
  update({ pending: true });
  try {
    await saver(language);
    if (owner !== generation) return;
    savedLanguage = language;
    update({ pending: false, unsaved: false, failed: false, retryLanguage: null });
  } catch {
    if (owner !== generation) return;
    if (!navigator.onLine) update({ pending: false, unsaved: true, retryLanguage: language });
    else update({ language: previous, pending: false, unsaved: false, failed: true, retryLanguage: language });
  }
}
