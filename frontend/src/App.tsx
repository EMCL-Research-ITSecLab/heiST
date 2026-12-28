import { Button, buttonVariants } from '@/components/ui/button';
import { LanguageProvider, useI18n } from './lib/i18n.tsx';
import { lazy, Suspense, useEffect } from 'react';
import { AppShell } from './components/AppShell.tsx';
import { Profile } from './features/account/ProfilePage.tsx';
import { AuthPage } from './features/auth/AuthPage.tsx';
import { Explore } from './features/challenges/ExplorePage.tsx';
import { Feed } from './features/community/FeedPage.tsx';
import { LegalPage } from './features/legal/LegalPage.tsx';
import { Landing } from './features/welcome/LandingPage.tsx';
import { Link, RouterProvider, useRouter } from './lib/router.tsx';
import { SessionProvider, useSession } from './lib/state.tsx';
const Dashboard = lazy(() =>
  import('./features/dashboard/DashboardPage.tsx').then(({ Dashboard }) => ({
    default: Dashboard,
  })),
);
const ManageInstances = lazy(() =>
  import('./features/administration/InstanceManagementPage.tsx').then((module) => ({
    default: module.ManageInstances,
  })),
);
const ManageAnnouncements = lazy(() =>
  import('./features/administration/AnnouncementManagementPage.tsx').then((module) => ({
    default: module.ManageAnnouncements,
  })),
);
const Artifacts = lazy(() =>
  import('./features/administration/ArtifactsPage.tsx').then((module) => ({
    default: module.Artifacts,
  })),
);
const CreateChallenge = lazy(() =>
  import('./features/administration/ChallengeEditorPage.tsx').then((module) => ({
    default: module.CreateChallenge,
  })),
);
const ManageChallenges = lazy(() =>
  import('./features/administration/ChallengeManagementPage.tsx').then((module) => ({
    default: module.ManageChallenges,
  })),
);
const ChallengeAdministration = lazy(() =>
  import('./features/administration/ChallengeManagementPage').then(
    ({ ChallengeAdministrationPage }) => ({
      default: ChallengeAdministrationPage,
    }),
  ),
);
const Challenge = lazy(() =>
  import('./features/challenges/ChallengePage.tsx').then((module) => ({
    default: module.Challenge,
  })),
);
const Operations = lazy(() =>
  import('./features/administration/OperationsPage.tsx').then(({ Operations }) => ({
    default: Operations,
  })),
);
const Monitoring = lazy(() =>
  import('./features/monitoring/MonitoringPage.tsx').then(({ MonitoringPage }) => ({
    default: MonitoringPage,
  })),
);
const MonitoringOverview = lazy(() =>
  import('./features/monitoring/MonitoringPage.tsx').then(({ MonitoringOverview }) => ({
    default: MonitoringOverview,
  })),
);
const HostActivity = lazy(() =>
  import('./features/monitoring/HostActivityPage').then(({ HostActivityPage }) => ({
    default: HostActivityPage,
  })),
);
const ResearchAttempts = lazy(() =>
  import('./features/administration/ResearchAttemptsPage.tsx').then(({ ResearchAttempts }) => ({
    default: ResearchAttempts,
  })),
);

const InstanceDetails = lazy(() =>
  import('./features/administration/InstanceDetailsPanel').then(({ InstanceDetailsPage }) => ({
    default: InstanceDetailsPage,
  })),
);
const ResearchAttempt = lazy(() =>
  import('./features/administration/ResearchAttemptsPage').then(({ ResearchAttemptPage }) => ({
    default: ResearchAttemptPage,
  })),
);
const AdminSettings = lazy(() =>
  import('./features/administration/AdminSettingsPage').then(({ AdminSettingsPage }) => ({
    default: AdminSettingsPage,
  })),
);

