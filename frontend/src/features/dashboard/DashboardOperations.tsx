import { ArrowRight, Blocks, Server } from 'lucide-react';
import { Badge } from '../../components/shadcn/primitives/badge';
import { Card } from '../../components/ui.tsx';
import { payload, row, text, timestamp, truth } from '../../lib/data.ts';
import { useI18n } from '../../lib/i18n.tsx';
import { monitoringView } from '../../lib/monitoring.ts';
import { Link } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';

export function DashboardOperations() {
  const { t } = useI18n();
  const resource = useResource('/api/admin/operations', 60000);
  const data = payload(resource.data);
  const monitoring = monitoringView(data.monitoring);
  const lifecycle = row(data.lifecycle);
  const unverified =
    !monitoring.checks.length ||
    monitoring.status === 'not configured' ||
    monitoring.status === 'unknown' ||
    monitoring.unverified > 0;
  const failed =
    !monitoring.historical && (monitoring.status === 'failed' || monitoring.failed > 0);
  const warning =
    monitoring.status === 'degraded' || monitoring.status === 'warning' || monitoring.warnings > 0;
  const unavailable = resource.error || monitoring.historical;
  const state = resource.loading
    ? t('dashboard.checkingMonitoring')
    : unavailable
      ? t('dashboard.monitoringUnavailable')
      : failed
        ? t('dashboard.monitoringFailed')
        : warning
          ? t('dashboard.monitoringNeedsAttention')
          : unverified
            ? t('dashboard.monitoringUnverified')
            : t('dashboard.monitoringHealthy');

  return (
    <Card
      title={t('navigation.platformStatus')}
      className="dashboard-panel dashboard-operations"
      action={<Link href="/operations?tab=health">{t('dashboard.openDiagnostics')}</Link>}
    >
      <div className="dashboard-health">
        <Badge
          variant="outline"
          className={
            unavailable || failed
              ? 'border-danger text-danger'
              : warning || unverified || resource.loading
                ? 'border-line text-muted'
                : 'border-success text-success'
          }
        >
          <span className="size-1.5 rounded-full bg-current" aria-hidden="true" />
          {state}
        </Badge>
        {!resource.error && truth(data.maintenance) && (
          <Badge variant="outline" className="border-line text-warning">
            {t('maintenance.maintenanceMode')}
          </Badge>
        )}
        {!resource.error && text(monitoring.checkedAt) && (
          <small>{t('dashboard.checkedAt', { date: timestamp(monitoring.checkedAt) })}</small>
        )}
      </div>
      <Link href="/manage-instances" className="dashboard-operations-link">
        <Server aria-hidden="true" />
        <span>{t('navigation.runningChallenges')}</span>
        {!resource.error && lifecycle.ACTIVE != null && <strong>{text(lifecycle.ACTIVE)}</strong>}
        <ArrowRight aria-hidden="true" />
      </Link>
      <Link href="/operations?tab=capacity" className="dashboard-operations-link">
        <Blocks aria-hidden="true" />
        <span>{t('overview.readyCopies')}</span>
        {!resource.error && lifecycle.READY != null && <strong>{text(lifecycle.READY)}</strong>}
        <ArrowRight aria-hidden="true" />
      </Link>
    </Card>
  );
}
