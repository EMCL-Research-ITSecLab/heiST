import { Button } from '../../components/shadcn/primitives/button';
import { Pager } from '../../components/ui.tsx';
import { useI18n } from '../../lib/i18n.tsx';
import { useEffect, useRef, useState } from 'react';
import {
  Badge,
  Card,
  Empty,
  Field,
  PageTitle,
  ResourceState,
  Select,
} from '../../components/ui.tsx';
import { number, payload, rows, text, truth } from '../../lib/data.ts';
import { Link, useRouter } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';
import { InstanceActionDialog, type ActionSelection } from './InstanceActionDialog.tsx';
import { InstanceDetailsPanel } from './InstanceDetailsPanel.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';

export function ManageInstances() {
  const { t } = useI18n();
  const router = useRouter(),
    query = new URLSearchParams(router.location.split('?')[1]);
  const page = Math.max(1, number(query.get('page')) || 1),
    selected = number(query.get('instance')) || null;
  const search = query.get('search') ?? '',
    state = query.get('state') ?? 'all';
  const sort = query.get('sort') ?? 'instance';
  const order = query.get('order') ?? 'asc';
  const [searchInput, setSearchInput] = useState(search);
  const ownSearchNavigation = useRef<string | null>(null);
  useEffect(() => {
    if (searchInput === search) return;
    const timer = window.setTimeout(() => {
      const next = new URLSearchParams(window.location.search);
      if (searchInput) next.set('search', searchInput);
      else next.delete('search');
      next.delete('page');
      next.delete('instance');
      ownSearchNavigation.current = searchInput;
      router.navigate('/manage-instances' + (next.size ? '?' + next : ''), true, false);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput, search]);
  useEffect(() => {
    if (ownSearchNavigation.current === search) {
      ownSearchNavigation.current = null;
    } else {
      setSearchInput(search);
    }
  }, [search]);
  const parameters = new URLSearchParams({ page: String(page), search, state, sort, order });
  if (query.has('template_id')) parameters.set('template_id', query.get('template_id')!);
  const resource = useResource('/api/admin/instances?' + parameters, 15000),
    data = payload(resource.data);
  const [pending, setPending] = useState<ActionSelection | null>(null);
  const [queued, setQueued] = useState('');
  function update(key: string, value: string, replace = false) {
    const next = new URLSearchParams(query);
    if (searchInput) next.set('search', searchInput);
    else next.delete('search');
    if (value) next.set(key, value);
    else next.delete(key);
    if (['search', 'state', 'template_id', 'sort'].includes(key)) {
      next.delete('page');
      next.delete('instance');
    }
    router.navigate('/manage-instances' + (next.size ? '?' + next : ''), replace);
  }
  function sortBy(key: string) {
    const next = new URLSearchParams(query);
    if (searchInput) next.set('search', searchInput);
    else next.delete('search');
    next.set('sort', key);
    next.set('order', sort === key && order === 'asc' ? 'desc' : 'asc');
    next.delete('page');
    next.delete('instance');
    router.navigate('/manage-instances?' + next);
  }
  return (
    <>
      <PageTitle
        title={t('navigation.runningChallenges')}
        eyebrow={t('routing.administration')}
        description={t('instances.assignmentsVirtualMachinesNetworksAndRecovery')}
        action={
          <Button variant="outline" className="secondary" onClick={resource.reload}>
            {t('common.actions.refresh')}
          </Button>
        }
      />
      {queued && (
        <p className="notice">
          {t('instances.operationQueued') + ' '}
          <Link href={queued}>{t('instances.viewProgress')}</Link>
        </p>
      )}
      <Card title={t('common.labels.instances')}>
        <div className="filter-bar">
          <Field
            label={t('instances.findAnInstance')}
            value={searchInput}
            maxLength={100}
            placeholder={t('instances.exerciseStudentOrId')}
            onChange={(event) => setSearchInput(event.target.value)}
          />
          <Select
            label={t('instances.instanceState')}
            value={state}
            options={[
              'all',
              'PROVISIONING',
              'READY',
              'ASSIGNED',
              'ACTIVE',
              'EXPIRED',
              'TERMINATING',
            ]}
            onChange={(event) => update('state', event.target.value)}
          />
          {query.has('template_id') && (
            <Button
              variant="outline"
              className="secondary"
              onClick={() => update('template_id', '')}
            >
              {t('instances.clearExerciseFilter')}
            </Button>
          )}
        </div>
        <ResourceState {...resource}>
          {rows(data.instances).length ? (
            <Grid
              aria-label={t('navigation.runningChallenges')}
              sort={{ key: sort, descending: order === 'desc' }}
              sortBy={(key) => sortBy(key)}
            >
              <GridHeader>
                {(
                  [
                    ['instance', t('instances.instance')],
                    ['challenge', t('common.labels.challenge')],
                    ['student', t('authoring.student')],
                    ['state', t('common.labels.state')],
                    ['expires', t('instances.expires')],
                  ] as const
                ).map(([key, label]) => (
                  <GridColumn key={key} id={key} isRowHeader={key === 'instance'} allowsSorting>
                    {label}
                  </GridColumn>
                ))}
                <GridColumn id="actions">{t('common.labels.actions')}</GridColumn>
              </GridHeader>
              <GridBody>
                {rows(data.instances).map((instance) => (
                  <GridRow key={number(instance.id)} id={number(instance.id)}>
                    <GridCell>{number(instance.id)}</GridCell>
                    <GridCell>{text(instance.name)}</GridCell>
                    <GridCell>
                      {text(
                        instance.username,
                        instance.state === 'READY' && !instance.pre_assigned_user_id
                          ? 'Warm spare'
                          : 'Unassigned',
                      )}
                    </GridCell>
                    <GridCell>
                      <Badge>{text(instance.state)}</Badge>
                    </GridCell>
                    <GridCell>{text(instance.expires_at, 'Unavailable')}</GridCell>
                    <GridCell>
                      <div className="button-row">
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => update('instance', String(instance.id))}
                        >
                          {t('instances.inspect')}
                        </Button>
                        {instance.user_id ? (
                          <>
                            {(['release', 'rebuild'] as const).map((kind) => (
                              <Button
                                key={kind}
                                variant="outline"
                                size="sm"
                                className="secondary small"
                                onClick={() => setPending({ instance: number(instance.id), kind })}
                              >
                                {kind === 'release' ? t('common.release') : t('common.rebuild')}
                              </Button>
                            ))}
                          </>
                        ) : (
                          <Button
                            variant="destructive"
                            size="sm"
                            className="danger small"
                            disabled={
                              (instance.state === 'READY' &&
                                Boolean(instance.pre_assigned_user_id)) ||
                              !['READY', 'EXPIRED', 'TERMINATING'].includes(text(instance.state))
                            }
                            onClick={() =>
                              setPending({ instance: number(instance.id), kind: 'remove' })
                            }
                          >
                            {t('common.actions.remove')}
                          </Button>
                        )}
                      </div>
                    </GridCell>
                  </GridRow>
                ))}
              </GridBody>
            </Grid>
          ) : (
            <Empty title={t('instances.noMatchingInstances')} />
          )}
          <Pager
            page={page}
            hasNext={truth(data.has_more)}
            onPage={(next) => update('page', String(next))}
            previousLabel={t('common.pagination.previous')}
            nextLabel={t('common.pagination.next')}
          />
        </ResourceState>
      </Card>
      {selected !== null && (
        <InstanceDetailsPanel
          key={selected}
          identifier={selected}
          onClose={() => update('instance', '')}
          onAction={setPending}
        />
      )}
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
