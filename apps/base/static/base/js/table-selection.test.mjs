import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { Element, installDOM } from '../../../../../test/js-dom.mjs';
import { TableWrapper } from './table.js';
import { TABLE_LABELS } from './strings.js';

installDOM();
const require = createRequire(import.meta.url);
globalThis.window = { SortableTable: require('../../vendor/sortable-table/sortable-table.js') };
const digest = {columns: ['row_id', 'version', 'Number'],
  rows: Array.from({length:32}, (_, i) => [i + 1, 1, i + 1])};

function fixture(options = {}) {
  const host = new Element();
  const edits = [], batches = [], changes = [];
  const table = new TableWrapper({container:host, digest, canModify:true, selectable:true,
    labels:TABLE_LABELS, rowsPerPage:20,
    columnDefs:{version:{hidden:true}, Number:{type:'number'}},
    sort:{column:'Number', ascending:true},
    actions:{onEdit:id=>edits.push(id),
      onDeleteSelected:async rows=>{ batches.push(rows.map(row=>row[0])); return false; }},
    onSelectionChange:rows=>changes.push(rows.map(row=>row[0])), ...options});
  return {host, table, edits, batches, changes,
    selected:()=>table.getSelectedRows().map(row=>row[0]),
    rows:()=>host.querySelectorAll('.sortable-table-row'),
    checks:()=>host.querySelectorAll('.table-delete-checkbox'),
    all:()=>host.querySelector('.table-select-all-checkbox'),
    button:kind=>host.querySelector(`.table-selection-${kind}`),
  };
}

// Row actions and checkbox selection stay independent, including checked rows.
for (const bulkEdit of [true, false]) {
  const edits = [], bulkEdits = [];
  const t = fixture({actions:{onEdit:id=>edits.push(id),
    ...(bulkEdit ? {onEditSelected:async rows=>{ bulkEdits.push(rows.map(row=>row[0])); return false; }} : {}),
    onDeleteSelected:async()=>false}});
  assert.equal(t.checks().length, 20);
  assert.equal(t.host.querySelectorAll('.action-edit,.action-delete').length, 0);
  assert.equal(t.host.querySelector('.table-delete-bar').hidden, true);
  await t.rows()[0].dispatch();
  assert.deepEqual(edits, [1]);
  assert.deepEqual(t.selected(), [], 'Opening a row does not check it');
  await t.checks()[0].dispatch();
  assert.deepEqual(t.selected(), [1], 'Checkbox toggles once, without opening a form');
  assert.deepEqual(edits, [1]);
  await t.rows()[0].dispatch();
  await t.rows()[1].dispatch();
  assert.deepEqual(edits, [1], 'Row actions are disabled while any checkbox is selected');
  assert.deepEqual(t.selected(), [1], 'Row actions preserve the existing checked set');
  await t.button('edit').dispatch();
  assert.deepEqual(edits, [1,1], 'One checked row opens the single form');
  t.table.toggleSelection(32);
  assert.equal(t.table._table.currentPage, 1, 'Map selection opens the first page');
  assert.equal(t.button('edit').hidden, false, 'Multi-edit remains visible for every operational table');
  assert.equal(t.button('edit').disabled, !bulkEdit);
  assert.equal(t.button('edit').title, bulkEdit ? '' : TABLE_LABELS.bulkEditUnavailable);
  await t.button('edit').dispatch();
  assert.deepEqual(bulkEdits, bulkEdit ? [[1,32]] : []);
  assert.deepEqual(t.selected(), [1,32], 'Canceling a bulk form preserves selection');
  assert.equal(t.all().indeterminate, true);
  let navigated = 0;
  const link = new Element('a');
  link.addEventListener('click', () => navigated++);
  t.rows()[1].appendChild(link);
  await link.dispatch();
  const control = new Element('button');
  t.rows()[1].appendChild(control);
  await control.dispatch();
  assert.deepEqual(edits, [1,1], 'Interactive cells retain their own action');
  assert.deepEqual(t.selected(), [1,32]);
  assert.equal(navigated, 0, 'Capture prevents the link handler while selecting');
  await t.button('clear').dispatch();
  await link.dispatch();
  assert.equal(navigated, 1, 'Clearing selection restores links');
  await t.rows()[1].dispatch();
  assert.deepEqual(edits, [1,1,2], 'Clearing selection enables individual row actions again');
  t.table.destroy();
}

// Readers keep inspection/selection, and intervention rows can open details.
const opened = [];
const reader = fixture({canModify:false, onRowClick:id=>opened.push(id),
  actions:{onEdit(){ throw Error('Unauthorized edit'); }, onDeleteSelected(){ throw Error('Unauthorized delete'); }}});
await reader.rows()[0].dispatch();
assert.deepEqual(opened, [1]);
assert.deepEqual(reader.selected(), []);
await reader.checks()[0].dispatch();
assert.equal(reader.button('edit'), null);
assert.equal(reader.button('delete'), null);
assert.deepEqual(reader.selected(), [1]);
await reader.rows()[1].dispatch();
assert.deepEqual(opened, [1], 'Readers also leave batch selection before navigating a row');
reader.table.destroy();

