import { useEffect, useState } from 'react';
import { useI18n } from '../../i18n';
import { getHealth } from '../../api/client';
import { version } from '../../Version';

type State = 'loading' | 'ok' | 'error';


export function StatusView() {
  const { t } = useI18n();
  const [api, setApi] = useState<State>('loading');
  const [database, setDatabase] = useState<State>('loading');
  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      await Promise.all([
        getHealth('/api/v1/health/live', controller.signal).then(
          () => setApi('ok'), () => { if (!controller.signal.aborted) setApi('error'); },
        ),
        getHealth('/api/v1/health/ready', controller.signal).then(
          () => setDatabase('ok'), () => { if (!controller.signal.aborted) setDatabase('error'); },
        ),
      ]);
    }
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 5000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);
  return <section className="system-status" aria-labelledby="status-title"><h2 id="status-title">{t('status.title')}</h2>
      <dl aria-live="polite"><dt>{t('status.api')}</dt><dd>{t(`status.${api}`)}</dd>
        <dt>{t('status.database')}</dt><dd>{t(`status.${database}`)}</dd>
        <dt>{t('status.version')}</dt><dd>{version}</dd></dl>
      <p><a href="https://github.com/maxischuh/kredenz" target="_blank" rel="noreferrer">{t('status.source')}</a></p>
    </section>;
}
