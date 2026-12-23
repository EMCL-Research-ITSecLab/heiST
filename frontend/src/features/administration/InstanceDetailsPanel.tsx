import { Button } from '../../components/shadcn/primitives/button';
import { useI18n } from '../../lib/i18n.tsx';
import { Badge, Card, ResourceState } from '../../components/ui.tsx';
import { NetworkPreview } from '../../components/NetworkPreview.tsx';
import { timestamp, number, payload, row, rows, text, truth } from '../../lib/data.ts';
import { Link } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';
import { InstanceMonitoringPanel } from './InstanceMonitoringPanel.tsx';
import { ActivityPanel } from './ActivityPanel.tsx';
import { OperationHistoryPanel } from './OperationHistoryPanel.tsx';
import { managedActionLabels, type ActionSelection } from './InstanceActionDialog.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';

export function InstanceDetailsPanel({
  identifier,
  onClose,
  onAction,
}: {
  identifier: number;
  onClose: () => void;
  onAction: (action: ActionSelection) => void;
}) {
  const { t } = useI18n();
  const resource = useResource('/api/admin/instances/' + identifier, 30000),
    data = payload(resource.data);
  const machines = rows(data.machines),
    networks = rows(data.networks),
    connections = rows(data.connections);
  const machineTable = useTableView(machines, [
    { key: 'vm', label: t('monitoring.vm'), value: (item) => text(item.name) },
    { key: 'state', label: t('common.labels.state'), value: (item) => text(item.status) },
    {
      key: 'resources',
      label: t('common.labels.resources'),
      value: (item) => number(item.cores) * 1000 + number(item.ram_gb),
    },
  ]);
  const addresses = useTableView(connections, [
    { key: 'vm', label: t('monitoring.vm'), value: (item) => number(item.machine_id) },
    { key: 'network', label: t('authoring.network'), value: (item) => number(item.network_id) },
    { key: 'address', label: t('instances.address'), value: (item) => text(item.address) },
    { key: 'mac', label: t('instances.mac'), value: (item) => text(item.mac) },
  ]);
  const controlsAllowed = ['READY', 'ASSIGNED', 'ACTIVE'].includes(text(data.state));
  const operation = row(data.operation);
  return (
    <Card
      title={t('instances.details.title', { id: identifier })}
      action={
        <div className="button-row">
          <Button variant="outline" size="sm" className="secondary small" onClick={resource.reload}>
            {t('instances.refreshDetails')}
          </Button>
          <Button variant="outline" size="sm" className="secondary small" onClick={onClose}>
            {t('instances.closeDetails')}
          </Button>
        </div>
      }
    >
      <ResourceState {...resource}>
        <p>
          {text(data.name)} · <Badge>{text(data.state)}</Badge> ·{' '}
          {text(
            data.username,
            data.state === 'READY' && !data.pre_assigned_user_id ? 'Warm spare' : 'Unassigned',
          )}
        </p>
        <dl className="diagnostic-grid">
          <dt>{t('common.labels.exercise')}</dt>
          <dd>
            <Link href={'/manage-ctf?exercise=' + number(data.challenge_template_id)}>
              #{number(data.challenge_template_id)}
            </Link>
          </dd>
          <dt>{t('instances.subnet')}</dt>
          <dd>{text(data.subnet, 'Unavailable')}</dd>
          <dt>{t('instances.activated')}</dt>
          <dd>{timestamp(data.activated_at)}</dd>
          <dt>{t('instances.expires')}</dt>
          <dd>{timestamp(data.expires_at)}</dd>
        </dl>
        <h3>{t('instances.virtualMachines')}</h3>
        {machineTable.controls}
        <Grid
          aria-label={t('instances.instanceVirtualMachines')}
          sort={machineTable.sort}
          sortBy={machineTable.sortBy}
        >
          <GridHeader>
            {['vm', 'state', 'resources'].map((key) => (
              <GridColumn key={key} id={key} isRowHeader={key === 'vm'} allowsSorting>
                {machineTable.columnLabel(key)}
              </GridColumn>
            ))}
            <GridColumn id="actions">{t('common.labels.actions')}</GridColumn>
          </GridHeader>
          <GridBody>
            {machineTable.items.map((vm) => (
              <GridRow key={number(vm.id)} id={number(vm.id)}>
                <GridCell>
                  {text(vm.name)}{' '}
                  <small>
                    #{number(vm.id)} · {text(vm.ad_role)}
                  </small>
                </GridCell>
                <GridCell>
                  <Badge>{text(vm.status)}</Badge>
                </GridCell>
                <GridCell>
                  {number(vm.cores)}
                  {' ' + t('authoring.vcpu') + ' '}
                  {number(vm.ram_gb)}
                  {' ' + t('instances.gibRam')}
                </GridCell>
                <GridCell>
                  <div className="button-row">
                    {(['start', 'shutdown', 'reboot'] as const).map((kind) => (
                      <Button
                        key={kind}
                        variant="outline"
                        size="sm"
                        className="secondary small"
                        disabled={
                          !controlsAllowed ||
                          (kind === 'start' ? vm.status !== 'stopped' : vm.status !== 'running')
                        }
                        onClick={() =>
                          onAction({ instance: identifier, kind, machineId: number(vm.id) })
                        }
                      >
                        {t(managedActionLabels[kind])}
                      </Button>
                    ))}
                  </div>
                </GridCell>
              </GridRow>
            ))}
          </GridBody>
        </Grid>
        <div className="instance-network-preview">
          <NetworkPreview
            machines={machines.map((vm) => ({ key: String(vm.id), name: text(vm.name) }))}
            networks={networks.map((network) => ({
              key: String(network.id),
              name: text(network.name),
              accessible: truth(network.accessible),
              dmz: truth(network.is_dmz),
              machines: connections
                .filter((connection) => connection.network_id === network.id)
                .map((connection) => String(connection.machine_id)),
            }))}
          />
        </div>
        <details>
          <summary>{t('instances.networkAddresses')}</summary>
          {addresses.controls}
          <Grid
            aria-label={t('instances.networkAddresses')}
            sort={addresses.sort}
            sortBy={addresses.sortBy}
          >
            <GridHeader>
              {['vm', 'network', 'address', 'mac'].map((key) => (
                <GridColumn key={key} id={key} isRowHeader={key === 'vm'} allowsSorting>
                  {addresses.columnLabel(key)}
                </GridColumn>
              ))}
            </GridHeader>
            <GridBody>
              {addresses.items.map((connection, index) => (
                <GridRow key={index} id={index}>
                  <GridCell>{number(connection.machine_id)}</GridCell>
                  <GridCell>{number(connection.network_id)}</GridCell>
                  <GridCell>{text(connection.address)}</GridCell>
                  <GridCell>{text(connection.mac)}</GridCell>
                </GridRow>
              ))}
            </GridBody>
          </Grid>
        </details>
        <InstanceMonitoringPanel value={data.monitoring} networks={data.networks} />
        <ActivityPanel instanceId={identifier} />
        <h3>{t('instances.latestOperation')}</h3>
        {Boolean(operation.state) && (
          <section aria-label={t('instances.latestInstanceOperation')}>
            <dl className="diagnostic-grid">
              <dt>{t('common.labels.scope')}</dt>
              <dd>{text(operation.scope)}</dd>
              <dt>{t('instances.resource')}</dt>
              <dd>{number(operation.resource)}</dd>
              <dt>{t('common.labels.state')}</dt>
              <dd>{text(operation.state)}</dd>
              <dt>{t('common.labels.action')}</dt>
              <dd>{text(operation.action)}</dd>
            </dl>
          </section>
        )}
        <OperationHistoryPanel
          scope={data.user_id ? 'user' : 'instance'}
          identifier={data.user_id ? number(data.user_id) : identifier}
        />
      </ResourceState>
    </Card>
  );
}
