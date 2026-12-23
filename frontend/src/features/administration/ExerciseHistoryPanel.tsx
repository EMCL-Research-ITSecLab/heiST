import { Button } from '../../components/shadcn/primitives/button';
import { useI18n } from '../../lib/i18n.tsx';
import { useState } from 'react';
import { Badge, Card, Confirm, Field, Notice, ResourceState } from '../../components/ui.tsx';
import { NetworkPreview } from '../../components/NetworkPreview.tsx';
import { request } from '../../lib/api.ts';
import { date, number, payload, row, rows, text, truth } from '../../lib/data.ts';
import { Link, useRouter } from '../../lib/router.tsx';
import { useAction, useResource } from '../../lib/state.tsx';
import { useTableView } from '../../lib/useTableView.tsx';
import {
  Grid,
  GridBody,
  GridCell,
  GridColumn,
  GridHeader,
  GridRow,
} from '../../components/shadcn/DataTable.tsx';

export function ExerciseHistoryPanel({ identifier, name }: { identifier: number; name: string }) {
  const { t } = useI18n();
  const resource = useResource('/api/admin/challenges/' + identifier + '/revisions'),
    data = payload(resource.data),
    action = useAction(),
    router = useRouter();
  const [selected, setSelected] = useState<number | null>(null),
    [clone, setClone] = useState<number | null>(null),
    [draftName, setDraftName] = useState('');
  const revisions = useTableView(
    rows(data.revisions),
    [
      { key: 'revision', label: t('audit.revision'), value: (item) => number(item.id) },
      { key: 'recorded', label: t('authoring.recorded'), value: (item) => text(item.recorded_at) },
      { key: 'actor', label: t('audit.administrator'), value: (item) => text(item.actor) },
      {
        key: 'state',
        label: t('common.labels.state'),
        value: (item) => (truth(item.is_active) ? t('common.published') : t('common.inactive')),
      },
      {
        key: 'definition',
        label: t('authoring.definition'),
        value: (item) =>
          `${number(item.machines)} ${number(item.networks)} ${text(item.fingerprint)}`,
      },
    ],
    '',
    { loadedRowsOnly: truth(data.has_more) },
  );
  return (
    <Card title={t('authoring.history.title', { name })}>
      <Notice error={action.error} message={action.message} />
      <p>{t('authoring.history.snapshotExplanation')}</p>
      <Button
        variant="outline"
        className="secondary"
        disabled={action.busy}
        onClick={() =>
          void action.run(
            () =>
              request('/api/admin/challenges/' + identifier + '/revisions', {
                method: 'POST',
                body: {},
              }),
            resource.reload,
          )
        }
      >
        {t('authoring.recordCurrentRevision')}
      </Button>
      <ResourceState {...resource}>
        {truth(data.has_more) && (
          <p className="notice">{t('authoring.showingTheLatest50Configurations')}</p>
        )}
        {rows(data.revisions).length ? (
          <div>
            {revisions.controls}
            <Grid
              aria-label={t('authoring.exerciseConfigurationHistory')}
              sort={revisions.sort}
              sortBy={revisions.sortBy}
            >
              <GridHeader>
                {['revision', 'recorded', 'actor', 'state', 'definition'].map((key) => (
                  <GridColumn key={key} id={key} isRowHeader={key === 'revision'} allowsSorting>
                    {revisions.columnLabel(key)}
                  </GridColumn>
                ))}
                <GridColumn id="actions">{t('common.labels.actions')}</GridColumn>
              </GridHeader>
              <GridBody>
                {revisions.items.map((revision) => (
                  <GridRow key={number(revision.id)} id={number(revision.id)}>
                    <GridCell>#{number(revision.id)}</GridCell>
                    <GridCell>{date(revision.recorded_at)}</GridCell>
                    <GridCell>{text(revision.actor, 'Deleted account')}</GridCell>
                    <GridCell>
                      <Badge>
                        {truth(revision.is_active) ? t('common.published') : t('common.inactive')}
                      </Badge>
                    </GridCell>
                    <GridCell>
                      {number(revision.machines)}
                      {' ' + t('authoring.vms') + ' '}
                      {number(revision.networks)}
                      {' ' + t('authoring.networksLabel')}
                      <small>
                        {t('authoring.sha256') + ' '}
                        <code>{text(revision.fingerprint)}</code>
                      </small>
                    </GridCell>
                    <GridCell>
                      <div className="button-row">
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => setSelected(number(revision.id))}
                        >
                          {t('authoring.inspectRevision')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="secondary small"
                          onClick={() => {
                            action.clear();
                            setClone(number(revision.id));
                            setDraftName((name + ' copy').slice(0, 100));
                          }}
                        >
                          {t('authoring.cloneAsDraft')}
                        </Button>
                      </div>
                    </GridCell>
                  </GridRow>
                ))}
              </GridBody>
            </Grid>
          </div>
        ) : (
          <p>{t('authoring.history.emptyDescription')}</p>
        )}
      </ResourceState>
      {selected && <RevisionDetails key={selected} identifier={identifier} revision={selected} />}
      {clone && (
        <Confirm
          title={t('authoring.cloneConfigurationAsDraft')}
          confirm={t('authoring.cloneDraft')}
          busy={action.busy}
          disabled={!draftName.trim()}
          onClose={() => setClone(null)}
          onConfirm={() =>
            void action.run(
              () =>
                request(`/api/admin/challenges/${identifier}/revisions/${clone}/clone`, {
                  method: 'POST',
                  body: { name: draftName },
                }),
              (result) => {
                setClone(null);
                router.navigate('/manage-ctf?exercise=' + number(result.id));
                resource.reload();
              },
            )
          }
        >
          <Notice error={action.error} />
          <p>{t('authoring.clone.explanation')}</p>
          <Field
            label={t('authoring.newDraftName')}
            value={draftName}
            maxLength={100}
            onChange={(event) => setDraftName(event.target.value)}
          />
        </Confirm>
      )}
    </Card>
  );
}

