import { WorkspaceBreadcrumbs } from '../../components/WorkspaceNavigation';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Progress } from '@/components/ui/progress';
import { Button } from '@/components/ui/button';
import { useI18n } from '../../lib/i18n.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';
import { useEffect, useState, type FormEvent } from 'react';
import {
  Badge,
  Card,
  Confirm,
  Empty,
  Field,
  Notice,
  PageTitle,
  ResourceState,
} from '../../components/ui.tsx';
import { post } from '../../lib/api.ts';
import { duration, number, row, rows, text, truth } from '../../lib/data.ts';
import { Link } from '../../lib/router.tsx';
import { useAction, useResource } from '../../lib/state.tsx';
export function Challenge() {
  const { t } = useI18n();
  const id = number(new URLSearchParams(window.location.search).get('id'));
  const resource = useResource(`/api/challenge?id=${id}`, 15000),
    challenge = row(resource.data.challenge),
    status = row(challenge.challenge_status),
    action = useAction();
  const [flag, setFlag] = useState(''),
    [confirm, setConfirm] = useState(false),
    [tick, setTick] = useState(0),
    [copyStatus, setCopyStatus] = useState<{ index: number; failed: boolean } | null>(null);
  const running = text(status.challenge_status) === 'running';
  const leaderboard = useTableView(rows(challenge.leaderboard), [
    { key: 'rank', label: t('authoring.rank'), value: (item) => number(item.rank) },
    { key: 'user', label: t('challenge.investigator'), value: (item) => text(item.username) },
    { key: 'time', label: t('common.labels.time'), value: (item) => number(item.total_seconds) },
  ]);
  const timingReady = challenge.timing_ready !== false && challenge.remaining_seconds != null;
  useEffect(() => {
    const timer = window.setInterval(() => setTick((v) => v + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    setTick(0);
  }, [resource.data]);
  useEffect(() => {
    if (!copyStatus || copyStatus.failed) return;
    const timeout = window.setTimeout(() => setCopyStatus(null), 2500);
    return () => window.clearTimeout(timeout);
  }, [copyStatus]);
  const remaining = Math.max(0, number(challenge.remaining_seconds) - tick);
  async function copyAddress(value: string, index: number) {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard API unavailable');
      await navigator.clipboard.writeText(value);
      setCopyStatus({ index, failed: false });
    } catch {
      const field = document.createElement('textarea');
      const focused = document.activeElement as HTMLElement | null;
      field.value = value;
      field.readOnly = true;
      field.style.position = 'fixed';
      field.style.opacity = '0';
      document.body.appendChild(field);
      let copied = false;
      try {
        field.select();
        copied = document.execCommand('copy');
      } catch {
        copied = false;
      } finally {
        field.remove();
        focused?.focus();
      }
      setCopyStatus({ index, failed: !copied });
    }
  }
  async function operate(name: string, fields = {}) {
    await action.run(
      () => post('challenge', { action: name, challenge_id: id, ...fields }),
      () => {
        setConfirm(false);
        setFlag('');
        resource.reload();
      },
    );
  }
  return (
    <>
      <WorkspaceBreadcrumbs
        parents={[{ href: '/explore', label: t('navigation.challengeLibrary') }]}
        current={text(challenge.name, t('challenge.investigation') + ' ' + (id || '—'))}
      />
      <ResourceState {...resource}>
        <PageTitle
          eyebrow={text(challenge.category, 'INVESTIGATION').toUpperCase()}
          title={text(challenge.name, 'Challenge')}
          description={`Created by ${text(challenge.creator_username, 'the heiST team')}`}
          action={<Badge tone={text(challenge.difficulty)}>{text(challenge.difficulty)}</Badge>}
        />
        <Notice error={action.error} message={action.message} />
        <div className="challenge-layout">
          <div>
            <Card>
              <div className="spread">
                <Badge tone={running ? 'active' : ''}>
                  {text(status.challenge_status, 'Not started').replaceAll('_', ' ')}
                </Badge>
                <span className="muted">
                  {number(challenge.challenge_points)}
                  {' ' + t('challenge.points') + ' '}
                  {number(challenge.solve_count)}
                  {' ' + t('common.solves')}
                </span>
              </div>
              <h2>{t('challenge.theInvestigation')}</h2>
              <p className="prose">{text(challenge.description)}</p>
            </Card>
            <Card title={t('challenge.submitAFlag')}>
              <p className="muted">
                {t('challenge.foundSomethingSubmitYourFlagToRecordYourProgress')}
              </p>
              <form
                className="inline-form"
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  void operate('submit_flag', { flag });
                }}
              >
                <Field
                  label={t('authoring.flag')}
                  placeholder={t('challenge.enterTheFlagYouFound')}
                  value={flag}
                  onChange={(e) => setFlag(e.target.value)}
                  required
                  autoComplete="off"
                />
                <Button type="submit" disabled={action.busy || !flag.trim()}>
                  {t('challenge.submitFlag')}
                </Button>
              </form>
              <p className="muted">
                {number(challenge.flags_submitted)}
                {' ' + t('common.of') + ' '}
                {number(challenge.flags_total)}
                {' ' + t('challenge.flagsSubmitted')}
              </p>
              <Progress
                aria-label={t('challenge.flagsSubmitted')}
                value={
                  (100 * number(challenge.flags_submitted)) / (number(challenge.flags_total) || 1)
                }
              />
            </Card>
            {(text(challenge.hint) || rows(challenge.hints).length > 0) && (
              <Card title={t('challenge.hints')}>
                {text(challenge.hint) && (
                  <Collapsible>
                    <CollapsibleTrigger>{t('challenge.generalHint')}</CollapsibleTrigger>
                    <CollapsibleContent>
                      <p className="prose">{text(challenge.hint)}</p>
                    </CollapsibleContent>
                  </Collapsible>
                )}
                {rows(challenge.hints).map((hint, i) => (
                  <Collapsible key={text(hint.id, String(i))}>
                    <CollapsibleTrigger>
                      {t('common.labels.hint') + ' '}
                      {i + 1}
                    </CollapsibleTrigger>
                    <CollapsibleContent>
                      <p className="prose">{text(hint.hint_text)}</p>
                    </CollapsibleContent>
                  </Collapsible>
                ))}
              </Card>
            )}
            {truth(challenge.isSolved) && text(challenge.solution) && (
              <Card title={t('challenge.walkthrough')}>
                <Collapsible>
                  <CollapsibleTrigger>{t('challenge.revealTheSolution')}</CollapsibleTrigger>
                  <CollapsibleContent>
                    <p className="prose">{text(challenge.solution)}</p>
                  </CollapsibleContent>
                </Collapsible>
              </Card>
            )}
            <Card title={t('authoring.leaderboard')}>
              {leaderboard.controls}
              {rows(challenge.leaderboard).length ? (
                <Grid
                  aria-label={t('authoring.leaderboard')}
                  sort={leaderboard.sort}
                  sortBy={leaderboard.sortBy}
                >
                  <GridHeader>
                    {['rank', 'user', 'time'].map((key) => (
                      <GridColumn key={key} id={key} isRowHeader={key === 'rank'} allowsSorting>
                        {leaderboard.columnLabel(key)}
                      </GridColumn>
                    ))}
                  </GridHeader>
                  <GridBody>
                    {leaderboard.items.map((entry, i) => (
                      <GridRow
                        key={text(entry.username, String(i))}
                        id={text(entry.username, String(i))}
                      >
                        <GridCell>{number(entry.rank) || i + 1}</GridCell>
                        <GridCell>
                          <Link href={'/profile/' + encodeURIComponent(text(entry.username))}>
                            {text(entry.username)}
                          </Link>
                        </GridCell>
                        <GridCell className="mono">{duration(entry.total_seconds)}</GridCell>
                      </GridRow>
                    ))}
                  </GridBody>
                </Grid>
              ) : (
                <Empty title={t('challenge.noSubmissionsYet')} />
              )}
            </Card>
          </div>
          <aside>
            <Card title={t('challenge.yourEnvironment')}>
              <span className="environment-glyph" aria-hidden>
                ⌘
              </span>
              <h3>
                {running
                  ? timingReady
                    ? t('challenge.environment.runningTitle')
                    : t('challenge.environment.preparingTitle')
                  : t('challenge.environment.readyTitle')}
              </h3>
              <p className="muted">{t('challenge.environment.connectionHint')}</p>
              {running ? (
                <>
                  <div className="time-remaining">
                    <small>{t('challenge.timeRemaining')}</small>
                    <strong className="mono">
                      {timingReady ? duration(remaining) : 'Preparing…'}
                    </strong>
                  </div>
                  <Button
                    variant="outline"
                    className="full secondary"
                    disabled={
                      action.busy || !timingReady || number(challenge.remaining_extensions) === 0
                    }
                    onClick={() => void operate('extend_time')}
                  >
                    {t('challenge.extendTime')}
                    {number(challenge.remaining_extensions)}
                    {' ' + t('challenge.left')}
                  </Button>
                  <Button
                    variant="destructive"
                    className="full danger subtle"
                    disabled={action.busy}
                    onClick={() => setConfirm(true)}
                  >
                    {t('challenge.stopThisInstance')}
                  </Button>
                  <div className="connection-info">
                    <strong>{t('challenge.connectionDetails')}</strong>
                    {(Array.isArray(challenge.entrypoints) ? challenge.entrypoints : []).map(
                      (entry, i) => {
                        const address =
                          typeof entry === 'string'
                            ? entry
                            : text(row(entry).subnet ?? row(entry).ip ?? row(entry).address);
                        return (
                          <div className="connection-entry" key={i}>
                            <code>{address}</code>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="secondary small"
                              aria-label={t(
                                copyStatus?.index === i && !copyStatus.failed
                                  ? 'challenge.copiedAddressLabel'
                                  : 'challenge.copyAddressLabel',
                                { address },
                              )}
                              aria-live="polite"
                              onClick={() => void copyAddress(address, i)}
                            >
                              {copyStatus?.index === i && !copyStatus.failed
                                ? t('challenge.copiedAddress')
                                : t('challenge.copyAddress')}
                            </Button>
                          </div>
                        );
                      },
                    )}
                    {copyStatus?.failed && (
                      <p className="muted" role="alert">
                        {t('challenge.copyAddressFailed')}
                      </p>
                    )}
                  </div>
                </>
              ) : (
                <Button
                  className="full"
                  disabled={
                    action.busy ||
                    !truth(challenge.is_active) ||
                    truth(challenge.marked_for_deletion)
                  }
                  onClick={() => void operate('deploy')}
                >
                  {action.busy
                    ? t('challenge.environment.preparingTitle')
                    : t('challenge.environment.start')}
                </Button>
              )}
              <Link className="text-link" href="/profile">
                {t('challenge.getYourVpnConfiguration')}
              </Link>
            </Card>
          </aside>
        </div>
      </ResourceState>
      {confirm && (
        <Confirm
          title={t('challenge.stopThisInstanceLabel')}
          confirm={t('challenge.stopInstance')}
          busy={action.busy}
          onClose={() => setConfirm(false)}
          onConfirm={() => void operate('cancel')}
        >
          <p>{t('challenge.stopConfirmation')}</p>
        </Confirm>
      )}
    </>
  );
}
