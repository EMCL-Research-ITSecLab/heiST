import assert from 'node:assert/strict';
import { test } from 'node:test';
import { constructTable } from '@tanstack/react-table';
import { storeReactivityBindings } from '@tanstack/table-core/store-reactivity-bindings';
import { sortTableRows, tableFilterOptions } from '../src/lib/tableView.ts';

const source = [
  { name: 'VM 10', state: 'ready', size: 10 },
  { name: 'VM 2', state: 'failed', size: 2 },
  { name: 'VM 1', state: 'ready', size: 1 },
];
const columns = [
  { key: 'name', label: 'Name', value: (item: (typeof source)[number]) => item.name },
  { key: 'state', label: 'State', value: (item: (typeof source)[number]) => item.state },
  { key: 'size', label: 'Size', value: (item: (typeof source)[number]) => item.size },
];

test('table search, exact filter, and ordering compose without changing source', () => {
  const options = tableFilterOptions(source, columns);
  const table = constructTable({
    ...options,
    features: { ...options.features, coreReactivityFeature: storeReactivityBindings() },
  });
  const names = () => table.getRowModel().rows.map(({ original }) => original.name);
  assert.deepEqual(names(), ['VM 10', 'VM 2', 'VM 1']);
  table.setGlobalFilter('vm');
  table.getColumn('state')?.setFilterValue('ready');
  assert.deepEqual(
    sortTableRows(
      table.getRowModel().rows.map(({ original }) => original),
      columns,
      {
        key: 'size',
        descending: true,
      },
    ).map((item) => item.name),
    ['VM 10', 'VM 1'],
  );
  table.getColumn('state')?.setFilterValue('Ready');
  assert.deepEqual(names(), []);
  table.resetColumnFilters(true);
  table.setGlobalFilter('2');
  assert.deepEqual(names(), ['VM 2']);
  table.resetGlobalFilter(true);
  assert.deepEqual(names(), ['VM 10', 'VM 2', 'VM 1']);
  assert.deepEqual(
    source.map((item) => item.name),
    ['VM 10', 'VM 2', 'VM 1'],
  );
});
