import { Button } from '../../components/shadcn/primitives/button';
import { Pager } from '../../components/ui.tsx';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import { Card, ResourceState } from '../../components/ui.tsx';
import { timestamp, number, payload, rows, text, truth } from '../../lib/data.ts';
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
} from '../../components/shadcn/DataTable.tsx';

export function AdministratorAuditPanel() {
  const { t } = useI18n();
  const [page, setPage] = useState(1),
    resource = useResource('/api/admin/audit?page=' + page, 15000),
    data = payload(resource.data);
  const events = useTableView(
    rows(data.events),
    [
      { key: 'time', label: t('common.labels.time'), value: (item) => text(item.recorded_at) },
      { key: 'actor', label: t('audit.administrator'), value: (item) => text(item.actor) },
      { key: 'action', label: t('common.labels.action'), value: (item) => text(item.action) },
      {
        key: 'exercise',
        label: t('common.labels.exercise'),
        value: (item) => number(item.resource_id),
      },
      {
        key: 'revision',
        label: t('audit.revision'),
        value: (item) => (item.revision_id == null ? null : number(item.revision_id)),
      },
    ],
    '',
    { loadedRowsOnly: true },
  );
  return (
    <Card
      title={t('audit.exerciseAdministrationAudit')}
      action={
        <Button variant="outline" size="sm" className="secondary small" onClick={resource.reload}>
          {t('audit.refreshAudit')}
        </Button>
      }
    >
      <p className="muted">{t('audit.retentionExplanation')}</p>
      <ResourceState {...resource}>
        {events.controls}
        <Grid
          aria-label={t('audit.exerciseAdministrationAudit')}
          sort={events.sort}
          sortBy={events.sortBy}
        >
          <GridHeader>
            {['time', 'actor', 'action', 'exercise', 'revision'].map((key) => (
              <GridColumn key={key} id={key} isRowHeader={key === 'time'} allowsSorting>
                {events.columnLabel(key)}
              </GridColumn>
            ))}
          </GridHeader>
          <GridBody>
            {events.items.map((event) => (
              <GridRow key={number(event.id)} id={number(event.id)}>
                <GridCell>{timestamp(event.recorded_at)}</GridCell>
                <GridCell>{text(event.actor, 'Deleted account')}</GridCell>
                <GridCell>{text(event.action)}</GridCell>
                <GridCell>
                  <Link href={'/manage-ctf?exercise=' + number(event.resource_id)}>
                    #{number(event.resource_id)}
                  </Link>
                </GridCell>
                <GridCell>{event.revision_id ? '#' + number(event.revision_id) : 'None'}</GridCell>
              </GridRow>
            ))}
          </GridBody>
        </Grid>
        {!rows(data.events).length && <p>{t('audit.emptyEvents')}</p>}
        <Pager
          page={page}
          hasNext={truth(data.has_more)}
          onPage={setPage}
          previousLabel={t('audit.previousAuditPage')}
          nextLabel={t('audit.nextAuditPage')}
        />
      </ResourceState>
    </Card>
  );
}
