import { TablePagination } from '../../components/TablePagination';
import { useEffect, useRef, useState } from 'react';
import { TableFilterInput, TableFilterSelect } from '../../components/TableFilters';
import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts';
import { DataTable } from '../../components/DataTable';
import { Button } from '@/components/ui/button';
import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart';
import { Card, ResourceState } from '../../components/ui';
import { number, payload, rows, text, timestamp, type Row } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import type { MessageKey } from '../../lib/messages/en';
import { useResource } from '../../lib/state';
import { useTableView } from '../../lib/useTableView';

export function InspectionRows({
  endpoint,
  kind,
  pause,
}: {
  endpoint: string;
  kind: 'packets' | 'host-events';
  pause: () => void;
}) {
  const { t } = useI18n();
  const [offsets, setOffsets] = useState([0]);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const offset = offsets.at(-1)!;
  const params = new URLSearchParams({ offset: String(offset), ...filters });
  const resource = useResource(endpoint + '?' + params);
  const data = payload(resource.data);
  const protocols = ['arp', 'icmp', 'icmpv6', 'dns', 'http', 'tls', 'tcp', 'udp', 'ipv6'];
  return (
    <>
      {kind === 'packets' && (
        <Card title={t('inspection.captureFilters')}>
          <form
            className="filter-bar"
            onFocus={pause}
            onSubmit={(event) => {
              event.preventDefault();
              const values = new FormData(event.currentTarget);
              const next = Object.fromEntries(
                [...values]
                  .map(([key, value]) => [key, String(value).trim()])
                  .filter(([, value]) => value),
              );
              pause();
              setOffsets([0]);
              setFilters(next);
            }}
          >
            <TableFilterSelect
              label={t('inspection.protocol')}
              name="protocol"
              options={[
                ['', t('inspection.anyProtocol')],
                ...protocols.map((protocol): [string, string] => [
                  protocol,
                  protocol.toUpperCase(),
                ]),
              ]}
            />
            <TableFilterInput label={t('inspection.address')} name="address" maxLength={45} />
            <TableFilterInput
              label={t('inspection.port')}
              name="port"
              type="number"
              min={0}
              max={65535}
            />
            <Button type="submit">{t('research.filter')}</Button>
          </form>
        </Card>
      )}
      <ResourceState {...resource}>
        <RecordTable
          key={offset}
          items={rows(data.rows)}
          packets={kind === 'packets'}
          pause={pause}
        />
        {(offsets.length > 1 || data.next_offset != null) && (
          <TablePagination
            onPrevious={
              offsets.length > 1
                ? () => {
                    pause();
                    setOffsets(offsets.slice(0, -1));
                  }
                : undefined
            }
            onNext={
              data.next_offset != null
                ? () => {
                    pause();
                    setOffsets([...offsets, number(data.next_offset)]);
                  }
                : undefined
            }
          />
        )}
      </ResourceState>
    </>
  );
}

function address(item: Row, field: 'source' | 'destination') {
  const host = text(item[field]);
  const port = text(item[field + '_port']);
  if (!host) return '—';
  if (!port) return host;
  return (host.includes(':') ? '[' + host + ']' : host) + ':' + port;
}

function RecordTable({
  items,
  packets,
  pause,
}: {
  items: Row[];
  packets: boolean;
  pause: () => void;
}) {
  const { t } = useI18n();
  const [selected, select] = useState<Row | null>(null);
  const label = t(packets ? 'inspection.packetRows' : 'inspection.eventRows');
  const table = useTableView(
    items,
    [
      {
        key: 'number',
        label: t('inspection.recordNumber'),
        value: (item) => number(item.number),
        render: (item) => (
          <Button
            variant="link"
            size="sm"
            onClick={() => {
              pause();
              select(item);
            }}
            aria-label={t('inspection.inspectRow', { number: text(item.number) })}
          >
            {text(item.number)}
          </Button>
        ),
      },
      {
        key: 'at',
        label: t('common.labels.time'),
        value: (item) => text(item.at),
        render: (item) => timestamp(item.at),
      },
      ...(packets
        ? [
            {
              key: 'source',
              label: t('inspection.source'),
              value: (item: Row) => address(item, 'source'),
            },
            {
              key: 'destination',
              label: t('inspection.destination'),
              value: (item: Row) => address(item, 'destination'),
            },
            {
              key: 'protocol',
              label: t('inspection.protocol'),
              value: (item: Row) => text(item.protocol, '—'),
            },
            {
              key: 'bytes',
              label: t('inspection.bytes'),
              value: (item: Row) => number(item.bytes),
            },
          ]
        : [
            { key: 'kind', label: t('common.labels.type'), value: (item: Row) => text(item.kind) },
            {
              key: 'event',
              label: t('monitoring.event'),
              value: (item: Row) => [text(item.summary), text(item.command)].join(' '),
              render: (item: Row) => (
                <span className="block max-w-96 truncate">{text(item.summary)}</span>
              ),
            },
          ]),
    ],
    '',
    { loadedRowsOnly: true },
  );
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="min-w-0 xl:col-start-1 xl:row-start-1">
        <Card title={label}>
          <div onFocus={pause}>
            {table.controls}
            <DataTable label={label} view={table} rowId={(item) => text(item.number)} />
          </div>
        </Card>
      </div>
      {(selected || items.length > 0) && (
        <div
          className={
            selected
              ? 'order-first min-w-0 xl:col-start-2 xl:row-start-1'
              : 'min-w-0 xl:col-start-2 xl:row-start-1'
          }
        >
          {selected ? (
            <Details item={selected} packets={packets} close={() => select(null)} />
          ) : (
            <RecordChart items={table.items} packets={packets} />
          )}
        </div>
      )}
    </div>
  );
}

