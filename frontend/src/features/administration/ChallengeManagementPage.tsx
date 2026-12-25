import { TableFilterInput, TableFilterSelect } from '../../components/TableFilters';
import { Button, buttonVariants } from '@/components/ui/button';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import {
  Badge,
  Card,
  Confirm,
  Empty,
  Notice,
  PageTitle,
  Pager,
  ResourceState,
  Stat,
} from '../../components/ui.tsx';
import { request } from '../../lib/api.ts';
import { categories, number, payload, row, rows, text, truth, type Row } from '../../lib/data.ts';
import { Link, useRouter } from '../../lib/router.tsx';
import { useAction, useResource } from '../../lib/state.tsx';
import { ExerciseHistoryPanel, RevisionDetails } from './ExerciseHistoryPanel.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import { WorkspaceBreadcrumbs, WorkspaceSections } from '../../components/WorkspaceNavigation';
import { CreateChallenge } from './ChallengeEditorPage.tsx';
export function ManageChallenges() {
  const { t } = useI18n();
  const resource = useResource('/api/admin/challenges', 30000),
    data = payload(resource.data),
    stats = row(data.stats),
    action = useAction();
  const [search, setSearch] = useState(''),
    [state, setState] = useState('all'),
    [deleting, setDeleting] = useState<Row | null>(null),
    [force, setForce] = useState(false);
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
          <Link className={buttonVariants()} href="/create-ctf">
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
            <TableFilterInput
              label={t('authoring.findAChallenge')}
              placeholder={t('authoring.searchByName')}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <TableFilterSelect
              label={t('common.labels.availability')}
              value={state}
              options={['all', 'active', 'inactive', 'retired']}
              onChange={(e) => {
                setState(e.target.value);
                setPage(1);
              }}
            />
            <TableFilterSelect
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
                            className={buttonVariants({ variant: 'outline', size: 'sm' })}
                            href={`/manage-ctf/${text(c.id)}?view=edit`}
                          >
                            {t('common.actions.edit')}
                          </Link>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          nativeButton={false}
                          render={
                            <Link role="link" href={`/settings/pools?exercise=${number(c.id)}`} />
                          }
                        >
                          {t('authoring.configurePool')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          nativeButton={false}
                          render={
                            <Link role="link" href={`/manage-ctf/${text(c.id)}?view=leaderboard`} />
                          }
                        >
                          {t('authoring.leaderboard')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          nativeButton={false}
                          render={
                            <Link role="link" href={`/manage-ctf/${text(c.id)}?view=history`} />
                          }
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
export function ChallengeAdministrationPage({ identifier }: { identifier: string }) {
  const { t } = useI18n();
  const { location } = useRouter();
  const query = new URLSearchParams(location.split('?')[1]);
  const section = query.get('view');
  const view = section === 'edit' || section === 'history' ? section : 'leaderboard';
  const base = '/manage-ctf/' + identifier;
  const revision = view === 'history' ? number(query.get('revision')) : 0;
  const resource = useResource('/api/admin/challenges');
  const challenge = rows(payload(resource.data).challenges).find(
    (item) => text(item.id) === identifier,
  );
  const title =
    view === 'edit'
      ? t('authoring.edit.title')
      : view === 'history'
        ? t('authoring.history')
        : t('authoring.leaderboard');
  const current = revision > 0 ? t('authoring.history.revisionTitle', { id: revision }) : title;
  const parents = [{ href: '/manage-ctf', label: t('authoring.manageChallenges') }];
  if (revision > 0) parents.push({ href: base + '?view=history', label: title });
  const links = [
    { href: base + '?view=leaderboard', label: t('authoring.leaderboard') },
    { href: base + '?view=history', label: t('authoring.history') },
  ];
  if (!truth(challenge?.marked_for_deletion) || view === 'edit') {
    links.push({ href: base + '?view=edit', label: t('common.actions.edit') });
  }
  const breadcrumbs = <WorkspaceBreadcrumbs parents={parents} current={current} />;
  const navigation = <WorkspaceSections links={links} current={base + '?view=' + view} />;
  if (view === 'edit') {
    return (
      <>
        {breadcrumbs}
        <CreateChallenge identifier={number(identifier)} navigation={navigation} />
      </>
    );
  }
  return (
    <>
      {breadcrumbs}
      <PageTitle title={current} eyebrow="" description={text(challenge?.name)} />
      {navigation}
      {view === 'history' ? (
        revision > 0 ? (
          <RevisionDetails identifier={number(identifier)} revision={revision} />
        ) : (
          <ExerciseHistoryPanel
            identifier={number(identifier)}
            name={text(challenge?.name, '#' + identifier)}
          />
        )
      ) : (
        <Leaderboard identifier={identifier} />
      )}
    </>
  );
}

function Leaderboard({ identifier }: { identifier: string }) {
  const { t } = useI18n();
  const resource = useResource(`/api/admin/challenges/${identifier}/leaderboard`),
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
    <Card>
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
