import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import { Badge } from '../../components/ui.tsx';
import { Switch } from '../../components/shadcn/primitives/switch';
import { text } from '../../lib/data.ts';
import { healthTone, monitoringView } from '../../lib/monitoring.ts';
import { useTableView } from '../../lib/useTableView.tsx';
import { DataTable } from '../../components/shadcn/DataTable.tsx';

export function MonitoringPanel({ value }: { value: unknown }) {
  const { t } = useI18n();
  const health = monitoringView(value);
  const [attentionOnly, setAttentionOnly] = useState(false);
  const visible = attentionOnly
    ? health.checks.filter((check) => check.state !== 'ok')
    : health.checks;
  const checks = useTableView(visible, [
    { key: 'check', label: t('monitoring.check'), value: (item) => text(item.label) },
    {
      key: 'state',
      label: t('common.labels.state'),
      value: (item) => text(item.state),
      render: (item) => (
        <Badge indicator tone={health.historical ? 'warning' : healthTone(text(item.state))}>
          {text(item.state, 'unknown')}
        </Badge>
      ),
    },
    { key: 'evidence', label: t('monitoring.evidence'), value: (item) => text(item.summary) },
  ]);
  const at = new Date(text(health.checkedAt));
  return (
    <section className="monitoring-section" aria-label={t('monitoring.platformMonitoring')}>
      <header className="spread">
        <h3>{t('monitoring.platformMonitoring')}</h3>
        <Badge indicator tone={healthTone(health.status)}>
          {health.status}
        </Badge>
      </header>
      {health.status === 'not configured' ? (
        <p>{t('monitoring.collectorSetupHint')}</p>
      ) : (
        <>
          <p className="muted">
            {Number.isNaN(at.getTime())
              ? t('common.noVerifiedCollectionTimestamp')
              : t('monitoring.lastCollected', { date: at.toLocaleString() })}
          </p>
          {health.historical ? (
            <p role="alert" className="notice">
              {t('monitoring.historicalEvidenceWarning')}
            </p>
          ) : (
            health.checks.length > 0 && (
              <dl className="operation-summary">
                <div>
                  <dt>{t('monitoring.failedCount')}</dt>
                  <dd>
                    <strong>{health.failed}</strong>
                  </dd>
                </div>
                <div>
                  <dt>{t('monitoring.warningCount')}</dt>
                  <dd>
                    <strong>{health.warnings}</strong>
                  </dd>
                </div>
                <div>
                  <dt>{t('monitoring.unverifiedCount')}</dt>
                  <dd>
                    <strong>{health.unverified}</strong>
                  </dd>
                </div>
              </dl>
            )
          )}
        </>
      )}
      {health.checks.length > 0 && (
        <>
          <div className="mb-3">
            <label className="inline-flex items-center gap-2">
              <Switch checked={attentionOnly} onCheckedChange={setAttentionOnly} />
              {t('monitoring.attentionOnly')}
            </label>
          </div>
          {checks.controls}
          <DataTable
            label={t('monitoring.platformMonitoringChecks')}
            view={checks}
            rowId={(item) => text(item.id)}
          />
        </>
      )}
    </section>
  );
}
