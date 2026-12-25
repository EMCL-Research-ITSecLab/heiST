import type { ComponentProps } from 'react';
import {
  Table as AriaTable,
  Cell as AriaCell,
  Row as AriaRow,
  TableHeader as AriaHeader,
  TableBody as AriaBody,
  Column as AriaColumn,
} from 'react-aria-components';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useI18n } from '../lib/i18n.tsx';
import type { useTableView } from '../lib/useTableView.tsx';

// Render the ShadCN primitives with the roles, refs and keyboard handlers
// supplied by React Aria. All sortable grids share these renderers.
export function Grid({
  sort,
  sortBy,
  children,
  ...props
}: Omit<ComponentProps<typeof AriaTable>, 'sortDescriptor' | 'onSortChange' | 'render'> & {
  sort: { key: string; descending: boolean };
  sortBy: (key: string, descending: boolean) => void;
}) {
  return (
    <div className="rounded-xl border border-line">
      <AriaTable
        {...props}
        className="heist-data-table"
        render={(element) => <Table {...(element as ComponentProps<'table'>)} />}
        keyboardNavigationBehavior="tab"
        selectionBehavior="replace"
        sortDescriptor={
          sort.key
            ? { column: sort.key, direction: sort.descending ? 'descending' : 'ascending' }
            : undefined
        }
        onSortChange={({ column, direction }) => sortBy(String(column), direction === 'descending')}
      >
        {children}
      </AriaTable>
    </div>
  );
}

export function GridHeader<T extends object>(
  props: Omit<ComponentProps<typeof AriaHeader<T>>, 'render'>,
) {
  return (
    <AriaHeader
      {...props}
      render={(element) => <TableHeader {...(element as ComponentProps<'thead'>)} />}
    />
  );
}

export function GridColumn({
  children,
  ...props
}: Omit<ComponentProps<typeof AriaColumn>, 'children' | 'render'> & { children: string }) {
  return (
    <AriaColumn
      {...props}
      aria-label={children}
      className="whitespace-nowrap data-[allows-sorting]:cursor-pointer"
      render={(element) => <TableHead {...(element as ComponentProps<'th'>)} />}
    >
      {({ sortDirection, allowsSorting }) => (
        <>
          {children}
          {allowsSorting && (
            <span aria-hidden="true" className="ml-1">
              {sortDirection === 'ascending' ? '↑' : sortDirection === 'descending' ? '↓' : '↕'}
            </span>
          )}
        </>
      )}
    </AriaColumn>
  );
}

export function GridBody<T extends object>(
  props: Omit<ComponentProps<typeof AriaBody<T>>, 'render'>,
) {
  const { t } = useI18n();
  return (
    <AriaBody
      renderEmptyState={() => (
        <span className="block p-5 text-center text-muted-foreground">
          {t('tables.noMatchingRows')}
        </span>
      )}
      {...props}
      render={(element) => <TableBody {...(element as ComponentProps<'tbody'>)} />}
    />
  );
}

export function GridRow<T extends object>(
  props: Omit<ComponentProps<typeof AriaRow<T>>, 'render'>,
) {
  return (
    <AriaRow {...props} render={(element) => <TableRow {...(element as ComponentProps<'tr'>)} />} />
  );
}

export function GridCell(props: Omit<ComponentProps<typeof AriaCell>, 'render'>) {
  return (
    <AriaCell
      {...props}
      render={(element) => <TableCell {...(element as ComponentProps<'td'>)} />}
    />
  );
}

export function DataTable<T extends object>({
  label,
  view,
  rowId,
}: {
  label: string;
  view: ReturnType<typeof useTableView<T>>;
  rowId: (row: T) => string;
}) {
  const { columns, items, sort, sortBy } = view;
  return (
    <Grid aria-label={label} sort={sort} sortBy={sortBy}>
      <GridHeader columns={columns}>
        {(column) => (
          <GridColumn id={column.key} isRowHeader={column.key === columns[0]?.key} allowsSorting>
            {column.label}
          </GridColumn>
        )}
      </GridHeader>
      <GridBody items={items.map((item) => ({ id: rowId(item), item }))}>
        {({ id, item }) => (
          <GridRow id={id} columns={columns}>
            {(column) => (
              <GridCell>
                {column.render ? column.render(item) : String(column.value(item) ?? '')}
              </GridCell>
            )}
          </GridRow>
        )}
      </GridBody>
    </Grid>
  );
}
