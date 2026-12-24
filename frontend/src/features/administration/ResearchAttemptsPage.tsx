import { useState } from 'react';
import { DialogSurface } from '../../components/shadcn/DialogSurface';
import { Button } from '../../components/shadcn/primitives/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../../components/shadcn/primitives/table';
import {
  Badge,
  Card,
  Confirm,
  Field,
  Notice,
  PageTitle,
  ResourceState,
  Select,
} from '../../components/ui.tsx';
import { request } from '../../lib/api.ts';
import { date, number, payload, rows, text, timestamp, truth } from '../../lib/data.ts';
import { useI18n } from '../../lib/i18n.tsx';
import { useAction, useResource, useSession } from '../../lib/state.tsx';

export function ResearchAttempts() {
  const { t } = useI18n();
  const { user } = useSession();
  return (
    <>
      <PageTitle title={t('research.title')} description={t('research.description')} />
      {user?.researchAccess ? (
        <>
          <Catalog />
          {user.admin && (
            <>
              <RetentionEditor />
              <GrantEditor />
            </>
          )}
        </>
      ) : (
        <p role="alert">{t('research.accessRequired')}</p>
      )}
    </>
  );
}

function Catalog() {
  const { t } = useI18n();
  const [query, setQuery] = useState({ q: '', state: 'all' });
  const [cursors, setCursors] = useState<string[]>([]);
  const [deleting, setDeleting] = useState('');
  const [inspecting, setInspecting] = useState('');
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
        <Field label={t('research.search')} name="q" maxLength={100} />
        <Select
          label={t('research.state')}
          name="state"
          options={[
            ['all', t('research.all')],
            ['running', t('research.running')],
            ['ended', t('research.ended')],
          ]}
        />
        <Button type="submit">{t('research.filter')}</Button>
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
                      type="button"
                      variant="outline"
                      size="sm"
                      className="ml-2"
                      onClick={() => setInspecting(text(item.attempt_id))}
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
        <div className="pager">
          <Button type="button" variant="outline" onClick={resource.reload}>
            {t('research.refresh')}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!cursors.length}
            onClick={() => setCursors(cursors.slice(0, -1))}
          >
            {t('common.previous')}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!next}
            onClick={() => setCursors([...cursors, next])}
          >
            {t('common.next')}
          </Button>
        </div>
      </ResourceState>
      {inspecting && <RecordingOverview attempt={inspecting} onClose={() => setInspecting('')} />}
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

function RecordingOverview({ attempt, onClose }: { attempt: string; onClose: () => void }) {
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
    <DialogSurface
      title={t('research.recordingOverview', { attempt })}
      onClose={onClose}
      layout="wide"
      action={
        <Button type="button" variant="outline" onClick={onClose}>
          {t('common.actions.close')}
        </Button>
      }
    >
      <ResourceState {...resource}>
        {message && <p>{t(message)}</p>}
        {data.coverage === 'measured' && (
          <Table aria-label={t('research.streams')}>
            <TableHeader>
              <TableRow>
                <TableHead>{t('research.streams')}</TableHead>
                <TableHead>{t('research.sources')}</TableHead>
                <TableHead>{t('research.chunks')}</TableHead>
                <TableHead>{t('research.records')}</TableHead>
                <TableHead>{t('research.dropped')}</TableHead>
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
                  <TableCell>
                    {text(stream.reporting_sources)} / {text(stream.expected_sources)}
                  </TableCell>
                  <TableCell>{text(stream.chunks)}</TableCell>
                  <TableCell>{text(stream.records)}</TableCell>
                  <TableCell>{text(stream.dropped, '—')}</TableCell>
                  <TableCell>{timestamp(stream.first_at)}</TableCell>
                  <TableCell>{timestamp(stream.last_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {truth(data.may_export) && (
          <Button asChild variant="outline">
            <a href={'/api/research/attempts/' + attempt + '/export'} download>
              {t('research.download')}
            </a>
          </Button>
        )}
      </ResourceState>
    </DialogSurface>
  );
}

function RetentionEditor() {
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

function GrantEditor() {
  const { t } = useI18n();
  const action = useAction();
  return (
    <Card title={t('research.manageAccess')}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void action.run(() =>
            request('/api/admin/research/grants', {
              method: 'POST',
              body: {
                user_id: String(data.get('user_id')),
                exercise_id: String(data.get('exercise_id')),
                permission: String(data.get('permission')),
                enabled: data.get('action') === 'grant',
              },
            }),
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
  );
}
