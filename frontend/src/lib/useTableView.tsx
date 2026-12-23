import { Button } from '../components/shadcn/primitives/button';
import { useState, type ReactNode } from 'react';
import { Field, Select } from '../components/ui.tsx';
import { useI18n } from './i18n.tsx';
import { selectTableRows, type TableColumn } from './tableView.ts';

export function useTableView<T>(
  source: readonly T[],
  columns: readonly (TableColumn<T> & { render?: (item: T) => ReactNode })[],
  initialSort = '',
  options: { search?: boolean; loadedRowsOnly?: boolean } = {},
) {
  const { t } = useI18n();
  const [search, setSearch] = useState('');
  const [filterColumn, setFilterColumn] = useState('');
  const [filterValue, setFilterValue] = useState('');
  const [sort, setSort] = useState({ key: initialSort, descending: false });
  const selected = columns.find((column) => column.key === filterColumn);
  const values = selected
    ? [...new Set(source.map((item) => String(selected.value(item) ?? '')).filter(Boolean))].sort(
        (a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }),
      )
    : [];
  const items = selectTableRows(source, columns, {
    search,
    filterColumn,
    filterValue,
    sortKey: sort.key,
    descending: sort.descending,
  });
  return {
    items,
    columns,
    sort,
    sortBy: (key: string, descending: boolean) => setSort({ key, descending }),
    columnLabel: (key: string) => columns.find((column) => column.key === key)?.label ?? key,
    controls: (
      <div className="filter-bar table-controls">
        {options.search !== false && (
          <Field
            label={t('tables.search')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        )}
        <Select
          label={t('tables.filterBy')}
          value={filterColumn}
          options={[
            ['', t('tables.anyColumn')] as [string, string],
            ...columns.map((column): [string, string] => [column.key, column.label]),
          ]}
          onChange={(event) => {
            setFilterColumn(event.target.value);
            setFilterValue('');
          }}
        />
        {selected && (
          <Select
            label={t('tables.value')}
            value={filterValue}
            options={[
              ['', t('tables.allValues')] as [string, string],
              ...values.map((value): [string, string] => [value, value]),
            ]}
            onChange={(event) => setFilterValue(event.target.value)}
          />
        )}
        {(search || filterColumn) && (
          <Button
            type="button"
            variant="outline"
            className="secondary"
            onClick={() => {
              setSearch('');
              setFilterColumn('');
              setFilterValue('');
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
