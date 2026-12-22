import { changeLanguage, isLanguage, useI18n } from './index';

export const languageOptions = <><option value="en" lang="en">English</option><option value="de" lang="de">Deutsch</option></>;

export function LanguagePicker() {
  const {language, pending, unsaved, failed, retryLanguage, t} = useI18n();
  return <div className="language-settings">
    <label htmlFor="ui-language">{t('settings.language')}</label><select id="ui-language" value={language} disabled={pending} onChange={event => {
      if (isLanguage(event.target.value)) void changeLanguage(event.target.value);
    }}>{languageOptions}</select>
    {pending && <p role="status">{t('settings.saving')}</p>}
    {unsaved && <p role="status">{t('settings.unsaved')}</p>}
    {failed && <p role="alert">{t('settings.saveFailed')}</p>}
    {retryLanguage && <button onClick={() => void changeLanguage(retryLanguage)}>{t('actions.retry')}</button>}
  </div>;
}
