import { ArrowRight, Award, Compass, FlaskConical, Flag, Gauge, Medal, Trophy } from 'lucide-react';
import { useEffect } from 'react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ActivityList, Card, ResourceState } from '../../components/ui.tsx';
import { number, payload, row, rows, text, timestamp, truth, type Row } from '../../lib/data.ts';
import { useI18n } from '../../lib/i18n.tsx';
import { Link } from '../../lib/router.tsx';
import { useResource, useSession } from '../../lib/state.tsx';
import { DashboardAnnouncements } from './DashboardAnnouncements.tsx';
import { DashboardOperations } from './DashboardOperations.tsx';
import { DashboardProgress } from './DashboardProgress.tsx';

export function Dashboard() {
  const { t } = useI18n();
  const { user } = useSession();
  const resource = useResource('/api/dashboard', 30000);
  const data = payload(resource.data);
  const active = row(data.active_challenge);
  const activeId = number(active.challenge_template_id ?? active.id);
  const suggested = rows(data.challenges).filter(
    (challenge) =>
      number(challenge.id) > 0 && number(challenge.id) !== activeId && !truth(challenge.solved),
  );
  const title = t('routing.dashboard');
  const ready = !resource.loading && !resource.error;
  useEffect(() => {
    document.title = title + ' · heiST';
  }, [title]);

  return (
    <div className="dashboard-workspace">
      <header className="dashboard-title">
        <h1>{title}</h1>
        {user?.researchAccess && (
          <Button
            nativeButton={false}
            render={<Link href="/research-attempts" role="link" />}
            variant="outline"
          >
            <FlaskConical aria-hidden="true" />
            {t('research.title')}
          </Button>
        )}
      </header>
      <div className="dashboard-sections">
        <ResourceState {...resource}>
          <DashboardAnnouncements announcements={rows(data.news)} />
          <div className="dashboard-split">
            <LabBanner active={active} activeId={activeId} />
            <LearningStats
              account={row(data.user)}
              progress={row(data.progress)}
              badges={data.badges}
            />
          </div>
        </ResourceState>
        {(ready || user?.admin) && (
          <div className={ready ? 'dashboard-split' : undefined}>
            {ready && <DashboardProgress weekly={row(data.timeline)} />}
            {user?.admin ? <DashboardOperations /> : <RecentActivity items={rows(data.activity)} />}
          </div>
        )}
        {ready && (
          <div className={user?.admin ? 'dashboard-split' : ''}>
            <SuggestedChallenges items={suggested} />
            {user?.admin && <RecentActivity items={rows(data.activity)} />}
          </div>
        )}
      </div>
    </div>
  );
}

function LabBanner({ active, activeId }: { active: Row; activeId: number }) {
  const { t, optionLabel } = useI18n();
  const running = activeId > 0;
  const title = running
    ? text(active.name ?? active.challenge_name, t('dashboard.activeLab'))
    : t('dashboard.chooseLab');
  const started = timestamp(active.current_attempt_started_at);
  const remaining = active.remaining_seconds;
  const waiting = remaining === null;
  const expired = remaining === 0;
  const status = waiting
    ? t('dashboard.assignedLab')
    : expired
      ? t('dashboard.expiredLab')
      : t('dashboard.activeLab');
  return (
    <section className="dashboard-banner" aria-labelledby="dashboard-lab">
      <img
        src="/assets/images/dashboard-lab.webp"
        alt=""
        width="1536"
        height="1024"
        fetchPriority="high"
      />
      <div className="dashboard-banner-content">
        {running && (
          <Badge className={waiting || expired ? 'dashboard-assigned' : 'dashboard-running'}>
            <span className="size-1.5 rounded-full bg-current" aria-hidden="true" />
            {status}
          </Badge>
        )}
        <h2 id="dashboard-lab">{title}</h2>
        {running ? (
          <p>
            {[text(active.difficulty), text(active.category)]
              .filter(Boolean)
              .map(optionLabel)
              .join(' · ')}
            {typeof remaining === 'number' && remaining > 0 ? (
              <span className="block">
                {t('dashboard.labTimeLeft', { minutes: String(Math.ceil(remaining / 60)) })}
              </span>
            ) : started !== '—' && !waiting && !expired ? (
              <span className="block">{t('dashboard.labStarted', { date: started })}</span>
            ) : null}
          </p>
        ) : (
          <p>{t('dashboard.pickExercise')}</p>
        )}
        <Button
          nativeButton={false}
          render={<Link href={running ? '/challenge?id=' + activeId : '/explore'} role="link" />}
          className="dashboard-banner-action"
        >
          {running
            ? waiting || expired
              ? t('dashboard.openLabStatus')
              : t('dashboard.resumeLab')
            : t('dashboard.browseChallenges')}
          <ArrowRight aria-hidden="true" />
        </Button>
      </div>
    </section>
  );
}

