import { Moon, Sun } from 'lucide-react';
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select';
import { AccountMenu } from './AccountMenu.tsx';
import { Button } from '@/components/ui/button';
import { useI18n } from '../lib/i18n.tsx';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Notice } from './ui.tsx';
import { NavLink } from './NavLink.tsx';
import { post } from '../lib/api.ts';
import { avatarImage } from '../lib/artwork.ts';
import { Link, useRouter } from '../lib/router.tsx';
import { useAction, useSession } from '../lib/state.tsx';
export function AppShell({ children }: { children: ReactNode }) {
  const { t, language, setLanguage } = useI18n();
  const session = useSession(),
    router = useRouter(),
    action = useAction(),
    [open, setOpen] = useState(false),
    [collapsed, setCollapsed] = useState(
      () => localStorage.getItem('heist-navigation') === 'collapsed',
    ),
    [dark, setDark] = useState(() => localStorage.getItem('heist-theme') !== 'light');
  const path = router.location.split('?')[0].replace(/\/$/, '') || '/';
  const authenticationPage = ['/login', '/signup', '/reset-password'].includes(path);
  const researchLink = ['/research-attempts', 'research.title', '▧'] as const;
  const menu = useRef<HTMLButtonElement>(null);
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width:850px)').matches);
  useEffect(() => {
    const query = window.matchMedia('(max-width:850px)');
    const change = () => {
      setMobile(query.matches);
      setOpen(false);
    };
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);
  useEffect(() => {
    if (open) document.querySelector<HTMLElement>('#workspace-navigation a')?.focus();
  }, [open]);
  useEffect(() => {
    localStorage.setItem('heist-navigation', collapsed ? 'collapsed' : 'expanded');
  }, [collapsed]);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.documentElement.classList.toggle('dark', dark);
    localStorage.setItem('heist-theme', dark ? 'dark' : 'light');
  }, [dark]);
  useEffect(() => {
    setOpen(false);
  }, [router.location]);
  useEffect(() => {
    document.getElementById('main-content')?.focus({ preventScroll: true });
  }, [path]);
  useEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && menu.current?.getAttribute('aria-expanded') === 'true') {
        setOpen(false);
        if (!mobile) setCollapsed(true);
        menu.current?.focus();
      }
    };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, [mobile]);
  const links = [
    ['/dashboard', 'navigation.overview', '◫'],
    ['/explore', 'navigation.challengeLibrary', '◇'],
    ['/activity', 'common.activity', '⌁'],
    ['/badges', 'navigation.achievements', '✦'],
    ['/announcements', 'navigation.announcements', '◉'],
  ] as const;
  const admin = [
    ['/manage-ctf', 'navigation.challenges', '▦'],
    ['/create-ctf', 'authoring.create.title', '＋'],
    ['/upload-diskfile', 'navigation.artifacts', '▱'],
    ['/manage-instances', 'navigation.runningChallenges', '▣'],
    ['/monitoring', 'navigation.monitoring', '⌇'],
    ['/operations', 'navigation.platformStatus', '▤'],
    ['/manage-announcements', 'navigation.communications', '◌'],
    ['/settings', 'settings.title', '⚙'],
  ] as const;
  const nav = (
    items: readonly (readonly [string, import('../lib/messages/en.ts').MessageKey, string])[],
  ) =>
    items.map(([href, label, icon]) => (
      <NavLink
        key={href}
        href={href}
        label={t(label)}
        icon={icon}
        current={path === href || path.startsWith(href + '/')}
      />
    ));
  return (
    <div className={'app' + (!mobile && collapsed ? ' navigation-collapsed' : '')}>
      <a href="#main-content" className="skip-link">
        {t('navigation.skipToContent')}
      </a>
      <aside
        className={'sidebar ' + (open ? 'open' : '')}
        id="workspace-navigation"
        inert={mobile ? !open : collapsed}
      >
        <Link
          href={session.user ? '/dashboard' : '/landing'}
          className="brand"
          aria-label={t('navigation.heistHome')}
        >
          <img src="/assets/logo/logo_dark.svg" alt="heiST" width="150" height="48" />
        </Link>
        <nav aria-label={t('navigation.workspace')}>
          <p className="nav-caption">{t('navigation.workspaceLabel')}</p>
          {nav(session.user ? links : links.filter(([path]) => path === '/explore'))}
          {session.user?.researchAccess && !session.user.admin && nav([researchLink])}
          {session.user?.admin && (
            <>
              <p className="nav-caption">{t('routing.administration')}</p>
              {nav(admin)}
              {session.user.researchAccess && nav([researchLink])}
            </>
          )}
        </nav>
      </aside>
      {mobile && open && (
        <Button
          className="nav-overlay"
          aria-label={t('navigation.closeNavigation')}
          onClick={() => {
            setOpen(false);
            menu.current?.focus();
          }}
        />
      )}
      <div className="workspace">
        <header className="topbar">
          <Button
            ref={menu}
            variant="ghost"
            size="sm"
            className="icon-button menu-button"
            aria-expanded={mobile ? open : !collapsed}
            aria-controls="workspace-navigation"
            aria-label={t('navigation.toggleNavigation')}
            onClick={() => (mobile ? setOpen(!open) : setCollapsed(!collapsed))}
          >
            ☰
          </Button>

          <div className="topbar-actions">
            <NativeSelect
              size="sm"
              aria-label="Language / Sprache"
              value={language}
              onChange={(event) => setLanguage(event.target.value === 'de' ? 'de' : 'en')}
            >
              <NativeSelectOption value="en">English</NativeSelectOption>
              <NativeSelectOption value="de">Deutsch</NativeSelectOption>
            </NativeSelect>
            <Button
              variant="ghost"
              size="sm"
              className="icon-button"
              onClick={() => setDark(!dark)}
              aria-label={dark ? t('common.useLightTheme') : t('common.useDarkTheme')}
            >
              {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            </Button>
            {authenticationPage ? null : session.user ? (
              <AccountMenu
                name={session.user.username}
                avatar={avatarImage(session.user.avatar)}
                role={session.user.admin ? t('audit.administrator') : t('authoring.student')}
                busy={action.busy}
                onProfile={() => router.navigate('/profile')}
                onSignOut={() =>
                  void action.run(
                    () => post('logout', {}),
                    async () => {
                      await session.refresh();
                      router.navigate('/login', true);
                    },
                  )
                }
              />
            ) : (
              <>
                <Link href="/login">{t('auth.login.title')}</Link>
                {session.registrationEnabled && (
                  <Button
                    size="sm"
                    variant="outline"
                    nativeButton={false}
                    render={<Link href="/signup" role="link" />}
                  >
                    {t('auth.signup.title')}
                  </Button>
                )}
              </>
            )}
          </div>
        </header>
        <main id="main-content" tabIndex={-1}>
          <Notice error={action.error} />
          {children}
        </main>
        <footer className="workspace-footer">
          <span>{t('navigation.heist')}</span>
          <nav aria-label={t('navigation.legal')}>
            {session.legal.imprint_url && (
              <a href={session.legal.imprint_url} target="_blank" rel="noopener noreferrer">
                {t('navigation.impressum')}
              </a>
            )}
            {session.legal.terms_url && (
              <a href={session.legal.terms_url} target="_blank" rel="noopener noreferrer">
                {t('navigation.termsOfService')}
              </a>
            )}
            {session.legal.privacy_url && (
              <a href={session.legal.privacy_url} target="_blank" rel="noopener noreferrer">
                {t('navigation.privacyPolicy')}
              </a>
            )}
          </nav>
        </footer>
      </div>
    </div>
  );
}
