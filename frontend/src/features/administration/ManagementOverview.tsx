import { buttonVariants } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useI18n } from '../../lib/i18n.tsx';
import { Badge, Card, ResourceState, Stat } from '../../components/ui.tsx';
import { number, payload, row, rows, text, truth, type Row } from '../../lib/data.ts';
import { Link } from '../../lib/router.tsx';
import { useResource } from '../../lib/state.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';

export function ManagementOverview({
  view = 'overview',
}: {
  view?: 'overview' | 'capacity' | 'data';
}) {
  const { t } = useI18n();
  const resource = useResource('/api/admin/overview', 30000),
    data = payload(resource.data);
  const counts = row(data.counts),
    host = row(data.host),
    training = row(data.training);
  const streams = rows(training.streams);
  const exercises = rows(data.exercises);
  const readiness = useTableView<Row>(
    exercises,
    [
      { key: 'name', label: t('common.labels.exercise'), value: (item) => text(item.name) },
      { key: 'owner', label: t('common.labels.owner'), value: (item) => text(item.owner) },
      {
        key: 'availability',
        label: t('common.labels.availability'),
        value: (item) =>
          truth(item.marked_for_deletion)
            ? t('authoring.retired')
            : truth(item.is_active)
              ? t('common.published')
              : t('common.draft'),
      },
      {
        key: 'import',
        label: t('overview.import'),
        value: (item) => (truth(item.ready_to_launch) ? t('common.ready') : t('common.notReady')),
      },
      { key: 'vms', label: t('overview.vms'), value: (item) => number(item.machines) },
      {
        key: 'instances',
        label: t('common.labels.instances'),
        value: (item) => number(item.instances),
      },
    ],
    '',
    { loadedRowsOnly: truth(data.exercises_truncated) },
  );
  const pools = useTableView<Row>(
    exercises,
    [
      { key: 'name', label: t('common.labels.exercise'), value: (item) => text(item.name) },
      { key: 'ready', label: t('overview.readyCopies'), value: (item) => number(item.ready_pool) },
      {
        key: 'policy',
        label: t('overview.policy'),
        value: (item) => (truth(item.pool_override) ? 'Manual' : 'Forecast'),
      },
      {
        key: 'ram',
        label: t('overview.ramPerCopy'),
        value: (item) => number(item.ram_per_instance),
      },
    ],
    '',
    { loadedRowsOnly: truth(data.exercises_truncated) },
  );
  const gib = (value: unknown) => (number(value) / 1024 ** 3).toFixed(1) + ' GiB';
  return (
    <>
      <ResourceState {...resource}>
        {view === 'overview' && (
          <>
            <div className="stats-grid">
              <Stat label={t('overview.accounts')} value={counts.users} />
              <Stat label={t('overview.assignedStudents')} value={counts.assigned_users} />
              <Stat label={t('overview.publishedExercises')} value={counts.published} />
              <Stat label={t('overview.managedVms')} value={counts.machines} />
            </div>
            <AttentionPanel />
            <Card title={t('overview.exerciseReadiness')}>
              {truth(data.exercises_truncated) && (
                <p className="notice">{t('overview.exerciseLimitHint')}</p>
              )}
              {readiness.controls}
              <Grid
                aria-label={t('overview.exerciseReadiness')}
                sort={readiness.sort}
                sortBy={readiness.sortBy}
              >
                <GridHeader>
                  {['name', 'owner', 'availability', 'import', 'vms', 'instances'].map((key) => (
                    <GridColumn key={key} id={key} isRowHeader={key === 'name'} allowsSorting>
                      {readiness.columnLabel(key)}
                    </GridColumn>
                  ))}
                </GridHeader>
                <GridBody>
                  {readiness.items.map((exercise) => (
                    <GridRow key={number(exercise.id)} id={number(exercise.id)}>
                      <GridCell>
                        <Link href={'/manage-ctf?exercise=' + number(exercise.id)}>
                          {text(exercise.name)}
                        </Link>
                      </GridCell>
                      <GridCell>{text(exercise.owner, 'Unavailable')}</GridCell>
                      <GridCell>
                        <Badge>
                          {truth(exercise.marked_for_deletion)
                            ? t('authoring.retired')
                            : truth(exercise.is_active)
                              ? t('common.published')
                              : t('common.draft')}
                        </Badge>
                      </GridCell>
                      <GridCell>
                        <Badge tone={truth(exercise.ready_to_launch) ? 'active' : 'warning'}>
                          {truth(exercise.ready_to_launch)
                            ? t('common.ready')
                            : t('common.notReady')}
                        </Badge>
                      </GridCell>
                      <GridCell>{number(exercise.machines)}</GridCell>
                      <GridCell>
                        <Link href={'/manage-instances?template_id=' + number(exercise.id)}>
                          {number(exercise.instances)}
                        </Link>
                      </GridCell>
                    </GridRow>
                  ))}
                </GridBody>
              </Grid>
            </Card>
          </>
        )}
        {view === 'capacity' && (
          <>
            <Card title={t('overview.hostCapacity')}>
              <p>
                {t('overview.proxmoxMeasurements') + ' '}
                <Badge tone={host.status === 'ready' ? 'active' : 'warning'}>
                  {text(host.status, 'unavailable')}
                </Badge>
              </p>
              {host.status === 'ready' ? (
                <div className="stats-grid">
                  <Stat
                    label={t('overview.hostCpu')}
                    value={number(host.cpu_percent).toFixed(1) + '%'}
                  />
                  <Stat label={t('overview.hostCores')} value={host.cores} />
                  <Stat
                    label={t('overview.memoryUsedTotal')}
                    value={gib(host.memory_used_bytes) + ' / ' + gib(host.memory_total_bytes)}
                  />
                  <Stat
                    label={t('overview.rootFilesystemUsedTotal')}
                    value={gib(host.root_used_bytes) + ' / ' + gib(host.root_total_bytes)}
                  />
                </div>
              ) : (
                <p>{t('overview.liveHostMeasurementsCouldNotBeVerified')}</p>
              )}
            </Card>
            <Card title={t('overview.configuredChallengeResources')}>
              <div className="stats-grid">
                <Stat label={t('overview.vms')} value={counts.machines} />
                <Stat label={t('overview.configuredVcpus')} value={counts.allocated_cores} />
                <Stat
                  label={t('overview.configuredRam')}
                  value={text(counts.allocated_ram_gb, 'Unknown') + ' GiB'}
                />
                <Stat label={t('overview.availableImages')} value={counts.available_images} />
              </div>
              <p className="muted">{t('capacity.allocationCaveat')}</p>
              <div className="button-row">
                {Object.entries(row(data.lifecycle)).map(([state, count]) => (
                  <Link key={state} href={'/manage-instances?state=' + encodeURIComponent(state)}>
                    {state}: {number(count)}
                  </Link>
                ))}
              </div>
            </Card>
            <Card
              title={t('overview.readyInstancePools')}
              action={
                <Link
                  className={buttonVariants({ variant: 'outline', size: 'sm' })}
                  href="/settings/pools"
                >
                  {t('settings.poolPolicies')}
                </Link>
              }
            >
              <p>{t('pools.manualTargetExplanation')}</p>
              {pools.controls}
              <Grid aria-label={t('overview.readyCopies')} sort={pools.sort} sortBy={pools.sortBy}>
                <GridHeader>
                  {['name', 'ready', 'policy', 'ram'].map((key) => (
                    <GridColumn key={key} id={key} isRowHeader={key === 'name'} allowsSorting>
                      {pools.columnLabel(key)}
                    </GridColumn>
                  ))}
                </GridHeader>
                <GridBody>
                  {pools.items.map((exercise) => (
                    <GridRow key={number(exercise.id)} id={number(exercise.id)}>
                      <GridCell>{text(exercise.name)}</GridCell>
                      <GridCell>{number(exercise.ready_pool)}</GridCell>
                      <GridCell>
                        {truth(exercise.pool_override)
                          ? 'Manual: ' + number(exercise.pool_size)
                          : 'Forecast'}
                      </GridCell>
                      <GridCell>
                        {number(exercise.ram_per_instance)}
                        {' ' + t('authoring.gib')}
                      </GridCell>
                    </GridRow>
                  ))}
                </GridBody>
              </Grid>
            </Card>
          </>
        )}
        {view === 'data' && (
          <>
            <Card
              title={t('overview.trainingDataGovernance')}
              action={
                <Link
                  className={buttonVariants({ variant: 'outline', size: 'sm' })}
                  href="/settings/research"
                >
                  {t('workspace.researchSettings')}
                </Link>
              }
            >
              <div className="stats-grid">
                <Stat label={t('overview.accountPreferences')} value={training.accounts} />
                <Stat label={t('overview.optedOut')} value={training.opted_out} />
                <Stat label={t('overview.eligibleByPreference')} value={training.eligible} />
              </div>
              <p>
                {t('overview.trainingCapture') + ' '}
                <Badge tone="warning">
                  {training.capture_status === 'paused'
                    ? t('research.collectionPaused')
                    : text(training.capture_status, 'unknown')}
                </Badge>
                {' ' + t('overview.trainingExport') + ' '}
                <Badge tone="warning">{text(training.export_status, 'unknown')}</Badge>
              </p>
              {streams.length > 0 && (
                <Table aria-label={t('overview.researchDelivery')}>
                  <TableHeader>
                    <TableRow className="border-line">
                      <TableHead scope="col">{t('research.streams')}</TableHead>
                      <TableHead scope="col" className="text-right">
                        {t('overview.researchReporting')}
                      </TableHead>
                      <TableHead scope="col" className="text-right">
                        {t('overview.researchAssigned')}
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {streams.map((stream) => (
                      <TableRow key={text(stream.kind)} className="border-line">
                        <TableHead scope="row">
                          {t(
                            stream.kind === 'packets' ? 'research.packets' : 'research.hostEvents',
                          )}
                          {stream.collection_enabled === false && (
                            <span className="ml-2 text-muted-foreground">
                              {t('research.collectionPaused')}
                            </span>
                          )}
                        </TableHead>
                        <TableCell className="text-right tabular-nums">
                          {text(stream.reporting_sources)}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {text(stream.assigned_sources)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              {text(training.reason) && <p>{text(training.reason)}</p>}
              <p className="muted">{t('overview.researchReceiptCaveat')}</p>
              <p className="muted">{t('privacy.captureEligibilityCaveat')}</p>
            </Card>
            <Card title={t('overview.administrativeAccess')}>
              <p>
                {number(counts.administrators)}
                {' ' + t('overview.administratorAccessHint')}
              </p>
              <Link className={buttonVariants({ variant: 'outline' })} href="/settings/access">
                {t('overview.manageAccountsAndSessions')}
              </Link>
              <p className="muted">{t('users.authorizationExplanation')}</p>
            </Card>
          </>
        )}
      </ResourceState>
    </>
  );
}

function AttentionPanel() {
  const { t } = useI18n();
  const health = useResource('/api/admin/operations', 30000),
    jobs = useResource('/api/admin/jobs?state=NEEDS_REVIEW', 15000);
  const data = payload(health.data),
    monitoring = row(data.monitoring),
    archive = row(data.archive);
  const failed = rows(monitoring.checks).filter((check) => check.state === 'failed');
  const warnings = rows(monitoring.checks).filter((check) => check.state === 'warning');
  const uncertain = rows(monitoring.checks).filter((check) => check.state === 'unknown');
  return (
    <Card title={t('overview.needsAttention')}>
      <ResourceState {...health}>
        {data.database !== 'ready' && (
          <p className="notice">
            {t('overview.databaseReadinessIsUnverified') + ' '}
            <Link href="/monitoring">{t('overview.inspectHealth')}</Link>
          </p>
        )}
        {truth(data.maintenance) && <p className="notice">{t('overview.maintenanceModeIsOn')}</p>}
        {monitoring.status === 'stale' ||
        !['ok', 'warning', 'failed', 'unknown'].includes(text(monitoring.status)) ? (
          <p className="notice">{t('monitoring.staleEvidenceWarning')}</p>
        ) : (
          <>
            {failed.map((check) => (
              <p key={text(check.id)} className="notice">
                <strong>{text(check.label)}</strong>: {text(check.summary)}{' '}
                <Link href="/monitoring">{t('instances.inspect')}</Link>
              </p>
            ))}
            {warnings.map((check) => (
              <p key={text(check.id)} className="notice">
                <Badge indicator tone="warning">
                  {t('monitoring.warning')}
                </Badge>{' '}
                <strong>{text(check.label)}</strong> {text(check.summary)}{' '}
                <Link href="/monitoring">{t('instances.inspect')}</Link>
              </p>
            ))}
            {!failed.length && !warnings.length && <p>{t('monitoring.noFailedChecks')}</p>}
            {uncertain.length > 0 && (
              <p>
                {uncertain.length}
                {' ' + t('overview.checksNeedVerification') + ' '}
                <Link href="/monitoring">{t('overview.reviewEvidence')}</Link>
              </p>
            )}
          </>
        )}
        {archive.status !== 'success' && (
          <p className="notice">
            {archive.status === 'running'
              ? 'Archive transfer in progress. Delivery is confirmed when the job finishes.'
              : 'Archive delivery: ' + text(archive.status, 'unverified') + '.'}{' '}
            <Link href="/monitoring">{t('overview.inspectBackupAndArchiveStatus')}</Link>
          </p>
        )}
      </ResourceState>
      <ResourceState {...jobs}>
        {rows(payload(jobs.data).jobs)
          .filter((job) => job.state === 'NEEDS_REVIEW')
          .map((job) => (
            <p key={text(job.id)} className="notice">
              {t('overview.operation') + ' '}
              {text(job.action)}
              {' ' + t('overview.requiresReconciliation') + ' '}
              <Link
                href={`/operations?tab=jobs&scope=${text(job.scope)}&resource=${number(job.resource)}`}
              >
                {t('instances.inspect') + ' '}
                {text(job.scope)} {number(job.resource)}
              </Link>
            </p>
          ))}
      </ResourceState>
    </Card>
  );
}
