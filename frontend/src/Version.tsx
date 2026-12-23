import {useI18n} from './i18n';

/** Set from package.json when the app is built. */
declare const __APP_VERSION__:string;
export const version=__APP_VERSION__;

/** The release number; a small italic beta marks every release before the final one. */
export function VersionLabel({value=version}:{value?:string}){
  const {t}=useI18n();const [number,stage]=value.split('-');
  return <p className="version" title={value}>{t('app.version',{version:number})}{stage?.startsWith('beta')&&<> <i aria-hidden="true">β</i><span className="sr">Beta</span></>}</p>;
}
