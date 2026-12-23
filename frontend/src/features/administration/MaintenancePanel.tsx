import { Button } from '../../components/shadcn/primitives/button';
import { useI18n } from '../../lib/i18n.tsx';
import { Badge, Card, ResourceState } from '../../components/ui.tsx';
import { number, payload, row, rows, text, truth } from '../../lib/data.ts';
import { Link } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import { DataTable } from '../../components/shadcn/DataTable.tsx';

export function MaintenancePanel() {
  const { t } = useI18n();
  const resource = useResource('/api/admin/maintenance', 15000),
    data = payload(resource.data),
    release = row(data.release);
  const transactions = useTableView(rows(data.transactions), [
    {
      key: 'id',
      label: t('maintenance.transaction'),
      value: (item) => text(item.id),
      render: (item) => <code>{text(item.id)}</code>,
    },
    { key: 'version', label: t('common.labels.version'), value: (item) => text(item.version) },
    {
      key: 'phase',
      label: t('maintenance.phase'),
      value: (item) => text(item.phase),
      render: (item) => (
        <Badge tone={item.phase === 'RECOVERY_REQUIRED' ? 'critical' : ''}>
          {text(item.phase)}
        </Badge>
      ),
    },
    {
      key: 'checkpoint',
      label: t('maintenance.checkpointRecorded'),
      value: (item) => (truth(item.checkpoint_recorded) ? t('common.yes') : t('common.no')),
    },
    {
      key: 'committed',
      label: t('maintenance.committed'),
      value: (item) => (truth(item.committed) ? t('common.yes') : t('common.no')),
    },
  ]);
  return (
    <ResourceState {...resource}>
      <Card
        title={t('maintenance.maintenanceAndReleaseRecovery')}
        action={
          <Button variant="outline" size="sm" className="secondary small" onClick={resource.reload}>
            {t('maintenance.refreshReleaseStatus')}
          </Button>
        }
      >
        <dl className="operation-summary">
          <div>
            <dt>{t('maintenance.maintenanceMode')}</dt>
            <dd>
              <Badge indicator tone={truth(data.maintenance) ? 'warning' : 'active'}>
                {truth(data.maintenance) ? t('common.on') : t('common.off')}
              </Badge>
            </dd>
          </div>
          <div>
            <dt>{t('maintenance.recordedRelease')}</dt>
            <dd>
              <strong>{text(release.version, t('common.unknown'))}</strong>
            </dd>
            {Boolean(release.commit) && (
              <dd>
                <code>{text(release.commit)}</code>
              </dd>
            )}
          </div>
          <div>
            <dt>{t('maintenance.pendingRequests')}</dt>
            <dd>
              <strong>{number(data.pending_requests)}</strong>
            </dd>
            <dd>
              <Link href="/operations?tab=jobs">{t('maintenance.inspectJobs')}</Link>
            </dd>
          </div>
        </dl>
        <Link href="/operations?tab=health">
          {t('maintenance.inspectBackupArchiveAndServiceEvidence')}
        </Link>
      </Card>
      <Card title={t('maintenance.recordedReleaseTransactions')}>
        {truth(data.unavailable) && (
          <p className="notice">{t('maintenance.releaseTransactionHistoryCouldNotBeRead')}</p>
        )}
        {truth(data.truncated) && <p className="notice">{t('maintenance.historyLimitHint')}</p>}
        {transactions.controls}
        {rows(data.transactions).length ? (
          <DataTable
            label={t('maintenance.recordedReleaseTransactions')}
            view={transactions}
            rowId={(item) => text(item.id)}
          />
        ) : (
          <p>{t('maintenance.emptyTransactions')}</p>
        )}
      </Card>
    </ResourceState>
  );
}
