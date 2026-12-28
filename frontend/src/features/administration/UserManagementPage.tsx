import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { TableFilterInput, TableFilterSelect } from '../../components/TableFilters';
import { Button } from '@/components/ui/button';
import { Pager } from '../../components/ui.tsx';
import { useI18n } from '../../lib/i18n.tsx';
import { useEffect, useState } from 'react';
import { Badge, Card, Confirm, Empty, Field, Notice, ResourceState } from '../../components/ui.tsx';
import { Link } from '../../lib/router.tsx';
import { request } from '../../lib/api.ts';
import { date, number, payload, row, rows, text, truth, type Row } from '../../lib/data.ts';
import { useAction, useResource, useSession } from '../../lib/state.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';

type UserSort = 'user' | 'role' | 'sessions' | 'instance' | 'last_login';

type UserAction = 'role' | 'password' | 'revoke_sessions';
type Selection = { user: Row; kind: UserAction };

export function AccountAccessEditor() {
  const { t } = useI18n();
  const session = useSession();
  const [search, setSearch] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  useEffect(() => {
    if (search === searchTerm) return;
    const timer = window.setTimeout(() => {
      setSearchTerm(search);
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search, searchTerm]);
  const [role, setRole] = useState('all');
  const [sort, setSort] = useState<{ key: UserSort; descending: boolean }>({
    key: 'user',
    descending: false,
  });
  const [selected, setSelected] = useState<Selection | null>(null);
  const [confirmation, setConfirmation] = useState('');
  const [password, setPassword] = useState('');
  const resource = useResource(
    '/api/admin/users?' +
      new URLSearchParams({
        search: searchTerm,
        page: String(page),
        role,
        sort: sort.key,
        order: sort.descending ? 'desc' : 'asc',
      }),
  );
  const data = payload(resource.data);
  const action = useAction();

  function sortBy(key: UserSort) {
    setSort((previous) => ({
      key,
      descending: previous.key === key && !previous.descending,
    }));
    setPage(1);
  }

  function choose(user: Row, kind: UserAction) {
    action.clear();
    setSelected({ user, kind });
    setConfirmation('');
    setPassword('');
  }
  function close() {
    setSelected(null);
    setPassword('');
    setConfirmation('');
  }
  async function apply() {
    if (!selected) return;
    const { user, kind } = selected;
    const body: Row = { action: kind, confirmation };
    if (kind === 'role') body.administrator = !truth(user.is_admin);
    if (kind === 'password') body.password = password;
    await action.run(
      () => request('/api/admin/users/' + number(user.id), { method: 'POST', body }),
      () => {
        close();
        resource.reload();
      },
    );
  }

  return (
    <>
      <Notice error={action.error} message={action.message} />
      <Card
        title={t('overview.accounts')}
        action={
          <Button variant="outline" size="sm" onClick={resource.reload}>
            {t('common.actions.refresh')}
          </Button>
        }
      >
        <div className="filter-bar">
          <TableFilterInput
            label={t('users.findAUser')}
            value={search}
            maxLength={100}
            placeholder={t('users.usernameOrEmail')}
            onChange={(event) => setSearch(event.target.value)}
          />
          <TableFilterSelect
            label={t('common.labels.role')}
            value={role}
            options={[
              ['all', t('common.all')],
              ['admin', t('audit.administrator')],
              ['student', t('authoring.student')],
            ]}
            onChange={(event) => {
              setRole(event.target.value);
              setPage(1);
            }}
          />
        </div>
        <ResourceState {...resource}>
          {rows(data.users).length ? (
            <Grid
              aria-label={t('overview.accounts')}
              sort={sort}
              sortBy={(key) => sortBy(key as UserSort)}
            >
              <GridHeader>
                {(
                  [
                    ['user', t('common.labels.user')],
                    ['role', t('common.labels.role')],
                    ['sessions', t('users.sessions')],
                    ['instance', t('instances.instance')],
                    ['last_login', t('users.lastSignIn')],
                  ] as const
                ).map(([key, label]) => (
                  <GridColumn key={key} id={key} isRowHeader={key === 'user'} allowsSorting>
                    {label}
                  </GridColumn>
                ))}
                <GridColumn id="actions">{t('common.labels.actions')}</GridColumn>
              </GridHeader>
              <GridBody>
                {rows(data.users).map((user) => {
                  const operation = row(user.operation);
                  const ownAccount = user.username === session.user?.username;
                  return (
                    <GridRow key={number(user.id)} id={number(user.id)}>
                      <GridCell>
                        <Link href={'/profile/' + encodeURIComponent(text(user.username))}>
                          <strong>{text(user.username)}</strong>
                        </Link>
                        <small className="muted account-email">{text(user.email)}</small>
                        <small className="muted account-email">
                          {t('common.labels.id') + ' '}
                          {number(user.id)}
                          {user.vpn_ip ? ` · VPN ${text(user.vpn_ip)}` : ''}
                        </small>
                      </GridCell>
                      <GridCell>
                        <Badge>
                          {truth(user.is_admin) ? t('audit.administrator') : t('authoring.student')}
                        </Badge>
                        {truth(user.password_reset) && (
                          <small className="account-email">
                            {t('users.passwordChangeRequired')}
                          </small>
                        )}
                      </GridCell>
                      <GridCell>
                        {number(user.sessions)}
                        {Boolean(operation.state) && (
                          <Collapsible>
                            <CollapsibleTrigger>
                              {t('users.operation') + ' '}
                              {text(operation.state)}
                            </CollapsibleTrigger>
                            <CollapsibleContent>
                              <p className="prose">
                                {text(operation.action)} · {text(operation.id)}
                                <br />
                                {t('users.scope') + ' '}
                                {text(operation.scope)}
                                {' ' + t('users.resource') + ' '}
                                {number(operation.resource)}
                              </p>
                            </CollapsibleContent>
                          </Collapsible>
                        )}
                      </GridCell>
                      <GridCell>
                        {user.running_challenge ? number(user.running_challenge) : '—'}
                      </GridCell>
                      <GridCell>{date(user.last_login)}</GridCell>
                      <GridCell>
                        <div className="button-row">
                          <Button
                            variant="outline"
                            size="sm"
                            className="secondary small"
                            disabled={ownAccount}
                            onClick={() => choose(user, 'role')}
                          >
                            {t('users.changeRole')}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            className="secondary small"
                            disabled={ownAccount}
                            onClick={() => choose(user, 'password')}
                          >
                            {t('users.resetPassword')}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            className="secondary small"
                            disabled={ownAccount}
                            onClick={() => choose(user, 'revoke_sessions')}
                          >
                            {t('users.signOutSessions')}
                          </Button>
                        </div>
                      </GridCell>
                    </GridRow>
                  );
                })}
              </GridBody>
            </Grid>
          ) : (
            <Empty title={t('users.noMatchingUsers')} />
          )}
          <Pager
            page={page}
            hasNext={truth(data.has_more)}
            onPage={setPage}
            previousLabel={t('common.pagination.previous')}
            nextLabel={t('common.pagination.next')}
          />
        </ResourceState>
      </Card>
      {selected && (
        <Confirm
          title={
            selected.kind === 'role'
              ? t('users.changeRole')
              : selected.kind === 'password'
                ? t('users.resetPassword')
                : t('users.signOutSessions')
          }
          confirm={t('common.actions.apply')}
          busy={action.busy}
          onClose={close}
          onConfirm={() => void apply()}
        >
          <Notice error={action.error} />
          <p>
            {selected.kind === 'role'
              ? t('users.confirmRoleChange', {
                  username: text(selected.user.username),
                  role: truth(selected.user.is_admin)
                    ? t('common.aStudent')
                    : t('common.anAdministrator'),
                })
              : selected.kind === 'password'
                ? t('users.passwordResetHint')
                : t('users.revokeSessionsHint')}{' '}
            {t('users.sessionRevocationHint')}
          </p>
          {selected.kind === 'password' && (
            <Field
              label={t('users.temporaryPassword')}
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={72}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          )}
          <Field
            label={t('users.confirmUsername', { username: text(selected.user.username) })}
            value={confirmation}
            autoComplete="off"
            onChange={(event) => setConfirmation(event.target.value)}
          />
        </Confirm>
      )}
    </>
  );
}
