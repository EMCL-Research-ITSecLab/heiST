import { useState, type FormEvent } from 'react';
import { Button } from '@/components/ui/button';
import { Field, FieldDescription, FieldLabel } from '@/components/ui/field';
import { Input } from '@/components/ui/input';
import { Badge, Card, Empty, Notice, ResourceState } from '../../components/ui';
import { TableFilterInput, TableFilterSelect } from '../../components/TableFilters';
import { request } from '../../lib/api';
import { payload } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import { useAction, useResource } from '../../lib/state';

type InstallerField = {
  name: string;
  label: string;
  description: string;
  kind: string;
  secret: boolean;
  configured?: boolean;
  value?: string;
  source: 'installer' | 'default' | 'draft';
  pending: boolean;
};
type InstallerSection = { id: string; title: string; fields: InstallerField[] };
type InstallationDraft = { revision: number; sections: InstallerSection[] };
type Edits = Record<string, string | null>;

const endpoint = '/api/admin/settings/installation';

export function InstallationSettings() {
  const { t } = useI18n();
  const resource = useResource(endpoint);
  const action = useAction();
  const [search, setSearch] = useState('');
  const [sectionId, setSectionId] = useState('');
  const [edits, setEdits] = useState<Edits>({});
  const [saved, setSaved] = useState<InstallationDraft | null>(null);
  const draft = saved ?? (payload(resource.data) as Partial<InstallationDraft>);
  const sections = draft.sections ?? [];
  const query = search.trim().toLowerCase();
  const visible = sections
    .filter((section) => !sectionId || section.id === sectionId)
    .map((section) => ({
      ...section,
      fields: section.fields.filter((field) =>
        [field.name, field.label, field.description].some((value) =>
          value.toLowerCase().includes(query),
        ),
      ),
    }))
    .filter((section) => section.fields.length);
  const count = Object.keys(edits).length;

  function edit(field: InstallerField, value: string | null) {
    setEdits((current) => {
      const next = { ...current };
      if (value === field.value || (field.secret && value === '')) delete next[field.name];
      else next[field.name] = value;
      return next;
    });
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!count || typeof draft.revision !== 'number') return;
    void action.run(
      () =>
        request(endpoint, { method: 'PUT', body: { revision: draft.revision, changes: edits } }),
      (response) => {
        setSaved(payload(response) as InstallationDraft);
        setEdits({});
      },
    );
  }

  return (
    <form onSubmit={save} className="space-y-4">
      <Card title={t('settings.installationDraft')}>
        <p>{t('settings.installationDraftHint')}</p>
        <div className="filter-bar">
          <TableFilterInput
            label={t('settings.findInstallationSetting')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <TableFilterSelect
            label={t('settings.installationSection')}
            value={sectionId}
            options={[
              ['', t('common.all')],
              ...sections.map((section): [string, string] => [section.id, section.title]),
            ]}
            onChange={(event) => setSectionId(event.target.value)}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={!count || action.busy || resource.loading}>
            {t('settings.saveInstallationDraft')}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={!count || action.busy}
            onClick={() => setEdits({})}
          >
            {t('settings.discardInstallationEdits')}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={action.busy || resource.loading}
            onClick={() => {
              setSaved(null);
              resource.reload();
            }}
          >
            {t('common.actions.refresh')}
          </Button>
          <span className="text-sm text-muted-foreground" role="status">
            {t('settings.installationEditCount', { count })}
          </span>
        </div>
      </Card>
      <Notice error={action.error} message={action.message} />
      <ResourceState {...resource}>
        {visible.length ? (
          visible.map((section) => (
            <Card key={section.id} title={section.title}>
              <div className="grid gap-5 md:grid-cols-2">
                {section.fields.map((field) => {
                  const value = edits[field.name];
                  const id = 'installation-' + field.name;
                  const resetting = value === null;
                  return (
                    <Field key={field.name}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
                        <Badge>
                          {t(
                            resetting
                              ? 'settings.installationResetPending'
                              : field.pending
                                ? 'settings.installationPending'
                                : field.source === 'default'
                                  ? 'settings.installationDefault'
                                  : 'settings.installationInstaller',
                          )}
                        </Badge>
                      </div>
                      <FieldDescription id={id + '-help'}>
                        <code>{field.name}</code> {field.description}
                      </FieldDescription>
                      <Input
                        id={id}
                        aria-describedby={id + '-help'}
                        type={field.secret ? 'password' : 'text'}
                        inputMode={['integer', 'port'].includes(field.kind) ? 'numeric' : undefined}
                        autoComplete={field.secret ? 'new-password' : 'off'}
                        disabled={resetting || action.busy}
                        value={value ?? (field.secret ? '' : (field.value ?? ''))}
                        maxLength={1024}
                        placeholder={
                          field.secret
                            ? t(
                                field.configured
                                  ? 'settings.installationSecretStored'
                                  : 'settings.installationSecretUnset',
                              )
                            : undefined
                        }
                        onChange={(event) => edit(field, event.target.value)}
                      />
                      {field.pending && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="self-start"
                          disabled={action.busy}
                          onClick={() => {
                            if (resetting) {
                              setEdits(({ [field.name]: _removed, ...others }) => others);
                            } else {
                              edit(field, null);
                            }
                          }}
                        >
                          {t(
                            resetting
                              ? 'settings.undoInstallationReset'
                              : 'settings.resetInstallationSetting',
                          )}
                        </Button>
                      )}
                    </Field>
                  );
                })}
              </div>
            </Card>
          ))
        ) : (
          <Empty title={t('settings.noInstallationSettings')} />
        )}
      </ResourceState>
    </form>
  );
}
