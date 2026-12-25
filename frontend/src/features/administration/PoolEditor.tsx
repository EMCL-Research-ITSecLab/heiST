import { Button, buttonVariants } from '@/components/ui/button';
import { CheckboxField } from '../../components/Controls';
import { Card, Field, Notice, ResourceState } from '../../components/ui';
import { request } from '../../lib/api';
import { number, payload, text, truth, type Row } from '../../lib/data';
import { useI18n } from '../../lib/i18n';
import { Link } from '../../lib/router';
import { useAction, useResource } from '../../lib/state';
import { useState } from 'react';

export function PoolEditor({ identifier }: { identifier: string }) {
  const { t } = useI18n();
  const [saved, setSaved] = useState(false);
  const resource = useResource('/api/admin/pools/' + identifier);
  const policy = payload(resource.data);
  return (
    <>
      {saved && <Notice message={t('settings.poolSaved')} />}
      <ResourceState {...resource}>
        <PoolForm
          key={identifier + ':' + text(policy.pool_revision)}
          identifier={identifier}
          policy={policy}
          refresh={() => {
            setSaved(true);
            resource.reload();
          }}
        />
      </ResourceState>
    </>
  );
}

function PoolForm({
  identifier,
  policy,
  refresh,
}: {
  identifier: string;
  policy: Row;
  refresh: () => void;
}) {
  const { t } = useI18n();
  const action = useAction();
  const savedSize = text(policy.pool_size, '6');
  const savedManual = truth(policy.pool_override);
  const [size, setSize] = useState(savedSize);
  const [manual, setManual] = useState(savedManual);
  const active =
    truth(policy.is_active) && truth(policy.ready_to_launch) && !truth(policy.marked_for_deletion);
  const requestedSize = manual ? Number(size) : Number(savedSize);
  const valid =
    (!manual || size.trim() !== '') &&
    Number.isInteger(requestedSize) &&
    requestedSize >= 0 &&
    requestedSize <= 10;

  return (
    <Card title={text(policy.name, t('pools.configureReadyInstancePool'))}>
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (!valid) return;
          void action.run(
            () =>
              request('/api/admin/pools/' + identifier, {
                method: 'POST',
                body: {
                  size: requestedSize,
                  enabled: manual,
                  expected_revision: number(policy.pool_revision),
                },
              }),
            refresh,
          );
        }}
      >
        <p className="m-0">
          {number(policy.ready_pool)} {t('pools.readyCopies')}
        </p>
        <CheckboxField
          label={t('pools.useAManualPoolTarget')}
          checked={manual}
          onCheckedChange={setManual}
        />
        <Field
          label={t('overview.readyCopies')}
          type="number"
          min={0}
          max={10}
          value={size}
          disabled={!manual}
          onChange={(event) => setSize(event.target.value)}
        />
        <p className="m-0">
          {manual
            ? t('pools.manualCapacityEstimate', {
                count: number(size),
                ram: number(size) * number(policy.ram_per_instance),
              })
            : t('pools.forecastHint')}
        </p>
        {!active && <p className="m-0">{t('pools.stagedPolicyExplanation')}</p>}
        <p className="m-0 text-muted-foreground">{t('pools.drainHint')}</p>
        <Notice error={action.error} />
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            disabled={
              !valid ||
              action.busy ||
              (manual === savedManual && requestedSize === Number(savedSize))
            }
          >
            {t('pools.savePoolPolicy')}
          </Button>
          <Link className={buttonVariants({ variant: 'outline' })} href="/settings/pools">
            {t('settings.poolPolicies')}
          </Link>
        </div>
      </form>
    </Card>
  );
}
