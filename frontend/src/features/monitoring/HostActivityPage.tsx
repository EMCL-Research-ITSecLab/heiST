import { useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, XAxis, YAxis } from 'recharts';
import { Button } from '@/components/ui/button';
import {
  ChartContainer,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
} from '@/components/ui/chart';
import { DataTable } from '../../components/DataTable';
import { WorkspaceBreadcrumbs, WorkspaceSections } from '../../components/WorkspaceNavigation';
import { Badge, Card, PageTitle, ResourceState, Stat } from '../../components/ui';
import { number, payload, row, rows, text, timestamp, truth } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import { useResource } from '../../lib/state';
import { useTableView } from '../../lib/useTableView';

export function HostActivityPage({ instanceId }: { instanceId?: string }) {
  const { t, language } = useI18n();
  const [following, setFollowing] = useState(true);
  const title = t('monitoring.commandAndProcessActivity');
  const monitoringPath = instanceId
    ? '/manage-instances/' + instanceId + '/monitoring'
    : '/monitoring';
  const pagePath = monitoringPath + '/host-activity';
  const path =
    '/api/admin/monitoring/activity' +
    (instanceId ? '?instance_id=' + encodeURIComponent(instanceId) : '');
  const resource = useResource(path, following ? 15000 : 0);
  const data = payload(resource.data);
  const counts = row(data.counts);
  const timeline = rows(data.timeline).map((sample) => ({
    at: Date.parse(text(sample.at)),
    commands: number(sample.commands),
    processes: number(sample.processes),
  }));
  const formatter = new Intl.NumberFormat(language);
  const clock = new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit' });
  const items = rows(data.events).map((event, index) => ({ event, index }));
  const table = useTableView(
    items,
    [
      {
        key: 'time',
        label: t('common.labels.time'),
        value: ({ event }) => text(event.timestamp),
        render: ({ event }) => <span className="tabular-nums">{timestamp(event.timestamp)}</span>,
      },
      { key: 'vm', label: t('monitoring.vm'), value: ({ event }) => number(event.machine_id) },
      {
        key: 'type',
        label: t('common.labels.type'),
        value: ({ event }) =>
          t(event.kind === 'command' ? 'monitoring.command' : 'monitoring.process'),
      },
      {
        key: 'event',
        label: t('monitoring.event'),
        value: ({ event }) =>
          [text(event.description), text(event.command)].filter(Boolean).join(' '),
        render: ({ event }) => (
          <div className="min-w-40 max-w-xl space-y-1 whitespace-normal [overflow-wrap:anywhere]">
            {text(event.description) && <p>{text(event.description)}</p>}
            {text(event.command) && <pre className="activity-command">{text(event.command)}</pre>}
            {truth(event.truncated) && <small>{t('monitoring.commandTextShortened')}</small>}
          </div>
        ),
      },
    ],
    '',
    { loadedRowsOnly: truth(data.has_more) },
  );
  const monitoring = t(instanceId ? 'inspection.liveTitle' : 'navigation.monitoring');
  const links = instanceId
    ? [
        { href: monitoringPath + '?view=packets', label: t('inspection.packets') },
        { href: monitoringPath + '?view=host-events', label: t('inspection.recordedHosts') },
      ]
    : [{ href: monitoringPath, label: monitoring }];

  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[
          ...(instanceId
            ? [
                { href: '/manage-instances', label: t('navigation.runningChallenges') },
                {
                  href: '/manage-instances/' + instanceId,
                  label: t('instances.details.title', { id: instanceId }),
                },
              ]
            : []),
          { href: monitoringPath, label: monitoring },
        ]}
        current={title}
      />
      <PageTitle title={title} />
      <WorkspaceSections
        links={[...links, { href: pagePath, label: t('inspection.liveHosts') }]}
        current={pagePath}
      />
      <Card
        title={t('monitoring.activityWindow')}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => setFollowing(!following)}>
              {t(following ? 'inspection.pause' : 'inspection.followLatest')}
            </Button>
            <Button size="sm" variant="outline" onClick={resource.reload}>
              {t('monitoring.refreshActivity')}
            </Button>
          </div>
        }
      >
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1">
          <Badge tone={following ? 'active' : ''}>
            {t(following ? 'monitoring.autoRefresh' : 'monitoring.activityPaused')}
          </Badge>
          {text(data.checked_at) && (
            <p className="muted text-sm tabular-nums">
              {t('monitoring.lastChecked', { time: timestamp(data.checked_at) })}
            </p>
          )}
        </div>
        <p className="muted">
          {t(instanceId ? 'monitoring.assignmentEventWindow' : 'monitoring.eventWindowCaveat')}
        </p>
        <ResourceState {...resource} loading={resource.loading && !data.status}>
          {data.status === 'ready' ? (
            <div className="mt-4 grid grid-cols-2 gap-3">
              <Stat
                label={t('monitoring.commandCounts')}
                value={formatter.format(number(counts.commands))}
              />
              <Stat
                label={t('monitoring.processCounts')}
                value={formatter.format(number(counts.processes))}
              />
            </div>
          ) : (
            <p role="status" className="mt-3">
              {t('monitoring.eventCollectionUnavailable')}
            </p>
          )}
        </ResourceState>
      </Card>
      {!resource.error && data.status === 'ready' && (
        <>
          {timeline.length > 0 && (
            <Card title={t('monitoring.activityByMinute')}>
              <ChartContainer
                config={{
                  commands: { label: t('monitoring.commandCounts'), color: 'var(--chart-1)' },
                  processes: { label: t('monitoring.processCounts'), color: 'var(--chart-2)' },
                }}
                className="h-52 w-full"
              >
                <LineChart accessibilityLayer data={timeline}>
                  <CartesianGrid vertical={false} />
                  <XAxis
                    dataKey="at"
                    type="number"
                    scale="time"
                    domain={['dataMin', 'dataMax']}
                    tickFormatter={(value: number) => clock.format(value)}
                    tickLine={false}
                    axisLine={false}
                    minTickGap={30}
                  />
                  <YAxis width={35} allowDecimals={false} />
                  <ChartTooltip
                    content={
                      <ChartTooltipContent
                        labelFormatter={(value) =>
                          typeof value === 'number' ? clock.format(value) : ''
                        }
                      />
                    }
                  />
                  <Legend content={<ChartLegendContent />} />
                  <Line
                    dataKey="commands"
                    stroke="var(--color-commands)"
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  <Line
                    dataKey="processes"
                    stroke="var(--color-processes)"
                    strokeWidth={2}
                    strokeDasharray="5 3"
                    isAnimationActive={false}
                  />
                </LineChart>
              </ChartContainer>
              <p className="muted mt-2 text-sm">{t('monitoring.activityOverlap')}</p>
            </Card>
          )}
          <Card
            title={t('monitoring.recentCommandAndProcessEvents')}
            className="[&_[data-slot=table-cell]]:align-top"
          >
            {items.length > 0 ? (
              <>
                {table.controls}
                <DataTable
                  label={t('monitoring.recentCommandAndProcessEvents')}
                  view={table}
                  rowId={({ index }) => String(index)}
                />
                {truth(data.has_more) && (
                  <p className="muted mt-3">{t('monitoring.activityRecentLimit')}</p>
                )}
              </>
            ) : (
              <p>{t('monitoring.emptyEventWindow')}</p>
            )}
          </Card>
        </>
      )}
    </>
  );
}
