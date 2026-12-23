import type { ComponentProps } from 'react';
import { Table, Cell, Row, TableHeader, TableBody, Column } from 'react-aria-components';
import { useI18n } from '../../lib/i18n.tsx';
import type { useTableView } from '../../lib/useTableView.tsx';

export { Cell as GridCell, Row as GridRow, TableHeader as GridHeader };

export function Grid({
  sort,
  sortBy,
  children,
  ...props
}: Omit<ComponentProps<typeof Table>, 'sortDescriptor' | 'onSortChange'> & {
  sort: { key: string; descending: boolean };
  sortBy: (key: string, descending: boolean) => void;
}) {
  return (
    <div className="overflow-x-auto rounded-xl border border-line">
      <Table
        {...props}
        className="heist-data-table"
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
      </Table>
    </div>
  );
}

export function GridColumn({
  children,
  ...props
}: Omit<ComponentProps<typeof Column>, 'children'> & { children: string }) {
  return (
    <Column
      {...props}
      aria-label={children}
      className="whitespace-nowrap data-[allows-sorting]:cursor-pointer"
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
    </Column>
  );
}

export function GridBody<T extends object>(props: ComponentProps<typeof TableBody<T>>) {
  const { t } = useI18n();
  return (
    <TableBody
      renderEmptyState={() => (
        <span className="block p-5 text-center text-muted">{t('tables.noMatchingRows')}</span>
      )}
      {...props}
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
      <TableHeader columns={columns}>
        {(column) => (
          <GridColumn id={column.key} isRowHeader={column.key === columns[0]?.key} allowsSorting>
            {column.label}
          </GridColumn>
        )}
      </TableHeader>
      <GridBody items={items.map((item) => ({ id: rowId(item), item }))}>
        {({ id, item }) => (
          <Row id={id} columns={columns}>
            {(column) => (
              <Cell>{column.render ? column.render(item) : String(column.value(item) ?? '')}</Cell>
            )}
          </Row>
        )}
      </GridBody>
    </Grid>
  );
}
