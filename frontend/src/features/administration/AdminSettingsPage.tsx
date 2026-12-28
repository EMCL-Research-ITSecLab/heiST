import { Button, buttonVariants } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { DataTable } from '../../components/DataTable';
import { Badge, Card, Empty, Notice, PageTitle, ResourceState } from '../../components/ui';
import { WorkspaceBreadcrumbs, WorkspaceSections } from '../../components/WorkspaceNavigation';
import { request } from '../../lib/api';
import { number, payload, row, rows, text, timestamp, truth } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import { Link, useRouter } from '../../lib/router';
import { useAction, useResource, useSession } from '../../lib/state';
import { useTableView } from '../../lib/useTableView';
import { InstallationSettings } from './InstallationSettings';
import { PoolEditor } from './PoolEditor';
import { CollectionEditor, GrantEditor, RetentionEditor } from './ResearchAttemptsPage';
import { AccountAccessEditor } from './UserManagementPage';

const sections = [
  { path: '/settings/access', title: 'settings.access', description: 'settings.accessDescription' },
  {
    path: '/settings/research',
    title: 'workspace.researchSettings',
    description: 'research.settingsDescription',
  },
  {
    path: '/settings/pools',
    title: 'settings.poolPolicies',
    description: 'settings.poolsDescription',
  },
  {
    path: '/settings/installation',
    title: 'settings.installation',
    description: 'settings.installationDescription',
  },
  {
    path: '/settings/platform',
    title: 'settings.platform',
    description: 'settings.platformDescription',
  },
] as const;

export function AdminSettingsPage() {
  const { t } = useI18n();
  const { location } = useRouter();
  const { user } = useSession();
  const [rawPath, search] = location.split('?');
  const path = rawPath.replace(/\/$/, '');
  const query = new URLSearchParams(search);
  const section = sections.find((item) => item.path === path);
  const title = t(section?.title ?? 'settings.title');
  const exercise = query.get('exercise') ?? '';
  const pool = path === '/settings/pools' && /^[1-9][0-9]{0,18}$/.test(exercise);
  const accessGrants = path === '/settings/access' && query.get('view') === 'research';
  const retention = path === '/settings/research' && query.get('view') === 'retention';
  const tabs = [
    { href: '/settings', label: t('navigation.overview') },
    ...sections.map((item) => ({ href: item.path, label: t(item.title) })),
  ];
  const parents = section ? [{ href: '/settings', label: t('settings.title') }] : [];
  if (pool) parents.push({ href: path, label: title });

  return (
    <>
      {section && (
        <WorkspaceBreadcrumbs
          parents={parents}
          current={pool ? t('authoring.configurePool') : title}
        />
      )}
      <PageTitle
        title={pool ? t('authoring.configurePool') : title}
        description={t(section?.description ?? 'settings.description')}
        eyebrow=""
      />
      <WorkspaceSections links={tabs} current={path} />
      {!section && (
        <div className="grid gap-x-4 md:grid-cols-2">
          {sections.map((item) => (
            <Card key={item.path} title={t(item.title)}>
              <p>{t(item.description)}</p>
              <Link className={buttonVariants({ variant: 'outline', size: 'sm' })} href={item.path}>
                {t(item.title)}
              </Link>
            </Card>
          ))}
        </div>
      )}
      {path === '/settings/access' && (
        <AccessSettings grants={accessGrants} researchAvailable={user?.researchAccess === true} />
      )}
      {path === '/settings/research' &&
        (user?.researchAccess ? (
          <>
            <WorkspaceSections
              ariaLabel={t('workspace.researchSettings')}
              links={[
                { href: path, label: t('research.collection') },
                { href: path + '?view=retention', label: t('research.retention') },
              ]}
              current={retention ? path + '?view=retention' : path}
            />
            {retention ? <RetentionEditor /> : <CollectionEditor />}
          </>
        ) : (
          <Card>
            <p>{t('settings.researchUnavailable')}</p>
          </Card>
        ))}
      {path === '/settings/pools' &&
        (pool ? <PoolEditor identifier={exercise} /> : <PoolPolicies />)}
      {path === '/settings/platform' && <RegistrationSettings />}
      {path === '/settings/installation' && <InstallationSettings />}
    </>
  );
}

