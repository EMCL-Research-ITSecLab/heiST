import { TableFilterSelect } from '../../components/TableFilters';
import { Button } from '@/components/ui/button';
import { Pager } from '../../components/ui.tsx';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import { Badge, Card, Empty, ResourceState } from '../../components/ui.tsx';
import { timestamp, number, payload, rows, text, truth } from '../../lib/data.ts';
import { useResource } from '../../lib/state.tsx';
import { Link, useRouter } from '../../lib/router.tsx';
import { OperationHistoryPanel } from './OperationHistoryPanel.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/DataTable.tsx';

export function OperationJournalPanel() {
  const { t } = useI18n();
  const router = useRouter(),
    query = new URLSearchParams(router.location.split('?')[1]);
  const scope = query.get('scope') ?? '',
    identifier = number(query.get('resource'));
  const [state, setState] = useState('all');
  const [page, setPage] = useState(1);
  const resource = useResource(
    '/api/admin/jobs?' + new URLSearchParams({ state, page: String(page) }),
    15000,
  );
  const data = payload(resource.data);
  const jobs = useTableView(
    rows(data.jobs),
    [
      { key: 'scope', label: t('common.labels.scope'), value: (item) => text(item.scope) },
      { key: 'resource', label: t('instances.resource'), value: (item) => number(item.resource) },
      { key: 'action', label: t('common.labels.action'), value: (item) => text(item.action) },
      { key: 'state', label: t('common.labels.state'), value: (item) => text(item.state) },
      { key: 'stage', label: t('operations.stage'), value: (item) => text(item.stage) },
      { key: 'started', label: t('operations.started'), value: (item) => text(item.started) },
    ],
    '',
    { loadedRowsOnly: true },
  );
  return (
    <>
      <Card
        title={t('operations.recordedOperations')}
        action={
          <Button variant="outline" size="sm" className="secondary small" onClick={resource.reload}>
            {t('operations.refreshOperations')}
          </Button>
        }
      >
        <TableFilterSelect
          label={t('operations.operationState')}
          value={state}
          options={[
            'all',
            'QUEUED',
            'RUNNING',
            'NEEDS_REVIEW',
            'SUCCEEDED',
            'REJECTED',
            'RESOLVED',
            'UNAVAILABLE',
            'CANCELLED',
          ]}
          onChange={(event) => {
            setState(event.target.value);
            setPage(1);
          }}
        />
        <ResourceState {...resource}>
          {truth(data.truncated) && <p className="notice">{t('operations.registryScanLimit')}</p>}
          {jobs.controls}
          {rows(data.jobs).length ? (
            <Grid aria-label={t('common.jobs')} sort={jobs.sort} sortBy={jobs.sortBy}>
              <GridHeader>
                {['scope', 'resource', 'action', 'state', 'stage', 'started'].map((key) => (
                  <GridColumn key={key} id={key} isRowHeader={key === 'scope'} allowsSorting>
                    {jobs.columnLabel(key)}
                  </GridColumn>
                ))}
                <GridColumn id="actions">{t('authoring.history')}</GridColumn>
              </GridHeader>
              <GridBody>
                {jobs.items.map((job) => (
                  <GridRow
                    key={text(job.id) || text(job.scope) + ':' + number(job.resource)}
                    id={text(job.id) || text(job.scope) + ':' + number(job.resource)}
                  >
                    <GridCell>{text(job.scope)}</GridCell>
                    <GridCell>{number(job.resource)}</GridCell>
                    <GridCell>{text(job.action)}</GridCell>
                    <GridCell>
                      <Badge tone={job.state === 'NEEDS_REVIEW' ? 'warning' : ''}>
                        {text(job.state)}
                      </Badge>
                    </GridCell>
                    <GridCell>{text(job.stage, 'Not recorded').replaceAll('_', ' ')}</GridCell>
                    <GridCell>{timestamp(job.started)}</GridCell>
                    <GridCell>
                      <Link
                        href={`/operations?tab=jobs&scope=${text(job.scope)}&resource=${number(job.resource)}`}
                      >
                        {t('instances.inspect')}
                      </Link>
                    </GridCell>
                  </GridRow>
                ))}
              </GridBody>
            </Grid>
          ) : (
            <Empty title={t('operations.noMatchingOperations')} />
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
      {['user', 'template', 'pool', 'artifact', 'instance'].includes(scope) && identifier > 0 && (
        <OperationHistoryPanel key={scope + identifier} scope={scope} identifier={identifier} />
      )}
    </>
  );
}