// Header selection and shift ranges include off-page rows and preserve sort.
const t = fixture();
await t.checks()[1].dispatch();
await t.host.querySelector('[data-action="next"]').dispatch();
await t.checks()[3].dispatch('click', {shiftKey:true});
assert.deepEqual(t.selected(), Array.from({length:23}, (_,i)=>i+2));
await t.checks()[1].dispatch('click', {shiftKey:true});
assert.deepEqual(t.selected(), Array.from({length:20}, (_,i)=>i+2), 'Shift on a checked row deselects the range');
await t.all().dispatch();
assert.equal(t.selected().length, 32);
assert.equal(t.all().checked, true);
assert.equal(t.all().indeterminate, false);
await t.all().dispatch();
assert.deepEqual(t.selected(), []);
assert.equal(t.host.querySelector('.table-delete-bar').hidden, true);
assert.equal(t.checks().length, 12, 'Clearing selection retains checkboxes');
const order = () => t.table.getFilteredRows().map(row => row[0]);
t.table.toggleSelection(2);
assert.equal(t.table._table.currentPage, 1);
t.table.toggleSelection(32);
assert.deepEqual(order().slice(0,4), [32,2,1,3], 'Map additions group newest first');
const group = t.host.querySelector('.table-selected-first');
assert.equal(group.getAttribute('aria-pressed'), null, 'Grouping is a command');
await t.host.querySelector('[data-action="next"]').dispatch();
const beforeCheck = order();
const offPage = beforeCheck[22];
await t.checks()[2].dispatch();
assert.equal(t.table._table.currentPage, 2);
assert.deepEqual(order(), beforeCheck, 'Checking a table row leaves it in place');
assert.deepEqual(t.changes.at(-1), [2,32,offPage], 'Notify the map immediately');
t.table.setData(digest);
assert.deepEqual(order(), beforeCheck, 'Refresh retains the snapshot, including newer unchecked positions');
document.activeElement = t.checks()[0];
await group.dispatch();
assert.equal(t.all().focused, true, 'An off-page checkbox returns keyboard focus to the header');
document.activeElement = null;
assert.equal(t.table._table.currentPage, 1);
assert.deepEqual(order().slice(0,3), [offPage,32,2], 'Explicit grouping includes new checkbox choices');
await group.dispatch();
assert.deepEqual(order().slice(0,3), [offPage,32,2], 'Regrouping is idempotent');
t.table.toggleSelection(32);
assert.deepEqual(order().slice(0,3), [offPage,32,2], 'Deselecting does not shuffle rows');
t.table.toggleSelection(32);
assert.deepEqual(order().slice(0,3), [32,offPage,2], 'Reselection gets a fresh position');
assert.equal(order().length, 32, 'Grouping is not a filter');
assert.deepEqual(t.table.getSort(), {column:'Number', ascending:true});
t.table.setSort({column:'Number', ascending:false});
assert.deepEqual(t.selected(), [2,offPage,32], 'Sorting preserves selection');
assert.deepEqual(order().slice(0,3), [32,31,30], 'Explicit column sort cancels grouping');
t.table.setSearchText('number:>20');
assert.deepEqual(t.selected(), []);
assert.equal(t.table.getFilteredRows()[0][0], 32, 'Clearing selection restores normal sort');
t.table.toggleSelection(2);
assert.deepEqual(t.selected(), [], 'Map cannot select a filtered-out record');
t.table.toggleSelection(25);
t.table.setExternalFilter(()=>true, 'same');
assert.deepEqual(t.selected(), []);
t.table.toggleSelection(25);
t.table.setExternalFilter(()=>true, 'same');
assert.deepEqual(t.selected(), [25], 'A stable context key preserves selection');
t.table.setExternalFilter(()=>true, 'different');
assert.deepEqual(t.selected(), []);
t.table.toggleSelection(25);
const input = new Element('input');
t.table.wireSearchInput(input);
input.value = 'number:>22';
await input.dispatch('input');
assert.deepEqual(t.selected(), [], 'Typing clears selection before the debounce');
t.table.destroy();

// Fresh data invalidates the whole selection only if a checked record changed.
const fresh = fixture();
fresh.table.toggleSelection(1);
fresh.table.toggleSelection(32);
const updated = {...digest, rows:digest.rows.map(row=>[...row])};
updated.rows[1][1]++;
fresh.table.setData(updated);
assert.deepEqual(fresh.selected(), [1,32], 'Changes outside the selection are harmless');
updated.rows[31][1]++;
fresh.table.setData(updated);
assert.deepEqual(fresh.selected(), [], 'A changed selected version clears the whole set');
fresh.table.toggleSelection(1);
fresh.table.setData({...digest, rows:digest.rows.slice(1)});
assert.deepEqual(fresh.selected(), [], 'A missing checked row clears the set');
fresh.table.toggleSelection(2);
fresh.table.setData({columns:['row_id','Number','version'], rows:digest.rows.map(row=>[row[0],row[2],row[1]])});
assert.deepEqual(fresh.selected(), [], 'Schema changes cannot reinterpret snapshots');
fresh.table.destroy();

