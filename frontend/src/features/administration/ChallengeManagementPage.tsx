import { Button } from '../../components/shadcn/primitives/button';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import {
  Badge,
  Card,
  Confirm,
  Empty,
  Field,
  Notice,
  PageTitle,
  Pager,
  ResourceState,
  Select,
  Stat,
} from '../../components/ui.tsx';
import { request } from '../../lib/api.ts';
import { categories, number, payload, row, rows, text, truth, type Row } from '../../lib/data.ts';
import { Link, useRouter } from '../../lib/router.tsx';
import { useAction, useResource } from '../../lib/state.tsx';
import { PoolEditor } from './PoolEditor.tsx';
import { ExerciseHistoryPanel } from './ExerciseHistoryPanel.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import { Overlay } from '../../components/Overlay.tsx';
import { CreateChallenge } from './ChallengeEditorPage.tsx';
export function ManageChallenges() {
  const { t } = useI18n();
  const router = useRouter(),
    query = new URLSearchParams(router.location.split('?')[1]),
    selected = number(query.get('exercise')),
    editing = number(query.get('edit'));
  const resource = useResource('/api/admin/challenges', 30000),
    data = payload(resource.data),
    stats = row(data.stats),
    action = useAction();
  const [search, setSearch] = useState(''),
    [state, setState] = useState('all'),
    [deleting, setDeleting] = useState<Row | null>(null),
    [force, setForce] = useState(false),
    [leader, setLeader] = useState<Row | null>(null);
  const [poolId, setPoolId] = useState(0);
  const [category, setCategory] = useState('all'),
    [page, setPage] = useState(1);
  const filtered = rows(data.challenges).filter(
    (c) =>
      text(c.name).toLowerCase().includes(search.toLowerCase()) &&
      (state === 'all' ||
        (state === 'active'
          ? truth(c.is_active) && !truth(c.marked_for_deletion)
          : state === 'retired'
            ? truth(c.marked_for_deletion)
            : !truth(c.is_active))),
  );
  const table = useTableView<Row>(
    filtered.filter((c) => category === 'all' || text(c.category) === category),
    [
      { key: 'name', label: t('common.labels.challenge'), value: (c) => text(c.name) },
      { key: 'category', label: t('common.labels.category'), value: (c) => text(c.category) },
      {
        key: 'availability',
        label: t('common.labels.availability'),
        value: (c) =>
          truth(c.marked_for_deletion)
            ? t('authoring.retired')
            : truth(c.is_active)
              ? t('authoring.available')
              : t('common.inactive'),
      },
      {
        key: 'instances',
        label: t('common.labels.instances'),
        value: (c) => number(c.active_deployments),
      },
    ],
    'name',
    { search: false },
  );
  const matching = table.items;
  const totalPages = Math.max(1, Math.ceil(matching.length / 20)),
    currentPage = Math.min(page, totalPages);
  const challenges = matching.slice((currentPage - 1) * 20, currentPage * 20);
  return (
    <>
      <PageTitle
        eyebrow={t('authoring.administrationChallenges')}
        title={t('authoring.manageChallenges')}
        description={t('authoring.management.description')}
        action={
          <Link className="button" href="/create-ctf">
            {t('authoring.createChallenge')}
          </Link>
        }
      />
      <Notice error={action.error} message={action.message} />
      <ResourceState {...resource}>
        <div className="stats-grid">
          <Stat
            label={t('navigation.challenges')}
            value={stats.total_challenges ?? rows(data.challenges).length}
          />
          <Stat
            label={t('authoring.available')}
            value={
              stats.active_challenges ??
              rows(data.challenges).filter((c) => truth(c.is_active)).length
            }
          />
          <Stat
            label={t('authoring.retired')}
            value={rows(data.challenges).filter((c) => truth(c.marked_for_deletion)).length}
          />
          <Stat label={t('authoring.runningInstances')} value={stats.active_deployments} />
        </div>
        <Card>
          <div className="filter-bar">
            <Field
              label={t('authoring.findAChallenge')}
              placeholder={t('authoring.searchByName')}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <Select
              label={t('common.labels.availability')}
              value={state}
              options={['all', 'active', 'inactive', 'retired']}
              onChange={(e) => {
                setState(e.target.value);
                setPage(1);
              }}
            />
            <Select
              label={t('common.labels.category')}
              value={category}
              options={['all', ...categories]}
              onChange={(e) => {
                setCategory(e.target.value);
                setPage(1);
              }}
            />
            <Button variant="outline" className="secondary" onClick={resource.reload}>
              {t('artifacts.refresh')}
            </Button>
          </div>
          {table.controls}
          <p className="muted">
            {matching.length}
            {' ' + t('authoring.matchingExercises')}
          </p>
          {challenges.length ? (
            <Grid
              aria-label={t('navigation.challenges')}
              sort={table.sort}
              sortBy={(key, descending) => {
                table.sortBy(key, descending);
                setPage(1);
              }}
            >
              <GridHeader>
                {(['name', 'category', 'availability', 'instances'] as const).map((key) => (
                  <GridColumn key={key} id={key} isRowHeader={key === 'name'} allowsSorting>
                    {table.columnLabel(key)}
                  </GridColumn>
                ))}
                <GridColumn id="actions">{t('common.labels.actions')}</GridColumn>
              </GridHeader>
              <GridBody>
                {challenges.map((c) => (
                  <GridRow key={text(c.id)} id={text(c.id)}>
                    <GridCell>
                      <Link href={`/challenge?id=${number(c.id)}`}>
                        <strong>{text(c.name)}</strong>
                      </Link>
                      <small>
                        {text(c.difficulty)} · #{text(c.id)}
                      </small>
                    </GridCell>
                    <GridCell>
                      <Badge>{text(c.category)}</Badge>
                    </GridCell>
                    <GridCell>
                      <Badge
                        tone={
                          truth(c.marked_for_deletion)
                            ? 'warning'
                            : truth(c.is_active)
                              ? 'active'
                              : ''
                        }
                      >
                        {truth(c.marked_for_deletion)
                          ? t('authoring.retired')
                          : truth(c.is_active)
                            ? t('authoring.available')
                            : t('common.inactive')}
                      </Badge>
                    </GridCell>
                    <GridCell>{number(c.active_deployments)}</GridCell>
                    <GridCell>
                      <div className="table-actions">
                        {truth(c.marked_for_deletion) ? (
                          <Button variant="outline" size="sm" className="secondary small" disabled>
                            {t('common.actions.edit')}
                          </Button>
                        ) : (
                          <Link
                            className="button secondary small"
                            href={`/manage-ctf?edit=${number(c.id)}`}
                          >
                            {t('common.actions.edit')}
                          </Link>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => setPoolId(number(c.id))}
                        >
                          {t('authoring.configurePool')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => setLeader(c)}
                        >
                          {t('authoring.leaderboard')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => router.navigate('/manage-ctf?exercise=' + number(c.id))}
                        >
                          {t('authoring.history')}
                        </Button>
                        {truth(c.marked_for_deletion) ? (
                          <Button
                            variant="outline"
                            size="sm"
                            className="secondary small"
                            disabled={action.busy}
                            onClick={() =>
                              void action.run(
                                () =>
                                  request('/api/admin/challenges/' + text(c.id) + '/restore', {
                                    method: 'POST',
                                    body: {},
                                  }),
                                resource.reload,
                              )
                            }
                          >
                            {t('common.actions.restore')}
                          </Button>
                        ) : (
                          <Button
                            variant="destructive"
                            size="sm"
                            className="danger subtle small"
                            onClick={() => {
                              setForce(false);
                              setDeleting(c);
                            }}
                          >
                            {t('authoring.retire')}
                          </Button>
                        )}
                        <Button
                          variant="destructive"
                          size="sm"
                          className="danger subtle small"
                          onClick={() => {
                            setForce(true);
                            setDeleting(c);
                          }}
                        >
                          {t('common.actions.delete')}
                        </Button>
                      </div>
                    </GridCell>
                  </GridRow>
                ))}
              </GridBody>
            </Grid>
          ) : (
            <Empty title={t('authoring.noMatchingChallenges')} />
          )}
          <Pager page={currentPage} totalPages={totalPages} onPage={setPage} />
        </Card>
      </ResourceState>
      {poolId > 0 && (
        <PoolEditor identifier={poolId} onClose={() => setPoolId(0)} onSaved={resource.reload} />
      )}
      {selected > 0 && (
        <Overlay
          drawer
          title={t('authoring.history')}
          onClose={() => router.navigate('/manage-ctf')}
        >
          <ExerciseHistoryPanel
            key={selected}
            identifier={selected}
            name={text(
              rows(data.challenges).find((item) => number(item.id) === selected)?.name,
              'Exercise #' + selected,
            )}
          />
        </Overlay>
      )}
      {editing > 0 && (
        <Overlay title={t('authoring.edit.title')} onClose={() => router.navigate('/manage-ctf')}>
          <CreateChallenge />
        </Overlay>
      )}
      {leader && (
        <Overlay drawer title={t('authoring.leaderboard')} onClose={() => setLeader(null)}>
          <Leaderboard challenge={leader} />
        </Overlay>
      )}
      {deleting && (
        <Confirm
          title={
            force ? t('common.permanentlyDeleteThisChallenge') : t('common.retireThisChallenge')
          }
          confirm={force ? t('common.deleteChallengeAndInstances') : t('common.retireChallenge')}
          busy={action.busy}
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            void action.run(
              () =>
                request('/api/admin/challenges/' + text(deleting.id), {
                  method: 'DELETE',
                  body: { force },
                }),
              () => {
                setDeleting(null);
                resource.reload();
              },
            )
          }
        >
          <p>{force ? t('authoring.delete.warning') : t('authoring.retire.explanation')}</p>
          <strong>{text(deleting.name)}</strong>
          <Notice error={action.error} />
        </Confirm>
      )}
    </>
  );
}
function Leaderboard({ challenge }: { challenge: Row }) {
  const { t } = useI18n();
  const resource = useResource(`/api/admin/challenges/${number(challenge.id)}/leaderboard`),
    data = payload(resource.data);
  const table = useTableView(rows(data.leaderboard), [
    { key: 'rank', label: t('authoring.rank'), value: (item) => number(item.rank) },
    { key: 'student', label: t('authoring.student'), value: (item) => text(item.username) },
    {
      key: 'points',
      label: t('common.labels.points'),
      value: (item) => number(item.total_points ?? item.points),
    },
  ]);
  return (
    <Card title={t('authoring.leaderboard.title', { name: text(challenge.name) })}>
      <ResourceState {...resource}>
        {table.controls}
        <Grid aria-label={t('authoring.leaderboard')} sort={table.sort} sortBy={table.sortBy}>
          <GridHeader>
            {['rank', 'student', 'points'].map((key) => (
              <GridColumn key={key} id={key} isRowHeader={key === 'rank'} allowsSorting>
                {table.columnLabel(key)}
              </GridColumn>
            ))}
          </GridHeader>
          <GridBody>
            {table.items.map((entry, i) => (
              <GridRow key={text(entry.username, String(i))} id={text(entry.username, String(i))}>
                <GridCell>{text(entry.rank)}</GridCell>
                <GridCell>
                  <Link href={'/profile/' + encodeURIComponent(text(entry.username))}>
                    {text(entry.username)}
                  </Link>
                </GridCell>
                <GridCell>{text(entry.total_points ?? entry.points)}</GridCell>
              </GridRow>
            ))}
          </GridBody>
        </Grid>
      </ResourceState>
    </Card>
  );
}
