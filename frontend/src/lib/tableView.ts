import {
  columnFilteringFeature,
  createFilteredRowModel,
  filterFn_equalsStringSensitive,
  filterFn_includesString,
  globalFilteringFeature,
  tableFeatures,
  type TableOptions,
} from '@tanstack/react-table';
import { sortRows, type SortValue } from './sorting.ts';

export type TableColumn<T> = {
  key: string;
  label: string;
  value: (item: T) => SortValue;
};

const features = tableFeatures({
  columnFilteringFeature,
  globalFilteringFeature,
  filteredRowModel: createFilteredRowModel(),
  filterFns: { equalsStringSensitive: filterFn_equalsStringSensitive },
});

export function tableFilterOptions<T extends object>(
  source: readonly T[],
  columns: readonly TableColumn<T>[],
): TableOptions<typeof features, T> {
  return {
    features,
    data: source,
    columns: columns.map((column) => ({
      id: column.key,
      accessorFn: column.value,
      filterFn: 'equalsStringSensitive',
    })),
    globalFilterFn: filterFn_includesString,
  };
}

export function sortTableRows<T>(
  rows: T[],
  columns: readonly TableColumn<T>[],
  sort: { key: string; descending: boolean },
) {
  const column = columns.find(({ key }) => key === sort.key);
  return column ? sortRows(rows, column.value, sort.descending) : rows;
}
