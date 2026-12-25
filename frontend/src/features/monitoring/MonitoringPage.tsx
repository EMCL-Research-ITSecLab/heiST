import { useState } from 'react';
import { WorkspaceBreadcrumbs, WorkspaceSections } from '../../components/WorkspaceNavigation';
import { Button } from '@/components/ui/button';
import { TableFilterSelect } from '../../components/TableFilters';
import { Badge, Card, PageTitle, ResourceState } from '../../components/ui';
import { payload, rows, text, timestamp } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import { Link, useRouter } from '../../lib/router';
import { useResource, useSession } from '../../lib/state';
import { PlatformStatusPanel } from '../administration/PlatformStatusPanel';
import { InspectionRows } from './InspectionRows';

type Stream = 'packets' | 'host-events';

export function MonitoringOverview() {
  const { t } = useI18n();
  const title = t('navigation.monitoring');
  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[{ href: '/operations', label: t('navigation.platformStatus') }]}
        current={title}
      />
      <PageTitle
        title={title}
        eyebrow=""
        action={
          <Button
            nativeButton={false}
            render={<Link role="link" href="/manage-instances" />}
            variant="outline"
          >
            {t('navigation.runningChallenges')}
          </Button>
        }
      />
      <WorkspaceSections
        links={[
          { href: '/monitoring', label: title },
          { href: '/monitoring/host-activity', label: t('inspection.liveHosts') },
        ]}
        current="/monitoring"
      />
      <PlatformStatusPanel />
    </>
  );
}

export function MonitoringPage({ subject, live }: { subject: string; live: boolean }) {
  const { t } = useI18n();
  const { user } = useSession();
  const { location } = useRouter();
  const query = new URLSearchParams(location.split('?')[1]);
  const section = query.get('view');
  const view: Stream = section === 'host-events' ? section : 'packets';
  const base = live ? '/manage-instances' : '/research-attempts';
  const subjectPath = base + '/' + subject;
  const pagePath = subjectPath + '/monitoring';
  const title = live ? t('inspection.liveTitle') : t('inspection.researchTitle');
  const links = [
    { href: pagePath + '?view=packets', label: t('inspection.packets') },
    { href: pagePath + '?view=host-events', label: t('inspection.recordedHosts') },
  ];
  if (live) links.push({ href: pagePath + '/host-activity', label: t('inspection.liveHosts') });
  const allowed = live ? user?.admin : user?.admin || user?.researchAccess;
  const path =
    (live ? '/api/admin/instances/' : '/api/research/attempts/') + subject + '/inspection';
  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[
          { href: base, label: t(live ? 'navigation.runningChallenges' : 'research.title') },
          {
            href: subjectPath,
            label: live
              ? t('instances.details.title', { id: subject })
              : t('research.recordingOverview', { attempt: subject }),
          },
        ]}
        current={title}
      />
      <PageTitle title={title} />
      {allowed ? (
        <>
          <WorkspaceSections links={links} current={pagePath + '?view=' + view} />
          <CaptureBrowser key={view} path={path} live={live} kind={view} />
        </>
      ) : (
        <Card>
          <p role="alert">{t('inspection.unavailable')}</p>
        </Card>
      )}
    </>
  );
}

function CaptureBrowser({ path, live, kind }: { path: string; live: boolean; kind: Stream }) {
  const { t } = useI18n();
  const [before, setBefore] = useState<string[]>([]);
  const [selected, setSelected] = useState('');
  const [watching, setWatching] = useState(live);
  const tailing = live && watching && before.length === 0;
  const params = new URLSearchParams({ kind });
  if (before.length) params.set('before', before.at(-1)!);
  const resource = useResource(path + '?' + params, tailing ? 10000 : 0);
  const data = payload(resource.data);
  const chunks = rows(data.chunks);
  const next = text(data.next_before);
  // A paused or manually selected chunk remains stable while reading.
  const current = chunks.find((chunk) => chunk.chunk_id === selected) ?? chunks[0];
  const key = text(current?.chunk_id);
  const controls = chunks.map((chunk): [string, string] => [
    text(chunk.chunk_id),
    t('inspection.chunkOption', {
      start: timestamp(chunk.started_at),
      source: text(chunk.source_id),
      records: text(chunk.records),
    }),
  ]);

  function move(page: string[]) {
    setBefore(page);
    setSelected('');
    if (page.length) setWatching(false);
  }

  return (
    <>
      <Card
        title={t(kind === 'packets' ? 'inspection.packetCaptures' : 'inspection.hostRecordings')}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {tailing && <Badge tone="active">{t('inspection.following')}</Badge>}
            {live && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  if (!tailing) {
                    move([]);
                    resource.reload();
                  } else {
                    setSelected(key);
                  }
                  setWatching(!tailing);
                }}
              >
                {t(tailing ? 'inspection.pause' : 'inspection.followLatest')}
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={resource.reload}>
              {t('common.actions.refresh')}
            </Button>
          </div>
        }
      >
        <p className="muted">
          {t(live ? 'inspection.liveCaptureHint' : 'inspection.archiveHint')}{' '}
          {kind === 'packets' && t('inspection.packetScope')}
        </p>
        <ResourceState {...resource} loading={resource.loading && !current}>
          {current ? (
            <div className="[&_[data-slot=native-select-wrapper]]:max-w-full">
              <TableFilterSelect
                label={t('inspection.chunk')}
                value={key}
                options={controls}
                className="max-w-[min(100%,36rem)]"
                onChange={(event) => {
                  setSelected(event.target.value);
                  setWatching(false);
                }}
              />
            </div>
          ) : (
            <p>{t('inspection.noChunks')}</p>
          )}
          {(before.length > 0 || next) && (
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={!before.length}
                onClick={() => move(before.slice(0, -1))}
              >
                {t('inspection.newerChunks')}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!next}
                onClick={() => move([...before, next])}
              >
                {t('inspection.olderChunks')}
              </Button>
            </div>
          )}
        </ResourceState>
      </Card>
      {!resource.error && key && (
        <InspectionRows
          key={key}
          endpoint={path + '/' + key}
          kind={kind}
          pause={() => {
            if (tailing) {
              setSelected(key);
              setWatching(false);
            }
          }}
        />
      )}
    </>
  );
}
