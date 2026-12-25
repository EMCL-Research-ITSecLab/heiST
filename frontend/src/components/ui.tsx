import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  Card as ShadcnCard,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import {
  Empty as ShadcnEmpty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from '@/components/ui/empty';
import { Input } from '@/components/ui/input';
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select';
import { TablePagination } from './TablePagination';
import { Spinner } from '@/components/ui/spinner';
import { Textarea } from '@/components/ui/textarea';
import { Badge as ShadcnBadge } from '@/components/ui/badge';
import { useI18n } from '../lib/i18n.tsx';
import {
  useEffect,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react';
import { date, image, number, text, type Row } from '../lib/data.ts';
import { Link } from '../lib/router.tsx';
import { Button } from '@/components/ui/button';
import { FieldFrame } from './Controls.tsx';
import { DialogSurface } from './DialogSurface.tsx';
export function PageTitle({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  const { t } = useI18n();
  useEffect(() => {
    document.title = `${title} · heiST`;
  }, [title]);
  return (
    <header className="page-title">
      <div>
        {eyebrow !== '' && <p className="eyebrow">{eyebrow ?? t('common.yourWorkspace')}</p>}
        <h1>{title}</h1>
        {description && <p className="lede">{description}</p>}
      </div>
      {action}
    </header>
  );
}
export function Notice({ error, message }: { error?: string; message?: string }) {
  const { notice } = useI18n();
  return (
    <>
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{notice(error)}</AlertDescription>
        </Alert>
      )}
      {message && (
        <Alert role="status">
          <AlertDescription>{notice(message)}</AlertDescription>
        </Alert>
      )}
    </>
  );
}
export function ResourceState({
  loading,
  error,
  reload,
  children,
}: {
  loading: boolean;
  error: string;
  reload: () => void;
  children: ReactNode;
}) {
  const { t } = useI18n();
  if (loading)
    return (
      <div className="loading" role="status">
        <Spinner aria-hidden="true" />
        {t('common.loadingYourWorkspace')}
      </div>
    );
  if (error)
    return (
      <div className="empty" role="alert">
        <h2>{t('common.weCouldnTLoadThisPage')}</h2>
        <p>{error}</p>
        <Button type="button" onClick={reload}>
          {t('routing.tryAgain')}
        </Button>
      </div>
    );
  return <>{children}</>;
}
export function Empty({
  title = 'Nothing here yet',
  children,
}: {
  title?: string;
  children?: ReactNode;
}) {
  return (
    <ShadcnEmpty>
      <EmptyHeader>
        <EmptyTitle>
          <h2>{title}</h2>
        </EmptyTitle>
        {children && <EmptyDescription>{children}</EmptyDescription>}
      </EmptyHeader>
    </ShadcnEmpty>
  );
}
export function Card({
  title,
  children,
  action,
  className = '',
}: {
  title?: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <ShadcnCard className={`mb-5 min-w-0 ${className}`}>
      {title && (
        <CardHeader>
          <CardTitle>
            <h2>{title}</h2>
          </CardTitle>
          {action && <CardAction>{action}</CardAction>}
        </CardHeader>
      )}
      <CardContent className="min-w-0">{children}</CardContent>
    </ShadcnCard>
  );
}
export function Stat({ label, value, detail }: { label: string; value: unknown; detail?: string }) {
  return (
    <div className="stat heist-metric">
      <span>{label}</span>
      <strong>{text(value, '—')}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}
export function Badge({
  children,
  tone = '',
  indicator = false,
}: {
  children: ReactNode;
  tone?: string;
  indicator?: boolean;
}) {
  const { optionLabel } = useI18n();
  return (
    <ShadcnBadge variant="secondary" className={`badge ${tone}`}>
      {indicator && <span aria-hidden="true">●</span>}
      {typeof children === 'string' ? optionLabel(children) : children}
    </ShadcnBadge>
  );
}
export function Field({
  label,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
}) {
  return (
    <FieldFrame label={label} required={props.required}>
      {(id, labelId) => <Input {...props} id={id} aria-labelledby={labelId} />}
    </FieldFrame>
  );
}
export function Area({
  label,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
}) {
  return (
    <FieldFrame label={label} required={props.required}>
      {(id, labelId) => <Textarea rows={4} {...props} id={id} aria-labelledby={labelId} />}
    </FieldFrame>
  );
}
export function Select({
  label,
  options,
  ...props
}: Omit<SelectHTMLAttributes<HTMLSelectElement>, 'size'> & {
  label: string;
  options: (string | [string, string])[];
}) {
  const { optionLabel } = useI18n();
  return (
    <FieldFrame label={label} required={props.required}>
      {(id, labelId) => (
        <NativeSelect {...props} id={id} aria-labelledby={labelId}>
          {options.map((option) => {
            const [value, name] = Array.isArray(option) ? option : [option, optionLabel(option)];
            return (
              <NativeSelectOption key={value} value={value}>
                {name}
              </NativeSelectOption>
            );
          })}
        </NativeSelect>
      )}
    </FieldFrame>
  );
}
export function Pager({
  page,
  totalPages,
  hasNext,
  onPage,
  previousLabel,
  nextLabel,
}: {
  page: number;
  totalPages?: number;
  hasNext?: boolean;
  onPage: (page: number) => void;
  previousLabel?: string;
  nextLabel?: string;
}) {
  const total = totalPages === undefined ? undefined : Math.max(1, totalPages);
  return (
    <TablePagination
      page={page}
      totalPages={total}
      onPage={onPage}
      onPrevious={page > 1 ? () => onPage(page - 1) : undefined}
      onNext={(total === undefined ? hasNext : page < total) ? () => onPage(page + 1) : undefined}
      previousLabel={previousLabel}
      nextLabel={nextLabel}
    />
  );
}

export function Confirm({
  title,
  children,
  confirm,
  onClose,
  onConfirm,
  busy = false,
  disabled = false,
}: {
  title: string;
  children: ReactNode;
  confirm: string;
  onClose: () => void;
  onConfirm: () => void;
  busy?: boolean;
  disabled?: boolean;
}) {
  const { t } = useI18n();
  return (
    <DialogSurface title={title} onClose={onClose} busy={busy}>
      {children}
      <div className="button-row dialog-actions">
        <Button
          type="button"
          variant="outline"
          className="secondary"
          disabled={busy}
          onClick={onClose}
        >
          {t('common.actions.cancel')}
        </Button>
        <Button
          type="button"
          variant="destructive"
          className="danger"
          disabled={busy || disabled}
          onClick={onConfirm}
        >
          {busy ? t('common.working') : confirm}
        </Button>
      </div>
    </DialogSurface>
  );
}
export function ChallengeCard({ challenge }: { challenge: Row }) {
  const { t } = useI18n();
  return (
    <Link className="challenge-card" href={`/challenge?id=${number(challenge.id)}`}>
      <div className="challenge-image">
        <img
          src={image(challenge.image_path)}
          alt=""
          loading="lazy"
          onError={(e) => {
            e.currentTarget.style.display = 'none';
          }}
        />
        <span>{text(challenge.category, 'LAB').slice(0, 3).toUpperCase()}</span>
      </div>
      <div className="challenge-card-body">
        <div className="spread">
          <Badge>{text(challenge.category, 'misc')}</Badge>
          <Badge tone={text(challenge.difficulty)}>{text(challenge.difficulty)}</Badge>
        </div>
        <h3>{text(challenge.name)}</h3>
        <p>{text(challenge.description)}</p>
        <div className="challenge-footer">
          <span>
            {number(challenge.solved_count ?? challenge.solve_count)}
            {' ' + t('common.solves')}
          </span>
          <strong>{t('common.openLab')}</strong>
        </div>
      </div>
    </Link>
  );
}
export function ActivityList({ items }: { items: Row[] }) {
  const { t } = useI18n();
  return items.length ? (
    <ol className="list activity-timeline">
      {items.map((item, index) => (
        <li className="list-item" key={text(item.id, String(index))}>
          <span className="activity-dot" aria-hidden="true" />
          <div>
            <strong>{text(item.title ?? item.challenge ?? item.item_name ?? item.name)}</strong>
            <p>{text(item.description ?? item.category ?? item.status)}</p>
          </div>
          <small>{text(item.time_ago) || date(item.created_at ?? item.started_at)}</small>
        </li>
      ))}
    </ol>
  ) : (
    <Empty title={t('common.yourNextInvestigationStartsHere')}>
      {t('common.exploreAChallengeToBeginBuildingYourActivityHistory')}
    </Empty>
  );
}
