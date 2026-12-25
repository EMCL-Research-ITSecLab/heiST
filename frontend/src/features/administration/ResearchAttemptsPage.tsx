import { DataTable } from '../../components/DataTable';
import { useTableView } from '../../lib/useTableView';
import { Switch } from '@/components/ui/switch';
import { TablePagination } from '../../components/TablePagination';
import { TableFilterInput, TableFilterSelect } from '../../components/TableFilters';
import { useState } from 'react';
import { WorkspaceBreadcrumbs } from '../../components/WorkspaceNavigation';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  Badge,
  Card,
  Confirm,
  Field,
  Notice,
  PageTitle,
  Pager,
  ResourceState,
  Select,
} from '../../components/ui.tsx';
import { request } from '../../lib/api.ts';
import { date, number, payload, rows, text, timestamp, truth } from '../../lib/data.ts';
import { Link } from '../../lib/router';
import { useI18n } from '../../lib/i18n.tsx';
import { useAction, useResource, useSession } from '../../lib/state.tsx';

export function ResearchAttempts() {
  const { t } = useI18n();
  const { user } = useSession();
  return (
    <>
      <PageTitle
        title={t('research.title')}
        description={t('research.description')}
        action={
          user?.admin && (
            <Button
              nativeButton={false}
              render={<Link href="/settings/research" role="link" />}
              variant="outline"
            >
              {t('workspace.researchSettings')}
            </Button>
          )
        }
      />
      {user?.researchAccess ? <Catalog /> : <p role="alert">{t('research.accessRequired')}</p>}
    </>
  );
}

function Catalog() {
  const { t } = useI18n();
  const [query, setQuery] = useState({ q: '', state: 'all' });
  const [cursors, setCursors] = useState<string[]>([]);
  const [deleting, setDeleting] = useState('');
  const deletion = useAction();
  const params = new URLSearchParams(query);
  if (cursors.length) params.set('before', cursors.at(-1)!);
  const resource = useResource('/api/research/attempts?' + params);
  const data = payload(resource.data);
  const items = rows(data.attempts);
  const next = text(data.next_before);
  const recordingLabels = {
    available: 'research.recordingAvailable',
    pending: 'research.deletionPending',
    deleted: 'research.recordingDeleted',
    unavailable: 'research.recordingUnavailable',
  } as const;
  return (
    <Card>
      <form
        className="filter-bar"
        onSubmit={(event) => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          setCursors([]);
          setQuery({ q: String(values.get('q')), state: String(values.get('state')) });
        }}
      >
        <TableFilterInput label={t('research.search')} name="q" maxLength={100} />
        <TableFilterSelect
          label={t('research.state')}
          name="state"
          options={[
            ['all', t('research.all')],
            ['running', t('research.running')],
            ['ended', t('research.ended')],
          ]}
        />
        <Button type="submit">{t('research.filter')}</Button>
        <Button type="button" variant="outline" onClick={resource.reload}>
          {t('research.refresh')}
        </Button>
      </form>
      <ResourceState {...resource}>
        {items.length ? (
          <Table aria-label={t('research.title')}>
            <TableHeader>
              <TableRow>
                <TableHead>{t('research.attempt')}</TableHead>
                <TableHead>{t('research.exercise')}</TableHead>
                <TableHead>{t('research.started')}</TableHead>
                <TableHead>{t('research.ended')}</TableHead>
                <TableHead>{t('research.state')}</TableHead>
                <TableHead>{t('research.recording')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item) => (
                <TableRow key={text(item.attempt_id)}>
                  <TableCell>#{text(item.attempt_id)}</TableCell>
                  <TableCell>{text(item.exercise_name)}</TableCell>
                  <TableCell>{date(item.started_at)}</TableCell>
                  <TableCell>{item.ended_at ? date(item.ended_at) : '—'}</TableCell>
                  <TableCell>
                    <Badge>{t(item.ended_at ? 'research.ended' : 'research.running')}</Badge>
                  </TableCell>
                  <TableCell>
                    <Badge>
                      {t(
                        recordingLabels[text(item.recording) as keyof typeof recordingLabels] ??
                          recordingLabels.unavailable,
                      )}
                    </Badge>
                    <Button
                      nativeButton={false}
                      render={
                        <Link href={'/research-attempts/' + text(item.attempt_id)} role="link" />
                      }
                      variant="outline"
                      size="sm"
                      className="ml-2"
                    >
                      {t('research.inspect')}
                    </Button>
                    {truth(item.may_delete) && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="ml-2"
                        onClick={() => {
                          deletion.clear();
                          setDeleting(text(item.attempt_id));
                        }}
                      >
                        {t('research.deleteRecording')}
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <p>{t('research.empty')}</p>
        )}
        <TablePagination
          onPrevious={cursors.length ? () => setCursors(cursors.slice(0, -1)) : undefined}
          onNext={next ? () => setCursors([...cursors, next]) : undefined}
        />
      </ResourceState>
      {deleting && (
        <Confirm
          title={t('research.deleteRecording')}
          confirm={t('research.queueDeletion')}
          busy={deletion.busy}
          onClose={() => setDeleting('')}
          onConfirm={() =>
            void deletion.run(
              () =>
                request('/api/research/attempts/' + deleting + '/recording', {
                  method: 'DELETE',
                  body: { confirm_attempt: deleting },
                }),
              () => {
                setDeleting('');
                resource.reload();
              },
            )
          }
        >
          <p>{t('research.deleteConfirmation', { attempt: deleting })}</p>
          <Notice error={deletion.error} />
        </Confirm>
      )}
    </Card>
  );
}

export function ResearchAttemptPage({ attempt }: { attempt: string }) {
  const { user } = useSession();
  const { t } = useI18n();
  const title = t('research.recordingOverview', { attempt });
  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[{ href: '/research-attempts', label: t('research.title') }]}
        current={title}
      />
      {user?.researchAccess || user?.admin ? (
        <RecordingOverview attempt={attempt} title={title} />
      ) : (
        <>
          <PageTitle title={title} />
          <p role="alert">{t('research.accessRequired')}</p>
        </>
      )}
    </>
  );
}