function RevisionDetails({ identifier, revision }: { identifier: number; revision: number }) {
  const { t } = useI18n();
  const resource = useResource(`/api/admin/challenges/${identifier}/revisions/${revision}`),
    definition = row(payload(resource.data).definition);
  const machines = rows(definition.vms),
    networks = rows(definition.subnets);
  const machineTable = useTableView(machines, [
    { key: 'vm', label: t('monitoring.vm'), value: (item) => text(item.name) },
    { key: 'image', label: t('authoring.image'), value: (item) => text(item.ova_name) },
    {
      key: 'resources',
      label: t('common.labels.resources'),
      value: (item) => number(item.cores) * 1000 + number(item.ram_gb),
    },
    { key: 'domain', label: t('authoring.domain'), value: (item) => text(item.domain_name) },
  ]);
  return (
    <ResourceState {...resource}>
      <Card title={t('authoring.history.revisionTitle', { id: revision })}>
        <p>
          {text(definition.name)} · {text(definition.category)} · {text(definition.difficulty)}
        </p>
        <p>{text(definition.description)}</p>
        {machineTable.controls}
        <Grid
          aria-label={t('authoring.sections.machines')}
          sort={machineTable.sort}
          sortBy={machineTable.sortBy}
        >
          <GridHeader>
            {['vm', 'image', 'resources', 'domain'].map((key) => (
              <GridColumn key={key} id={key} isRowHeader={key === 'vm'} allowsSorting>
                {machineTable.columnLabel(key)}
              </GridColumn>
            ))}
          </GridHeader>
          <GridBody>
            {machineTable.items.map((vm) => (
              <GridRow key={text(vm.name)} id={text(vm.name)}>
                <GridCell>{text(vm.name)}</GridCell>
                <GridCell>
                  {text(vm.ova_name)} · #{number(vm.artifact_id)}
                </GridCell>
                <GridCell>
                  {number(vm.cores)}
                  {' ' + t('authoring.vcpu') + ' '}
                  {number(vm.ram_gb)}
                  {' ' + t('authoring.gib')}
                </GridCell>
                <GridCell>{text(vm.domain_name, 'None')}</GridCell>
              </GridRow>
            ))}
          </GridBody>
        </Grid>
        <NetworkPreview
          machines={machines.map((vm) => ({ key: text(vm.name), name: text(vm.name) }))}
          networks={networks.map((network) => ({
            key: text(network.name),
            name: text(network.name),
            accessible: truth(network.accessible),
            dmz: truth(network.dmz),
            machines: Array.isArray(network.attached_vms)
              ? network.attached_vms.map((value) => text(value))
              : [],
          }))}
        />
        <p>
          {rows(definition.flags).length}
          {' ' + t('authoring.flagsLabel') + ' '}
          {rows(definition.hints).length}
          {' ' + t('authoring.hintsFlagValuesAreNotDisplayedInThisHistory')}
        </p>
        <Link href={'/manage-instances?template_id=' + identifier}>
          {t('authoring.inspectCurrentInstances')}
        </Link>
      </Card>
    </ResourceState>
  );
}