function RecordChart({ items, packets }: { items: Row[]; packets: boolean }) {
  const { t, language } = useI18n();
  const [timeline, showTimeline] = useState(false);
  const seconds = new Map<number, number>();
  const counts = new Map<string, number>();
  for (const item of items) {
    const key = text(packets ? item.protocol : item.kind) || t('common.unknown');
    counts.set(key, (counts.get(key) ?? 0) + 1);
    const second = Math.floor(Date.parse(text(item.at)) / 1000);
    if (Number.isFinite(second)) seconds.set(second, (seconds.get(second) ?? 0) + 1);
  }
  const chartData = [...counts]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([name, count]) => ({ name, count }));
  const format = new Intl.DateTimeFormat(language, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const series = [...seconds]
    .sort((a, b) => a[0] - b[0])
    .map(([time, count]) => ({ time: time * 1000, count }));
  const title = t(
    timeline
      ? 'inspection.visibleTimeline'
      : packets
        ? 'inspection.visibleProtocols'
        : 'inspection.visibleEventTypes',
  );
  return (
    chartData.length > 0 && (
      <Card
        title={title}
        action={
          <Button
            size="sm"
            variant="outline"
            aria-pressed={timeline}
            disabled={!series.length}
            onClick={() => showTimeline(!timeline)}
          >
            {t('inspection.timeline')}
          </Button>
        }
      >
        <ChartContainer
          config={{ count: { label: t('research.records'), color: 'var(--blue)' } }}
          className="h-52 w-full"
        >
          {timeline ? (
            <LineChart accessibilityLayer data={series}>
              <CartesianGrid vertical={false} />
              <XAxis
                type="number"
                scale="time"
                dataKey="time"
                domain={['dataMin', 'dataMax']}
                tickLine={false}
                tickFormatter={(value: number) => format.format(value)}
              />
              <YAxis allowDecimals={false} width={34} />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(value) =>
                      typeof value === 'number' ? format.format(value) : ''
                    }
                  />
                }
              />
              <Line
                dataKey="count"
                stroke="var(--color-count)"
                strokeWidth={2}
                isAnimationActive={false}
              />
            </LineChart>
          ) : (
            <BarChart accessibilityLayer data={chartData}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="name" tickLine={false} />
              <YAxis allowDecimals={false} width={34} />
              <ChartTooltip content={<ChartTooltipContent />} />
              <Bar
                dataKey="count"
                fill="var(--color-count)"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            </BarChart>
          )}
        </ChartContainer>
      </Card>
    )
  );
}

function Details({ item, packets, close }: { item: Row; packets: boolean; close: () => void }) {
  const { t } = useI18n();
  const fields: [MessageKey, string][] = packets
    ? [
        ['common.labels.time', timestamp(item.at)],
        ['inspection.source', address(item, 'source')],
        ['inspection.destination', address(item, 'destination')],
        ['inspection.layers', text(item.layers)],
        ['inspection.bytes', text(item.bytes)],
        ['inspection.interface', text(item.interface)],
        ['inspection.flags', text(item.flags)],
        ['inspection.transportStream', text(item.stream)],
        ['inspection.hopLimit', text(item.hop_limit)],
        ['inspection.epoch', text(item.epoch)],
        ['inspection.dnsName', text(item.dns_name)],
        ['inspection.tlsName', text(item.tls_name)],
      ]
    : [
        ['common.labels.time', timestamp(item.at)],
        ['common.labels.type', text(item.kind)],
        ['monitoring.event', text(item.summary)],
        ['inspection.command', text(item.command)],
      ];
  const region = useRef<HTMLElement>(null);
  const title = t('inspection.inspectRow', { number: text(item.number) });
  useEffect(() => region.current?.focus(), [item]);
  return (
    <section ref={region} tabIndex={-1} aria-label={title}>
      <Card
        title={title}
        action={
          <Button variant="outline" size="sm" onClick={close}>
            {t('common.actions.close')}
          </Button>
        }
      >
        <dl className="diagnostic-grid">
          {fields.map(
            ([label, value]) =>
              value && (
                <div key={label} className="contents">
                  <dt>{t(label)}</dt>
                  <dd className="min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{value}</dd>
                </div>
              ),
          )}
        </dl>
      </Card>
    </section>
  );
}
