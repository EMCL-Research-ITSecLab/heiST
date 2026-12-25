import { Button } from '@/components/ui/button';
import { useState, type ReactNode } from 'react';
import { useTable } from '@tanstack/react-table';
import { TableFilterInput, TableFilterSelect } from '../components/TableFilters';
import { useI18n } from './i18n.tsx';
import { sortTableRows, tableFilterOptions, type TableColumn } from './tableView.ts';

export function useTableView<T extends object>(
  source: readonly T[],
  columns: readonly (TableColumn<T> & { render?: (item: T) => ReactNode })[],
  initialSort = '',
  options: { search?: boolean; loadedRowsOnly?: boolean } = {},
) {
  const { t } = useI18n();
  const [search, setSearch] = useState('');
  const [filterColumn, setFilterColumn] = useState('');
  const [sort, setSort] = useState({ key: initialSort, descending: false });
  const selected = columns.find((column) => column.key === filterColumn);
  const table = useTable({
    ...tableFilterOptions(source, columns),
    state: { globalFilter: search },
    onGlobalFilterChange: setSearch,
  });
  const selectedColumn = selected ? table.getColumn(filterColumn) : undefined;
  const values = selected
    ? [...new Set(source.map((item) => String(selected.value(item) ?? '')).filter(Boolean))].sort(
        (a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }),
      )
    : [];
  const items = sortTableRows(
    table.getRowModel().rows.map((entry) => entry.original),
    columns,
    sort,
  );
  return {
    items,
    columns,
    sort,
    sortBy: (key: string, descending: boolean) => setSort({ key, descending }),
    columnLabel: (key: string) => columns.find((column) => column.key === key)?.label ?? key,
    controls: (
      <div className="filter-bar table-controls">
        {options.search !== false && (
          <TableFilterInput
            label={t('tables.search')}
            value={search}
            onChange={(event) => table.setGlobalFilter(event.target.value)}
          />
        )}
        <TableFilterSelect
          label={t('tables.filterBy')}
          value={filterColumn}
          options={[
            ['', t('tables.anyColumn')] as [string, string],
            ...columns.map((column): [string, string] => [column.key, column.label]),
          ]}
          onChange={(event) => {
            setFilterColumn(event.target.value);
            table.resetColumnFilters(true);
          }}
        />
        {selected && (
          <TableFilterSelect
            label={t('tables.value')}
            value={String(selectedColumn?.getFilterValue() ?? '')}
            options={[
              ['', t('tables.allValues')] as [string, string],
              ...values.map((value): [string, string] => [value, value]),
            ]}
            onChange={(event) => selectedColumn?.setFilterValue(event.target.value)}
          />
        )}
        {(search || filterColumn) && (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              table.setGlobalFilter('');
              setFilterColumn('');
              table.resetColumnFilters(true);
            }}
          >
            {t('tables.clear')}
          </Button>
        )}
        {options.loadedRowsOnly && (
          <p className="muted table-scope-note">{t('tables.loadedRowsOnly')}</p>
        )}
        <p className="muted table-scope-note" role="status">
          {t('tables.results', { shown: items.length, total: source.length })}
        </p>
      </div>
    ),
  };
}
