import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../../components/shadcn/primitives/table';
import { Button } from '../../components/shadcn/primitives/button';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import { Badge, ResourceState } from '../../components/ui.tsx';
import { number, payload, row, rows, text, truth } from '../../lib/data.ts';
import { useResource } from '../../lib/state.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';

export function ActivityPanel({ instanceId }: { instanceId?: number }) {
  const { t } = useI18n();
  const [visible, setVisible] = useState(false);
  return (
    <section aria-label={t('monitoring.commandAndProcessActivity')}>
      <h3>{t('monitoring.commandAndProcessActivity')}</h3>
      <p className="muted">
        {instanceId === undefined
          ? t('monitoring.eventWindowCaveat')
          : t('monitoring.assignmentEventWindow')}
      </p>
      <Button variant="outline" className="secondary" onClick={() => setVisible(!visible)}>
        {visible ? t('common.hideActivity') : t('common.loadActivity')}
      </Button>
      {visible && <ActivityResults key={instanceId ?? 'all'} instanceId={instanceId} />}
    </section>
  );
}

function ActivityResults({ instanceId }: { instanceId?: number }) {
  const { t } = useI18n();
  const resource = useResource(
    '/api/admin/monitoring/activity' +
      (instanceId === undefined ? '' : '?instance_id=' + instanceId),
  );
  const data = payload(resource.data),
    counts = row(data.counts);
  const timeline = rows(data.timeline);
  const timelineMaximum = Math.max(
    1,
    ...timeline.flatMap((sample) => [number(sample.commands), number(sample.processes)]),
  );
  const events = useTableView(
    rows(data.events),
    [
      { key: 'time', label: t('common.labels.time'), value: (item) => text(item.timestamp) },
      { key: 'vm', label: t('monitoring.vm'), value: (item) => number(item.machine_id) },
      { key: 'type', label: t('common.labels.type'), value: (item) => text(item.kind) },
      {
        key: 'event',
        label: t('monitoring.event'),
        value: (item) => text(item.description) + ' ' + text(item.command),
      },
    ],
    '',
    { loadedRowsOnly: truth(data.has_more) },
  );
  return (
    <ResourceState {...resource}>
      <p>
        {t('monitoring.eventSearch') + ' '}
        <Badge tone={data.status === 'ready' ? 'active' : 'warning'}>
          {text(data.status, 'unknown')}
        </Badge>
      </p>
      {data.status === 'ready' ? (
        <>
          <p>
            {number(counts.commands)}
            {' ' + t('monitoring.commandEvents') + ' '}
            {number(counts.processes)}
            {' ' + t('monitoring.processEventsAnEventCanBelongToBothGroups')}
          </p>
          {timeline.length > 0 && (
            <div>
              <Table>
                <TableCaption className="py-2 text-left font-semibold">
                  {t('monitoring.activityByMinute')}
                </TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">{t('common.labels.time')}</TableHead>
                    <TableHead scope="col">{t('monitoring.commandCounts')}</TableHead>
                    <TableHead scope="col">{t('monitoring.processCounts')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {timeline.map((sample) => (
                    <TableRow key={text(sample.at)}>
                      <TableHead scope="row">{text(sample.at).slice(11, 16)} UTC</TableHead>
                      {(['commands', 'processes'] as const).map((kind) => (
                        <TableCell key={kind}>
                          <span>{number(sample[kind])}</span>
                          <span className="mt-1 block h-1 rounded bg-line" aria-hidden="true">
                            <span
                              className="block h-full rounded bg-accent"
                              style={{
                                width: `${(100 * number(sample[kind])) / timelineMaximum}%`,
                              }}
                            />
                          </span>
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          {rows(data.events).length ? (
            <div>
              {events.controls}
              <Grid
                aria-label={t('monitoring.recentCommandAndProcessEvents')}
                sort={events.sort}
                sortBy={events.sortBy}
              >
                <GridHeader>
                  {['time', 'vm', 'type', 'event'].map((key) => (
                    <GridColumn key={key} id={key} isRowHeader={key === 'time'} allowsSorting>
                      {events.columnLabel(key)}
                    </GridColumn>
                  ))}
                </GridHeader>
                <GridBody>
                  {events.items.map((event, index) => (
                    <GridRow key={index} id={index}>
                      <GridCell>{text(event.timestamp)}</GridCell>
                      <GridCell>{number(event.machine_id)}</GridCell>
                      <GridCell>{text(event.kind)}</GridCell>
                      <GridCell>
                        <p>{text(event.description)}</p>
                        <pre className="activity-command">
                          {text(event.command, 'Command text not supplied')}
                        </pre>
                        {truth(event.truncated) && (
                          <small>{t('monitoring.commandTextShortened')}</small>
                        )}
                      </GridCell>
                    </GridRow>
                  ))}
                </GridBody>
              </Grid>
            </div>
          ) : (
            <p>{t('monitoring.emptyEventWindow')}</p>
          )}
          {truth(data.has_more) && <p>{t('monitoring.eventLimitHint')}</p>}
        </>
      ) : (
        <p>{t('monitoring.eventCollectionUnavailable')}</p>
      )}
      <Button variant="outline" size="sm" className="secondary small" onClick={resource.reload}>
        {t('monitoring.refreshActivity')}
      </Button>
    </ResourceState>
  );
}
