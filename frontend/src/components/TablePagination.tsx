import { Button } from '@/components/ui/button';
import {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
} from '@/components/ui/pagination';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Fragment } from 'react';
import { useI18n } from '../lib/i18n';

export function TablePagination({
  page,
  totalPages,
  onPage,
  onPrevious,
  onNext,
  previousLabel,
  nextLabel,
}: {
  page?: number;
  totalPages?: number;
  onPage?: (page: number) => void;
  onPrevious?: () => void;
  onNext?: () => void;
  previousLabel?: string;
  nextLabel?: string;
}) {
  const { t } = useI18n();
  const previous = previousLabel ?? t('common.previous');
  const next = nextLabel ?? t('common.next');
  const links =
    totalPages && page && onPage
      ? totalPages <= 5
        ? Array.from({ length: totalPages }, (_, index) => index + 1)
        : [...new Set([1, page - 1, page, page + 1, totalPages])]
            .filter((value) => value > 0 && value <= totalPages)
            .sort((a, b) => a - b)
      : [];

  return (
    <Pagination aria-label={t('common.pagination')} className="py-4">
      <PaginationContent className="flex-wrap justify-center">
        <PaginationItem>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onPrevious}
            disabled={!onPrevious}
          >
            <ChevronLeft data-icon="inline-start" aria-hidden="true" />
            {previous}
          </Button>
        </PaginationItem>
        {links.map((value, index) => (
          <Fragment key={value}>
            {index > 0 && value - links[index - 1] > 1 && (
              <PaginationItem>
                <PaginationEllipsis />
              </PaginationItem>
            )}
            <PaginationItem>
              <Button
                type="button"
                variant={page === value ? 'outline' : 'ghost'}
                size="icon-sm"
                aria-label={`${t('common.page')} ${value}`}
                aria-current={page === value ? 'page' : undefined}
                onClick={() => onPage?.(value)}
              >
                {value}
              </Button>
            </PaginationItem>
          </Fragment>
        ))}
        <PaginationItem>
          <Button type="button" variant="ghost" size="sm" onClick={onNext} disabled={!onNext}>
            {next}
            <ChevronRight data-icon="inline-end" aria-hidden="true" />
          </Button>
        </PaginationItem>
      </PaginationContent>
    </Pagination>
  );
}
