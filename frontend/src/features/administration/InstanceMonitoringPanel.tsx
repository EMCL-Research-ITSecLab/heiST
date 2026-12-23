import { useI18n } from '../../lib/i18n.tsx';
import { Badge, Stat } from '../../components/ui.tsx';
import { number, row, rows, text } from '../../lib/data.ts';
import { healthTone } from '../../lib/monitoring.ts';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';

function timestamp(value: unknown) {
  const date = new Date(text(value));
  return Number.isNaN(date.getTime()) ? 'Unknown' : date.toLocaleString();
}

export function InstanceMonitoringPanel({
  value,
  networks,
}: {
  value: unknown;
  networks: unknown;
}) {
  const { t } = useI18n();
  const data = row(value);
  const machines = useTableView(rows(data.machines), [
    { key: 'vm', label: t('monitoring.vm'), value: (item) => number(item.machine_id) },
    { key: 'state', label: t('monitoring.vmState'), value: (item) => text(item.vm_status) },
    { key: 'agent', label: t('monitoring.agent'), value: (item) => text(item.agent_status) },
    { key: 'last', label: t('monitoring.lastSeen'), value: (item) => text(item.last_keepalive) },
  ]);
  return (
    <section aria-label={t('monitoring.challengeMonitoring')}>
      <h3>
        {t('monitoring.challengeMonitoring') + ' '}
        <Badge>{text(data.status, 'unknown')}</Badge>
      </h3>
      <p className="muted">
        {t('monitoring.collected') + ' '}
        {timestamp(data.checked_at)}
        {t('monitoring.agentCoverageCaveat')}
      </p>
      <div className="stats-grid">
        <Stat
          label={t('monitoring.hostActivityDelivery')}
          value={t('monitoring.captureUnverified')}
        />
        <Stat label={t('monitoring.packetCoverage')} value={t('monitoring.captureUnverified')} />
        <Stat label={t('monitoring.instanceNetworks')} value={rows(networks).length} />
        <Stat label={t('monitoring.vm')} value={rows(data.machines).length} />
      </div>
      {rows(networks).length > 0 && (
        <ul className="mb-5 divide-y divide-line rounded-lg border border-line px-3">
          {rows(networks).map((network) => (
            <li key={number(network.id)} className="spread py-2">
              <strong>{text(network.name)}</strong>
              <code>{text(network.subnet)}</code>
              <Badge tone="warning">{t('monitoring.captureUnverified')}</Badge>
            </li>
          ))}
        </ul>
      )}
      {rows(data.machines).length > 0 && (
        <div>
          {machines.controls}
          <Grid
            aria-label={t('monitoring.challengeMonitoringAgents')}
            sort={machines.sort}
            sortBy={machines.sortBy}
          >
            <GridHeader>
              {['vm', 'state', 'agent', 'last'].map((key) => (
                <GridColumn key={key} id={key} isRowHeader={key === 'vm'} allowsSorting>
                  {machines.columnLabel(key)}
                </GridColumn>
              ))}
            </GridHeader>
            <GridBody>
              {machines.items.map((machine) => {
                const state = text(machine.agent_status, 'unknown');
                const tone =
                  machine.vm_status !== 'running'
                    ? 'warning'
                    : state === 'active'
                      ? 'active'
                      : ['missing', 'disconnected', 'stale'].includes(state)
                        ? 'critical'
                        : 'warning';
                return (
                  <GridRow key={number(machine.machine_id)} id={number(machine.machine_id)}>
                    <GridCell>{number(machine.machine_id)}</GridCell>
                    <GridCell>{text(machine.vm_status)}</GridCell>
                    <GridCell>
                      <Badge tone={tone}>{state}</Badge>
                    </GridCell>
                    <GridCell>{timestamp(machine.last_keepalive)}</GridCell>
                  </GridRow>
                );
              })}
            </GridBody>
          </Grid>
        </div>
      )}
      {rows(data.sensors).length > 0 && (
        <>
          <h4>{t('monitoring.sharedPlatformSensors')}</h4>
          <div className="button-row">
            {rows(data.sensors).map((sensor) => (
              <span key={text(sensor.id)}>
                {text(sensor.label)}{' '}
                <Badge tone={healthTone(text(sensor.state))}>{text(sensor.state)}</Badge>
              </span>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