function RecordingOverview({ attempt, title }: { attempt: string; title: string }) {
  const { t } = useI18n();
  const resource = useResource('/api/research/attempts/' + attempt + '/recording');
  const data = payload(resource.data);
  const streams = rows(data.streams);
  const status = {
    unbound: 'research.coverageUnbound',
    restricted: 'research.coverageRestricted',
    no_sources: 'research.coverageNoSources',
    measured: 'research.coverageMeasured',
    pending: 'research.deletionPending',
    deleted: 'research.recordingDeleted',
  } as const;
  const message = status[text(data.coverage) as keyof typeof status];
  return (
    <>
      <PageTitle
        title={title}
        action={
          truth(data.may_inspect) && (
            <Button
              nativeButton={false}
              render={
                <Link
                  href={'/research-attempts/' + attempt + '/monitoring?view=packets'}
                  role="link"
                />
              }
            >
              {t('inspection.openMonitoring')}
            </Button>
          )
        }
      />
      <Card>
        <ResourceState {...resource}>
          {message && <p>{t(message)}</p>}
          {data.coverage === 'measured' && (
            <Table aria-label={t('research.streams')}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('research.streams')}</TableHead>
                  <TableHead className="text-right">{t('research.sources')}</TableHead>
                  <TableHead className="text-right">{t('research.chunks')}</TableHead>
                  <TableHead className="text-right">{t('research.records')}</TableHead>
                  <TableHead className="text-right">{t('research.dropped')}</TableHead>
                  <TableHead>{t('research.firstReceived')}</TableHead>
                  <TableHead>{t('research.lastReceived')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {streams.map((stream) => (
                  <TableRow key={text(stream.kind)}>
                    <TableCell>
                      {t(stream.kind === 'packets' ? 'research.packets' : 'research.hostEvents')}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {text(stream.reporting_sources)} / {text(stream.expected_sources)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{text(stream.chunks)}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {text(stream.records)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {text(stream.dropped, '—')}
                    </TableCell>
                    <TableCell className="tabular-nums">{timestamp(stream.first_at)}</TableCell>
                    <TableCell className="tabular-nums">{timestamp(stream.last_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </ResourceState>
      </Card>
      {!resource.loading && !resource.error && (
        <RecordingExport
          attempt={attempt}
          allowed={truth(data.may_export)}
          configured={truth(data.export_configured) || truth(data.may_export)}
        />
      )}
    </>
  );
}

function RecordingExport({
  attempt,
  allowed,
  configured,
}: {
  attempt: string;
  allowed: boolean;
  configured: boolean;
}) {
  const { t } = useI18n();
  const [status, setStatus] = useState<'idle' | 'checking' | 'started' | 'denied' | 'failed'>(
    'idle',
  );

  async function download() {
    const path = '/api/research/attempts/' + attempt + '/export';
    setStatus('checking');
    try {
      const response = await fetch(path, {
        method: 'HEAD',
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (response.status === 401) {
        window.dispatchEvent(new Event('heist:session-expired'));
      }
      if ([401, 403, 404].includes(response.status)) {
        setStatus('denied');
        return;
      }
      if (response.status !== 204) throw new Error('Export unavailable');
      const link = document.createElement('a');
      link.href = path;
      document.body.append(link);
      link.click();
      link.remove();
      setStatus('started');
    } catch {
      setStatus('failed');
    }
  }

  return (
    <Card title={t('research.datasetExport')}>
      {!allowed ? (
        <p className="muted">
          {t(configured ? 'research.exportEligibility' : 'research.exportNotConfigured')}
        </p>
      ) : (
        <>
          <Button type="button" disabled={status === 'checking'} onClick={() => void download()}>
            {t(status === 'checking' ? 'research.exportChecking' : 'research.download')}
          </Button>
          {status === 'started' && (
            <p role="status" className="muted mt-2">
              {t('research.exportStarted')}
            </p>
          )}
          {status === 'failed' && (
            <p role="alert" className="mt-2">
              {t('research.exportUnavailable')}
            </p>
          )}
          {status === 'denied' && (
            <p role="alert" className="mt-2">
              {t('research.exportEligibility')}
            </p>
          )}
        </>
      )}
    </Card>
  );
}

export function CollectionEditor() {
  const { t } = useI18n();
  const endpoint = '/api/admin/research/collection';
  const resource = useResource(endpoint);
  const action = useAction();
  const data = payload(resource.data);
  const streams = rows(data.streams);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card title={t('research.collection')}>
        <ResourceState {...resource}>
          <div className="divide-y divide-border">
            {streams.map((stream) => {
              const kind = text(stream.kind);
              const packets = kind === 'packets';
              const name = t(packets ? 'research.packets' : 'research.hostEvents');
              const enabled = truth(stream.enabled);
              return (
                <div
                  key={kind}
                  className="flex min-w-0 items-start justify-between gap-4 py-4 first:pt-0 last:pb-0"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="m-0 text-sm font-medium">{name}</h3>
                      <Badge tone={enabled ? 'active' : ''}>
                        {t(enabled ? 'research.collectionAllowed' : 'research.collectionPaused')}
                      </Badge>
                    </div>
                    <p className="mb-0 mt-1 text-sm text-muted-foreground">
                      {t(packets ? 'research.packetCollectionHint' : 'research.hostCollectionHint')}
                    </p>
                    {Boolean(stream.changed_at) && (
                      <p className="mb-0 mt-1 text-xs text-muted-foreground">
                        {t('research.policyChanged', { time: timestamp(stream.changed_at) })}
                      </p>
                    )}
                  </div>
                  <Switch
                    aria-label={name}
                    checked={enabled}
                    disabled={action.busy}
                    onCheckedChange={(checked) =>
                      void action.run(
                        () =>
                          request(endpoint, {
                            method: 'PUT',
                            body: { kind, enabled: checked, revision: number(stream.revision) },
                          }),
                        resource.reload,
                      )
                    }
                  />
                </div>
              );
            })}
          </div>
        </ResourceState>
        <Notice error={action.error} />
        {action.error && (
          <Button variant="outline" size="sm" onClick={resource.reload}>
            {t('research.refresh')}
          </Button>
        )}
      </Card>
      <Card title={t('research.archiveServices')}>
        <p className="text-sm text-muted-foreground">{t('research.collectionPolicyHint')}</p>
        <ResourceState {...resource}>
          <dl className="flex flex-col gap-3 text-sm">
            <div className="flex items-center justify-between gap-2">
              <dt>{t('inspection.openMonitoring')}</dt>
              <dd>
                <Badge>
                  {t(data.inspection_configured ? 'research.configured' : 'research.unconfigured')}
                </Badge>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt>{t('research.datasetExport')}</dt>
              <dd>
                <Badge>
                  {t(data.export_configured ? 'research.configured' : 'research.unconfigured')}
                </Badge>
              </dd>
            </div>
          </dl>
        </ResourceState>
        <Button
          variant="outline"
          size="sm"
          nativeButton={false}
          render={<Link role="link" href="/operations?tab=data" />}
        >
          {t('overview.trainingDataGovernance')}
        </Button>
      </Card>
    </div>
  );
}

export function RetentionEditor() {
  const { t } = useI18n();
  const resource = useResource('/api/admin/research/retention');
  const data = payload(resource.data);
  const previewAction = useAction();
  const applyAction = useAction();
  const [preview, setPreview] = useState<{
    days: number | null;
    affected: number;
    sample: string[];
    fingerprint: string;
  } | null>(null);
  const current = data.days == null ? '' : text(data.days);
  return (
    <Card title={t('research.retention')}>
      <ResourceState {...resource}>
        <p>
          {current ? t('research.currentDays', { days: current }) : t('research.keepIndefinite')}
        </p>
        <form
          key={current}
          onSubmit={(event) => {
            event.preventDefault();
            applyAction.clear();
            const value = new FormData(event.currentTarget).get('days');
            const days = value === '' ? null : Number(value);
            void previewAction.run(
              () =>
                request('/api/admin/research/retention/preview', {
                  method: 'POST',
                  body: { days },
                }),
              (response) => {
                const details = payload(response);
                setPreview({
                  days,
                  affected: number(details.affected),
                  fingerprint: text(details.fingerprint),
                  sample: Array.isArray(details.sample)
                    ? details.sample.map((item) => text(item))
                    : [],
                });
              },
            );
          }}
        >
          <Field
            label={t('research.retentionDays')}
            name="days"
            type="number"
            min={1}
            max={36500}
            defaultValue={current}
          />
          <Button type="submit" variant="outline" disabled={previewAction.busy}>
            {t('research.previewRetention')}
          </Button>
          <Notice error={previewAction.error} message={applyAction.message} />
        </form>
      </ResourceState>
      {preview && (
        <Confirm
          title={t('research.reviewRetention')}
          confirm={t('research.apply')}
          busy={applyAction.busy}
          onClose={() => setPreview(null)}
          onConfirm={() =>
            void applyAction.run(
              () =>
                request('/api/admin/research/retention', {
                  method: 'PUT',
                  body: { days: preview.days, fingerprint: preview.fingerprint },
                }),
              () => {
                setPreview(null);
                resource.reload();
              },
            )
          }
        >
          <p>
            {preview.days === null
              ? t('research.keepIndefinite')
              : t('research.currentDays', { days: String(preview.days) })}
          </p>
          <p>{t('research.expiryPreview', { count: String(preview.affected) })}</p>
          {preview.sample.length > 0 && (
            <p>{preview.sample.map((attempt) => '#' + attempt).join(', ')}</p>
          )}
          <Notice error={applyAction.error} />
        </Confirm>
      )}
    </Card>
  );
}

export function GrantEditor() {
  const { t } = useI18n();
  const action = useAction();
  const [page, setPage] = useState(1);
  const resource = useResource('/api/admin/research/grants?page=' + page);
  const data = payload(resource.data);
  const grants = rows(data.grants);
  const permissions = {
    viewer: t('research.viewer'),
    training_operator: t('research.trainingOperator'),
    delete_recording: t('research.deletePermission'),
  };

  const table = useTableView(
    grants,
    [
      {
        key: 'user',
        label: t('research.userId'),
        value: (grant) => `${text(grant.username)} #${text(grant.user_id)}`,
      },
      {
        key: 'exercise',
        label: t('research.exercise'),
        value: (grant) => `${text(grant.exercise_name)} #${text(grant.exercise_id)}`,
      },
      {
        key: 'permission',
        label: t('research.permission'),
        value: (grant) => permissions[text(grant.permission) as keyof typeof permissions],
      },
    ],
    '',
    { loadedRowsOnly: page > 1 || truth(data.has_next) },
  );
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card title={t('research.currentGrants')}>
        <ResourceState {...resource}>
          {grants.length ? (
            <>
              {table.controls}
              <DataTable
                label={t('research.currentGrants')}
                view={table}
                rowId={(grant) =>
                  `${text(grant.user_id)}:${text(grant.exercise_id)}:${text(grant.permission)}`
                }
              />
            </>
          ) : (
            <p>{t('research.noGrants')}</p>
          )}
          {(page > 1 || truth(data.has_next)) && (
            <Pager page={page} hasNext={truth(data.has_next)} onPage={setPage} />
          )}
        </ResourceState>
      </Card>
      <Card title={t('research.manageAccess')}>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            void action.run(
              () =>
                request('/api/admin/research/grants', {
                  method: 'POST',
                  body: {
                    user_id: String(data.get('user_id')),
                    exercise_id: String(data.get('exercise_id')),
                    permission: String(data.get('permission')),
                    enabled: data.get('action') === 'grant',
                  },
                }),
              resource.reload,
            );
          }}
        >
          <div className="form-grid">
            <Field
              label={t('research.userId')}
              name="user_id"
              inputMode="numeric"
              pattern="[0-9]+"
              required
            />
            <Field
              label={t('research.exerciseId')}
              name="exercise_id"
              inputMode="numeric"
              pattern="[0-9]+"
              required
            />
            <Select
              label={t('research.permission')}
              name="permission"
              options={[
                ['viewer', t('research.viewer')],
                ['training_operator', t('research.trainingOperator')],
                ['delete_recording', t('research.deletePermission')],
              ]}
            />
            <Select
              label={t('research.action')}
              name="action"
              options={[
                ['grant', t('research.grant')],
                ['revoke', t('research.revoke')],
              ]}
            />
          </div>
          <Button type="submit" disabled={action.busy}>
            {t('research.apply')}
          </Button>
          <Notice error={action.error} message={action.message} />
        </form>
      </Card>
    </div>
  );
}