function LearningStats({
  account,
  progress,
  badges,
}: {
  account: Row;
  progress: Row;
  badges: unknown;
}) {
  const { t, language } = useI18n();
  const format = new Intl.NumberFormat(language);
  const rank = number(account.rank);
  const attempted = number(progress.solved) + number(progress.failed);
  const values = [
    { label: t('profile.totalPoints'), value: format.format(number(account.points)), icon: Trophy },
    {
      label: t('profile.challengesSolved'),
      value: format.format(number(progress.solved)),
      icon: Flag,
    },
    {
      label: t('dashboard.successRate'),
      value: attempted ? format.format(number(progress.success_rate)) + '%' : '—',
      icon: Gauge,
    },
    {
      label: t('profile.yourRank'),
      value: rank > 0 ? '#' + format.format(rank) : '—',
      icon: Medal,
    },
  ];
  return (
    <Card title={t('dashboard.progressSummary')} className="dashboard-panel dashboard-metrics">
      <dl>
        {values.map(({ label, value, icon: Icon }) => (
          <div key={label}>
            <dt>
              <Icon aria-hidden="true" />
              {label}
            </dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Link href="/badges" className="dashboard-metrics-link">
        <Award aria-hidden="true" />
        {Array.isArray(badges)
          ? t('dashboard.achievementsCount', { count: format.format(badges.length) })
          : t('navigation.achievements')}
        <ArrowRight className="ml-auto" aria-hidden="true" />
      </Link>
    </Card>
  );
}

function RecentActivity({ items }: { items: Row[] }) {
  const { t } = useI18n();
  return (
    <Card
      className="dashboard-panel dashboard-activity"
      title={t('profile.recentActivity')}
      action={<Link href="/activity">{t('dashboard.viewActivity')}</Link>}
    >
      <ActivityList items={items} />
    </Card>
  );
}

function SuggestedChallenges({ items }: { items: Row[] }) {
  const { t, optionLabel } = useI18n();
  return (
    <Card
      title={t('dashboard.suggestedChallenges')}
      className="dashboard-panel"
      action={<Link href="/explore">{t('dashboard.browseLibrary')}</Link>}
    >
      {items.length ? (
        <ul className="dashboard-recommendations">
          {items.map((challenge) => {
            const description = text(challenge.description);
            return (
              <li key={text(challenge.id)}>
                <Link href={'/challenge?id=' + text(challenge.id)}>
                  <span className="dashboard-icon">
                    <Compass aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <h3>{text(challenge.name ?? challenge.title)}</h3>
                    {description && <p className="line-clamp-2">{description}</p>}
                    <p className="dashboard-recommendation-tags">
                      {[text(challenge.category), text(challenge.difficulty)]
                        .filter(Boolean)
                        .map((tag) => (
                          <Badge key={tag} variant="secondary" className="bg-subtle text-ink">
                            {optionLabel(tag)}
                          </Badge>
                        ))}
                    </p>
                  </div>
                  <ArrowRight className="dashboard-recommendation-arrow" aria-hidden="true" />
                </Link>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="dashboard-empty">{t('dashboard.noSuggestions')}</p>
      )}
    </Card>
  );
}