// Returning from a detail view restores only a matching, fresh calendar context.
const origin = fixture();
origin.table.setExternalFilter(()=>true, 'plan:3');
origin.table.toggleSelection(2);
origin.table.toggleSelection(32);
await origin.host.querySelector('.table-selected-first').dispatch();
await origin.host.querySelector('[data-action="next"]').dispatch();
const saved = origin.table.getViewState();
origin.table.getSelectedRows()[0][2] = 99;
assert.equal(saved.selectedRows[0][2], 2, 'Saved snapshots are independent');
origin.table.destroy();
for (const changed of ['none','version','missing','filtered','context','search','sort','schema']) {
  const restored = fixture({digest:{...digest, rows:digest.rows.filter(row=>changed !== 'missing' || row[0] !== 32)
    .map(row=>row[0] === 32 && changed === 'version' ? [32,2,32] : [...row])}});
  restored.table.setExternalFilter(row=>changed !== 'filtered' || row[0] !== 32,
    changed === 'context' ? 'plan:4' : 'plan:3');
  if (changed === 'search') restored.table.setSearchText('Number:>1');
  if (changed === 'sort') restored.table.setSort({column:'Number', ascending:false});
  if (changed === 'schema') restored.table.setData({columns:['row_id','Number','version'], rows:[]});
  restored.table.restoreViewState(saved);
  assert.deepEqual(restored.selected(), changed === 'none' ? [2,32] : [], `${changed}: validate selected row snapshots before restoring`);
  if (['none','version','missing','filtered'].includes(changed)) {
    assert.equal(restored.table._table.currentPage, 2, 'Restore pagination even when checked versions changed');
  }
  if (changed === 'none') assert.deepEqual(restored.table.getFilteredRows().slice(0,2).map(row=>row[0]), [32,2]);
  restored.table.destroy();
}

// Confirmation freezes selection and row actions, cannot submit twice, and survives cancellation.
let finish, calls = 0;
const pending = fixture({actions:{onEdit(){ throw Error('Row editing during confirmation'); },
  onDeleteSelected:()=>{ calls++; return new Promise(resolve=>{finish=resolve;}); }}});
await pending.checks()[0].dispatch();
const request = pending.button('delete').dispatch();
assert.equal(pending.button('delete').disabled, true);
assert.ok(pending.host.querySelectorAll('input[type="checkbox"]').every(input=>input.disabled));
await pending.button('delete').dispatch();
await pending.rows()[1].dispatch();
await pending.all().dispatch();
assert.equal(calls, 1);
assert.deepEqual(pending.selected(), [1]);
finish(false);
await request;
assert.deepEqual(pending.selected(), [1]);
const success = pending.button('delete').dispatch();
finish(true);
await success;
assert.deepEqual(pending.selected(), []);
await pending.checks()[0].dispatch();
const late = pending.button('delete').dispatch();
pending.table.destroy();
finish(true);
await late;
assert.equal(pending.host.children.length, 0, 'A late write cannot resurrect a destroyed table');

// Reference tables that do not opt into batch actions retain individual controls.
const ordinaryHost = new Element();
const ordinaryEdits = [], ordinaryDeletes = [];
const ordinary = new TableWrapper({container:ordinaryHost, digest, canModify:true,
  actions:{onEdit:id=>ordinaryEdits.push(id), onDelete:id=>ordinaryDeletes.push(id)}});
await ordinaryHost.querySelector('.action-edit').dispatch();
await ordinaryHost.querySelector('.action-delete').dispatch();
assert.deepEqual(ordinaryEdits, [1]);
assert.deepEqual(ordinaryDeletes, [1]);
assert.equal(ordinaryHost.querySelector('.table-delete-checkbox'), null);
ordinary.destroy();

const empty = fixture({digest:{...digest, rows:[]}});
assert.equal(empty.all().disabled, true);
assert.equal(empty.host.querySelector('.table-delete-bar').hidden, true);
empty.table.destroy();


// A map can host the very same controls while its results are collapsed.
const inspected = [], mapBar = new Element();
const linked = fixture({canModify:false, selectionHost:mapBar, selectionActions:[{
  key:'details', label:'Details', enabled:rows=>rows.length === 1,
  onClick:rows=>{ inspected.push(rows[0][0]); },
}]});
linked.table.toggleSelection(9);
const details = mapBar.querySelector('.table-selection-details');
assert.equal(details.disabled, false);
await details.dispatch();
assert.deepEqual(inspected, [9]);
assert.deepEqual(linked.selected(), [9]);
linked.table.toggleSelection(10);
assert.equal(details.disabled, true);
linked.table.destroy();

console.log('Table checkbox, row-action, refresh and navigation-state tests passed');
