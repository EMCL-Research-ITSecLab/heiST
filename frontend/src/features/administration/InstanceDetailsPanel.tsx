import { useState } from 'react';
import { WorkspaceBreadcrumbs, WorkspaceSections } from '../../components/WorkspaceNavigation';
import { Button } from '@/components/ui/button';
import { useI18n } from '../../lib/i18n.tsx';
import { Badge, Card, PageTitle, ResourceState } from '../../components/ui.tsx';
import { NetworkPreview } from '../../components/NetworkPreview.tsx';
import { timestamp, number, payload, row, rows, text, truth } from '../../lib/data.ts';
import { Link, useRouter } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';
import { InstanceMonitoringPanel } from './InstanceMonitoringPanel.tsx';
import { OperationHistoryPanel } from './OperationHistoryPanel.tsx';
import {
  InstanceActionDialog,
  managedActionLabels,
  type ActionSelection,
} from './InstanceActionDialog.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';

export function InstanceDetailsPage({ instance }: { instance: string }) {
  const { t } = useI18n();
  const identifier = number(instance);
  const { location } = useRouter();
  const base = '/manage-instances/' + instance;
  const query = new URLSearchParams(location.split('?')[1]);
  const view = query.get('view');
  const [pending, setPending] = useState<ActionSelection | null>(null);
  const [queued, setQueued] = useState('');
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
  const sections = [
    { href: base, label: t('navigation.overview') },
    { href: base + '?view=topology', label: t('workspace.topology') },
    { href: base + '?view=operations', label: t('workspace.operations') },
    { href: base + '/monitoring?view=packets', label: t('inspection.liveTitle') },
  ];
  const section =
    view === 'topology' ? sections[1] : view === 'operations' ? sections[2] : sections[0];
  const title = t('instances.details.title', { id: instance });
  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[{ href: '/manage-instances', label: t('navigation.runningChallenges') }]}
        current={title}
      />
      <PageTitle
        title={title}
        eyebrow={t('routing.administration')}
        description={text(data.name)}
        action={
          <Button variant="outline" onClick={resource.reload}>
            {t('instances.refreshDetails')}
          </Button>
        }
      />
      <WorkspaceSections links={sections} current={section.href} />
      {queued && (
        <p className="notice">
          {t('instances.operationQueued')} <Link href={queued}>{t('instances.viewProgress')}</Link>
        </p>
      )}
      <ResourceState {...resource}>
        {section === sections[0] && (
          <Card
            title={t('workspace.assignment')}
            action={
              Boolean(data.user_id) && (
                <div className="flex flex-wrap gap-2">
                  {(['release', 'rebuild'] as const).map((kind) => (
                    <Button
                      key={kind}
                      variant="outline"
                      size="sm"
                      onClick={() => setPending({ instance: identifier, kind })}
                    >
                      {t(managedActionLabels[kind])}
                    </Button>
                  ))}
                </div>
              )
            }
          >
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
          </Card>
        )}
        {section === sections[0] && (
          <Card title={t('instances.virtualMachines')}>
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
                              setPending({ instance: identifier, kind, machineId: number(vm.id) })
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
          </Card>
        )}
        {section === sections[1] && (
          <>
            <Card title={t('workspace.topology')}>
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
            </Card>
            <Card title={t('instances.networkAddresses')}>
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
            </Card>
            <Card title={t('workspace.sensorCoverage')}>
              <InstanceMonitoringPanel value={data.monitoring} networks={data.networks} />
            </Card>
          </>
        )}
        {section === sections[2] && (
          <>
            <Card title={t('instances.latestOperation')}>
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
            </Card>
            <OperationHistoryPanel
              scope={data.user_id ? 'user' : 'instance'}
              identifier={data.user_id ? number(data.user_id) : identifier}
            />
          </>
        )}
      </ResourceState>
      {pending && (
        <InstanceActionDialog
          selection={pending}
          onClose={() => setPending(null)}
          onComplete={(result) => {
            const job = payload(result);
            setQueued(
              '/operations?tab=jobs&scope=' + text(job.scope) + '&resource=' + number(job.resource),
            );
            setPending(null);
            resource.reload();
          }}
        />
      )}
    </>
  );
}
