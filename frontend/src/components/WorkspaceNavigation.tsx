import { Fragment } from 'react';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { Button } from '@/components/ui/button';
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb';

export type WorkspaceLink = { href: string; label: string };

export function WorkspaceBreadcrumbs({
  parents,
  current,
}: {
  parents: WorkspaceLink[];
  current: string;
}) {
  const { t } = useI18n();
  return (
    <Breadcrumb aria-label={t('workspace.breadcrumb')} className="mb-4">
      <BreadcrumbList>
        {parents.map(({ href, label }) => (
          <Fragment key={href}>
            <BreadcrumbItem className="min-w-0">
              <BreadcrumbLink className="[overflow-wrap:anywhere]" render={<Link href={href} />}>
                {label}
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
          </Fragment>
        ))}
        <BreadcrumbItem className="min-w-0">
          <BreadcrumbPage className="[overflow-wrap:anywhere]">{current}</BreadcrumbPage>
        </BreadcrumbItem>
      </BreadcrumbList>
    </Breadcrumb>
  );
}

export function WorkspaceSections({
  links,
  current,
  ariaLabel,
}: {
  links: WorkspaceLink[];
  current: string;
  ariaLabel?: string;
}) {
  const { t } = useI18n();
  return (
    <nav
      aria-label={ariaLabel ?? t('workspace.sections')}
      className="mb-5 flex flex-wrap gap-1 border-b border-line pb-2"
    >
      {links.map(({ href, label }) => (
        <Button
          key={href}
          nativeButton={false}
          render={
            <Link href={href} aria-current={href === current ? 'page' : undefined} role="link" />
          }
          variant={href === current ? 'secondary' : 'ghost'}
        >
          {label}
        </Button>
      ))}
    </nav>
  );
}