function AccessSettings({
  grants,
  researchAvailable,
}: {
  grants: boolean;
  researchAvailable: boolean;
}) {
  const { t } = useI18n();
  return (
    <>
      {researchAvailable && (
        <WorkspaceSections
          ariaLabel={t('settings.access')}
          links={[
            { href: '/settings/access', label: t('settings.accountsAndRoles') },
            { href: '/settings/access?view=research', label: t('research.currentGrants') },
          ]}
          current={grants ? '/settings/access?view=research' : '/settings/access'}
        />
      )}
      {grants ? (
        researchAvailable ? (
          <GrantEditor />
        ) : (
          <Card>
            <p>{t('settings.researchUnavailable')}</p>
          </Card>
        )
      ) : (
        <>
          <Card title={t('settings.rolePolicies')}>
            <dl className="grid gap-3 md:grid-cols-2">
              <div>
                <dt className="font-medium">{t('audit.administrator')}</dt>
                <dd className="text-muted-foreground">{t('settings.administratorAccess')}</dd>
              </div>
              <div>
                <dt className="font-medium">{t('authoring.student')}</dt>
                <dd className="text-muted-foreground">{t('settings.studentAccess')}</dd>
              </div>
            </dl>
          </Card>
          <AccountAccessEditor />
        </>
      )}
    </>
  );
}

function PoolPolicies() {
  const { t } = useI18n();
  const resource = useResource('/api/admin/challenges');
  const exercises = rows(payload(resource.data).challenges);
  const table = useTableView(
    exercises,
    [
      {
        key: 'exercise',
        label: t('common.labels.exercise'),
        value: (item) => text(item.name),
        render: (item) => (
          <Link href={'/settings/pools?exercise=' + encodeURIComponent(text(item.id))}>
            {text(item.name)}
          </Link>
        ),
      },
      {
        key: 'state',
        label: t('common.labels.state'),
        value: (item) =>
          t(
            truth(item.marked_for_deletion)
              ? 'authoring.retired'
              : truth(item.is_active)
                ? 'common.published'
                : 'common.draft',
          ),
      },
    ],
    'exercise',
  );
  return (
    <Card title={t('settings.poolPolicies')}>
      <ResourceState {...resource}>
        {exercises.length ? (
          <>
            <p>{t('settings.selectPool')}</p>
            {table.controls}
            <DataTable
              label={t('settings.poolPolicies')}
              view={table}
              rowId={(item) => text(item.id)}
            />
          </>
        ) : (
          <Empty title={t('authoring.noMatchingChallenges')} />
        )}
      </ResourceState>
    </Card>
  );
}

function RegistrationSettings() {
  const { t } = useI18n();
  const endpoint = '/api/admin/settings/registration';
  const resource = useResource(endpoint);
  const action = useAction();
  const data = payload(resource.data);
  const configured = truth(data.configured);
  const enabled = truth(data.enabled);
  const legal = row(data.legal);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card title={t('settings.registration')}>
        <ResourceState {...resource} loading={resource.loading && !resource.data.data}>
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="registration-policy" className="font-medium">
                  {t('settings.allowRegistration')}
                </label>
                <Badge tone={configured && enabled ? 'active' : ''}>
                  {t(
                    configured
                      ? enabled
                        ? 'settings.registrationOpen'
                        : 'settings.registrationClosed'
                      : 'settings.registrationUnavailable',
                  )}
                </Badge>
              </div>
              <p className="mt-2 text-muted-foreground">{t('settings.registrationPolicyHint')}</p>
            </div>
            <Switch
              id="registration-policy"
              aria-label={t('settings.allowRegistration')}
              checked={configured && enabled}
              disabled={!configured || action.busy || resource.loading}
              onCheckedChange={(checked) =>
                void action.run(
                  () =>
                    request(endpoint, {
                      method: 'PUT',
                      body: { enabled: checked, revision: number(data.revision) },
                    }),
                  resource.reload,
                )
              }
            />
          </div>
          {Boolean(data.changed_at) && (
            <p className="text-xs text-muted-foreground">
              {t('research.policyChanged', { time: timestamp(data.changed_at) })}
            </p>
          )}
        </ResourceState>
        <Notice error={action.error} />
        {action.error && (
          <Button variant="outline" size="sm" onClick={resource.reload}>
            {t('common.actions.refresh')}
          </Button>
        )}
      </Card>
      <Card title={t('settings.legalLinks')}>
        <ResourceState {...resource}>
          <ul className="grid gap-2">
            {(['imprint_url', 'privacy_url', 'terms_url'] as const).map((field) => {
              const labels = {
                imprint_url: 'navigation.impressum',
                privacy_url: 'navigation.privacyPolicy',
                terms_url: 'navigation.termsOfService',
              } as const;
              return (
                <li key={field}>
                  {text(legal[field]) ? (
                    <a href={text(legal[field])} target="_blank" rel="noopener noreferrer">
                      {t(labels[field])}
                    </a>
                  ) : (
                    <span>
                      {t(labels[field])} · {t('research.unconfigured')}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </ResourceState>
        <p className="mt-3 text-muted-foreground">{t('settings.legalDeploymentHint')}</p>
      </Card>
    </div>
  );
}