export const routes = [
  ['/terms-of-service', 'public'],
  ['/impressum', 'public'],
  ['/privacy-policy', 'public'],
  ['/', 'public'],
  ['/landing', 'public'],
  ['/login', 'public'],
  ['/signup', 'public'],
  ['/explore', 'public'],
  ['/challenge', 'student'],
  ['/dashboard', 'student'],
  ['/profile', 'student'],
  ['/profile/:username', 'student'],
  ['/profile_public', 'student'],
  ['/reset-password', 'student'],
  ['/activity', 'student'],
  ['/research-attempts', 'research'],
  ['/research-attempts/:id', 'research'],
  ['/research-attempts/:id/monitoring', 'research'],
  ['/research-attempts/settings', 'admin'],
  ['/monitoring', 'admin'],
  ['/monitoring/host-activity', 'admin'],
  ['/badges', 'student'],
  ['/announcements', 'student'],
  ['/create-ctf', 'admin'],
  ['/manage-ctf', 'admin'],
  ['/manage-ctf/:id', 'admin'],
  ['/settings', 'admin'],
  ['/settings/access', 'admin'],
  ['/settings/research', 'admin'],
  ['/settings/pools', 'admin'],
  ['/settings/platform', 'admin'],
  ['/settings/installation', 'admin'],
  ['/manage-users', 'admin'],
  ['/manage-instances', 'admin'],
  ['/manage-instances/:id', 'admin'],
  ['/manage-instances/:id/monitoring', 'admin'],
  ['/manage-instances/:id/monitoring/host-activity', 'admin'],
  ['/upload-diskfile', 'admin'],
  ['/manage-announcements', 'admin'],
  ['/operations', 'admin'],
  ['/404', 'public'],
] as const;
function Redirect({ to }: { to: string }) {
  const { t } = useI18n();
  const router = useRouter();
  useEffect(() => router.navigate(to, true), [to]);
  return (
    <div className="loading" role="status">
      {t('routing.loading')}
    </div>
  );
}
function RouteContent() {
  const { t } = useI18n();
  const { location } = useRouter(),
    session = useSession(),
    path = location.split('?')[0].replace(/\/$/, '') || '/';
  let publicProfile: string | undefined;
  try {
    publicProfile = path.startsWith('/profile/')
      ? decodeURIComponent(path.slice(9))
      : path === '/profile_public'
        ? (new URLSearchParams(location.split('?')[1]).get('username') ?? '')
        : undefined;
  } catch {
    publicProfile = undefined;
  }
  const subject = path.match(
    /^\/(manage-instances|research-attempts)\/([1-9][0-9]{0,18})(\/monitoring(?:\/host-activity)?)?$/,
  );
  const challengeId = path.match(/^\/manage-ctf\/([1-9][0-9]{0,18})$/)?.[1];
  const routePath = subject
    ? '/' + subject[1] + '/:id' + (subject[3] ?? '')
    : challengeId
      ? '/manage-ctf/:id'
      : path;
  const query = new URLSearchParams(location.split('?')[1]);
  const route = routes.find(
    ([p]) => p === routePath || (p === '/profile/:username' && publicProfile),
  );
  const legacyResearchMonitoring =
    path === '/monitoring' &&
    !query.has('instance') &&
    /^[1-9][0-9]{0,18}$/.test(query.get('attempt') ?? '');
  const access = legacyResearchMonitoring ? 'research' : route?.[1];
  if (path === '/impressum' || path === '/privacy-policy' || path === '/terms-of-service')
    return (
      <LegalPage kind={path.slice(1) as 'impressum' | 'privacy-policy' | 'terms-of-service'} />
    );
  if (session.loading)
    return (
      <div className="loading" role="status">
        <span className="spinner" />
        {t('routing.loading')}
      </div>
    );
  if (session.error)
    return (
      <div className="empty" role="alert">
        <h1>{t('routing.connectionFailed')}</h1>
        <p>{session.error}</p>
        <Button onClick={() => void session.refresh()}>{t('routing.tryAgain')}</Button>
      </div>
    );
  if (session.user?.passwordChange && path !== '/reset-password')
    return <Redirect to="/reset-password" />;
  if (access && access !== 'public' && !session.user)
    return <Redirect to={'/login?next=' + encodeURIComponent(location)} />;
  if (access === 'research' && !session.user?.researchAccess) return <Redirect to="/dashboard" />;
  if (access === 'admin' && !session.user?.admin)
    return (
      <div className="empty">
        <p className="eyebrow">{t('routing.administration')}</p>
        <h1>{t('routing.administratorAccessRequired')}</h1>
        <p>{t('auth.administratorAccessDenied')}</p>
        <Link className={buttonVariants()} href="/dashboard">
          {t('routing.dashboard')}
        </Link>
      </div>
    );
  if (publicProfile) return <Profile key={path} username={publicProfile} />;
  switch (routePath) {
    case '/':
    case '/landing':
      return <Landing />;
    case '/login':
    case '/signup':
      return session.user ? (
        <Redirect to="/dashboard" />
      ) : (
        <AuthPage key={path} mode={path === '/signup' ? 'signup' : 'login'} />
      );
    case '/reset-password':
      return <AuthPage mode="reset-password" />;
    case '/dashboard':
      return <Dashboard />;
    case '/explore':
      return <Explore />;
    case '/challenge':
      return <Challenge key={location} />;
    case '/profile':
      return <Profile />;
    case '/activity':
    case '/announcements':
    case '/badges':
      return <Feed key={path} kind={path.slice(1) as 'activity' | 'announcements' | 'badges'} />;
    case '/manage-ctf': {
      const edit = query.get('edit');
      const history = query.get('exercise');
      const id = edit ?? history;
      if (id && /^[1-9][0-9]{0,18}$/.test(id)) {
        return <Redirect to={'/manage-ctf/' + id + '?view=' + (edit ? 'edit' : 'history')} />;
      }
      return <ManageChallenges />;
    }
    case '/manage-ctf/:id':
      return <ChallengeAdministration key={path} identifier={challengeId!} />;
    case '/create-ctf':
      return <CreateChallenge />;
    case '/upload-diskfile':
      return <Artifacts />;
    case '/manage-announcements':
      return <ManageAnnouncements />;
    case '/manage-users':
      return <Redirect to="/settings/access" />;
    case '/settings':
    case '/settings/access':
    case '/settings/research':
    case '/settings/pools':
    case '/settings/platform':
    case '/settings/installation':
      return <AdminSettings />;
    case '/manage-instances': {
      const instance = query.get('instance');
      return instance && /^[1-9][0-9]{0,18}$/.test(instance) ? (
        <Redirect to={'/manage-instances/' + instance} />
      ) : (
        <ManageInstances />
      );
    }
    case '/manage-instances/:id':
      return <InstanceDetails key={path} instance={subject![2]} />;
    case '/monitoring/host-activity':
      return <HostActivity />;
    case '/manage-instances/:id/monitoring/host-activity':
      return <HostActivity key={path} instanceId={subject![2]} />;
    case '/manage-instances/:id/monitoring':
      if (query.get('view') === 'live-host') {
        return <Redirect to={path + '/host-activity'} />;
      }
      return <Monitoring key={path} subject={subject![2]} live />;
    case '/research-attempts/:id/monitoring':
      return (
        <Monitoring key={path} subject={subject![2]} live={subject![1] === 'manage-instances'} />
      );
    case '/monitoring': {
      const instance = query.get('instance');
      const attempt = query.get('attempt');
      const id = instance ?? attempt ?? '';
      if ((!instance || !attempt) && /^[1-9][0-9]{0,18}$/.test(id)) {
        const base = instance ? '/manage-instances/' : '/research-attempts/';
        return <Redirect to={base + id + '/monitoring?view=packets'} />;
      }
      return session.user?.admin ? <MonitoringOverview /> : <Redirect to="/dashboard" />;
    }
    case '/research-attempts':
      return <ResearchAttempts />;
    case '/research-attempts/:id':
      return <ResearchAttempt key={path} attempt={subject![2]} />;
    case '/research-attempts/settings':
      return (
        <Redirect
          to={
            query.get('view') === 'access'
              ? '/settings/access?view=research'
              : query.get('view') === 'retention'
                ? '/settings/research?view=retention'
                : '/settings/research'
          }
        />
      );
    case '/operations':
      return query.get('tab') === 'health' ? <Redirect to="/monitoring" /> : <Operations />;
    default:
      return (
        <div className="empty">
          <p className="eyebrow">404</p>
          <h1>{t('routing.pageNotFound')}</h1>
          <p>{t('routing.thisPageDoesNotExist')}</p>
          <Link className={buttonVariants()} href="/explore">
            {t('navigation.challenges')}
          </Link>
        </div>
      );
  }
}
function RouteLoading() {
  const { t } = useI18n();
  return (
    <div className="loading" role="status">
      {t('routing.loading')}
    </div>
  );
}

export default function App() {
  return (
    <LanguageProvider>
      <RouterProvider>
        <SessionProvider>
          <AppShell>
            <Suspense fallback={<RouteLoading />}>
              <RouteContent />
            </Suspense>
          </AppShell>
        </SessionProvider>
      </RouterProvider>
    </LanguageProvider>
  );
}
