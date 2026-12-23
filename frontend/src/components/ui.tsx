import { Badge as ShadcnBadge } from './shadcn/primitives/badge';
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
import { Button } from './shadcn/primitives/button';
import { FieldFrame } from './shadcn/Controls.tsx';
import { DialogSurface } from './shadcn/DialogSurface.tsx';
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
        <p className="eyebrow">{eyebrow ?? t('common.yourWorkspace')}</p>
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
        <div className="notice error" role="alert">
          <span className="notice-mark" aria-hidden="true">
            !
          </span>
          <span>{notice(error)}</span>
        </div>
      )}
      {message && (
        <div className="notice success" role="status">
          <span className="notice-mark" aria-hidden="true">
            ✓
          </span>
          <span>{notice(message)}</span>
        </div>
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
        <span className="spinner" aria-hidden="true" />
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
    <div className="empty">
      <span className="empty-icon" aria-hidden="true">
        ◇
      </span>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
    </div>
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
    <section className={`card ${className}`}>
      {title && (
        <div className="card-heading">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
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
      {(id) => <input {...props} aria-labelledby={id} />}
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
      {(id) => <textarea rows={4} {...props} aria-labelledby={id} />}
    </FieldFrame>
  );
}
export function Select({
  label,
  options,
  size,
  className,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & {
  label: string;
  options: (string | [string, string])[];
}) {
  const { optionLabel } = useI18n();
  return (
    <FieldFrame label={label} required={props.required}>
      {(id) => (
        <select {...props} className={className} size={size} aria-labelledby={id}>
          {options.map((option) => {
            const [value, name] = Array.isArray(option) ? option : [option, optionLabel(option)];
            return (
              <option key={value} value={value}>
                {name}
              </option>
            );
          })}
        </select>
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
  const { t } = useI18n();
  const total = totalPages === undefined ? undefined : Math.max(1, totalPages);
  const numbers =
    total === undefined
      ? []
      : total <= 5
        ? Array.from({ length: total }, (_, index) => index + 1)
        : [...new Set([1, page - 1, page, page + 1, total])]
            .filter((value) => value >= 1 && value <= total)
            .sort((a, b) => a - b);
  return (
    <nav className="pager" aria-label={t('common.pagination')}>
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="secondary small"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
      >
        {previousLabel ?? t('common.previous')}
      </Button>
      <span className="pager-summary">
        {t('common.page')} {page}
        {total !== undefined && ` ${t('common.of')} ${total}`}
      </span>
      {numbers.length > 1 && (
        <div className="pager-numbers">
          {numbers.map((value, index) => (
            <span key={value}>
              {index > 0 && value - numbers[index - 1] > 1 && <span aria-hidden="true">…</span>}
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="secondary small pager-number"
                aria-label={`${t('common.page')} ${value}`}
                aria-current={page === value ? 'page' : undefined}
                onClick={() => onPage(value)}
              >
                {value}
              </Button>
            </span>
          ))}
        </div>
      )}
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="secondary small"
        disabled={total === undefined ? !hasNext : page >= total}
        onClick={() => onPage(page + 1)}
      >
        {nextLabel ?? t('common.next')}
      </Button>
    </nav>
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
