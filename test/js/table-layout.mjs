/** Real-browser geometry regression fixture. Serve the Abies directory over HTTP. */
import { TableWrapper } from '../../apps/base/static/base/js/table.js';
import * as S from '../../apps/base/static/base/js/strings.js';
import { ROW_ID, VERSION } from '../../apps/base/static/base/js/constants.js';
import { buildMarkTreeColumnDefs, SAMPLED_TREE_COLUMNS } from '../../apps/base/static/base/js/tree-table-columns.js';
import { buildPrelieviColumnDefs } from '../../apps/base/static/base/js/prelievi-columns.js';
import { withTreeColorColumns } from '../../apps/base/static/base/js/tree-colors.js';

const query = new URLSearchParams(location.search);
const view = query.get('view') || 'marks';
const embedded = view === 'harvests' && query.get('embedded') === '1';
const treeTable = view === 'marks' || view === 'samples';
const reader = query.get('role') === 'reader';
const empty = query.get('empty') === '1';
const styles = {
  marks: 'piano_di_taglio/css/piano-di-taglio.css',
  plan: 'piano_di_taglio/css/piano-di-taglio.css',
  samples: 'campionamenti/css/campionamenti.css',
  harvests: 'prelievi/css/prelievi.css',
};
const checks = [];
const failures = [];
const rect = element => element?.getBoundingClientRect();
const centerX = element => { const box = rect(element); return box.x + box.width / 2; };
const textAlign = element => {
  const style = getComputedStyle(element);
  if (style.textAlign === 'start') return style.direction === 'rtl' ? 'right' : 'left';
  if (style.textAlign === 'end') return style.direction === 'rtl' ? 'left' : 'right';
  return style.textAlign;
};
const near = (actual, expected, label) => {
  const ok = Math.abs(actual - expected) <= 0.25;
  checks.push({ label, ok, actual, expected });
  if (!ok) failures.push(`${label}: expected ${expected.toFixed(3)}, got ${actual.toFixed(3)}`);
};
const check = (ok, label) => {
  checks.push({ label, ok });
  if (!ok) failures.push(label);
};
const paint = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));

async function run() {
  if (!styles[view]) throw new Error(`Unknown view: ${view}`);
  const style = document.createElement('link');
  style.rel = 'stylesheet';
  style.href = `../../apps/${view === 'samples' ? 'campionamenti' : view === 'harvests' ? 'prelievi' : 'piano_di_taglio'}/static/${styles[view]}`;
  await new Promise((resolve, reject) => {
    style.onload = resolve;
    style.onerror = () => reject(new Error(`Cannot load ${style.href}`));
    document.head.appendChild(style);
  });
  if (embedded) {
    const planStyle = document.createElement('link');
    planStyle.rel = 'stylesheet';
    planStyle.href = '../../apps/piano_di_taglio/static/piano_di_taglio/css/piano-di-taglio.css';
    await new Promise((resolve, reject) => {
      planStyle.onload = resolve;
      planStyle.onerror = () => reject(new Error(`Cannot load ${planStyle.href}`));
      document.head.appendChild(planStyle);
    });
  }
  const fixture = document.getElementById('fixture');
  const scope = document.createElement('section');
  if (view === 'marks' || embedded) scope.className = 'pdt-item-card';
  fixture.appendChild(scope);
  const workspaceHeader = document.createElement('div');
  workspaceHeader.className = 'fixture-workspace-header';
  const workspaceButton = document.createElement('button');
  workspaceButton.type = 'button';
  workspaceButton.className = 'btn btn-export';
  workspaceButton.textContent = S.EXPORT;
  workspaceHeader.appendChild(workspaceButton);
  scope.appendChild(workspaceHeader);
  if (view === 'harvests') {
    const filter = document.createElement('div');
    filter.className = 'prelievi-filter-bar fixture-filter';
    const search = document.createElement('input');
    search.className = 'table-search';
    search.type = 'text';
    search.placeholder = S.SEARCH_PLACEHOLDER;
    search.setAttribute('aria-label', S.FILTER_LABEL);
    filter.appendChild(search);
    scope.appendChild(filter);
  }
  const host = document.createElement('div');
  host.className = view === 'marks' || embedded ? 'subsection-host' : view === 'plan' ? 'pdt-table-host' : '';
  if (treeTable) host.classList.add('tree-measurement-table');
  scope.appendChild(host);
  if (view === 'samples') host.dataset.target = 'trees-table-host';
  const measurements = [S.COL_D_CM, S.COL_H_M, S.COL_V_M3, S.COL_MASS_Q, S.COL_LAT, S.COL_LON, S.COL_ACC_M];
  const treeColumns = view === 'marks'
    ? [S.COL_DATE, S.COL_PARCEL, S.COL_NUMBER, S.COL_GROUP, S.COL_SPECIES, S.COL_H_MEASURED, ...measurements, S.COL_OPERATOR]
    : [S.COL_SAMPLE_DATE, S.COL_REGION, S.COL_PARCEL, S.COL_AREA_NUM, S.COL_TREE_NUM, S.COL_SPECIES,
      S.COL_TYPE, S.COL_COPPICE_SHOOT, S.COL_COPPICE_STD, S.COL_L10_MM, S.COL_PRESERVED, ...measurements];
  const values = {
    [S.COL_SAMPLE_DATE]: '2026-11-13', [S.COL_DATE]: '2026-11-13', [S.COL_PARCEL]: '2a',
    [S.COL_SPECIES]: 'Abete bianco', [S.COL_REGION]: 'Serra San Bruno', [S.COL_TYPE]: 'Ceduo',
    [S.COL_OPERATOR]: 'Nome Cognome', [S.COL_LAT]: 38.63888, [S.COL_LON]: 16.32831,
    [S.COL_GROUP]: 'A',
    [S.COL_MASS_Q]: 12.5, [S.COL_V_M3]: 1.44, [S.COL_H_MEASURED]: true, [S.COL_PRESERVED]: false,
  };
  const dataColumns = treeTable ? treeColumns : view === 'harvests'
    ? [S.COL_DATE, S.COL_PARCEL, S.COL_QUINTALS, S.COL_VOLUME_M3, 'Abete bianco', 'Trattore lungo di prova']
    : [S.COL_DATE, S.COL_PARCEL, S.COL_NUMBER, S.COL_SPECIES];
  const digest = {
    columns: [ROW_ID, VERSION, ...dataColumns],
    rows: empty ? [] : Array.from({ length: 32 }, (_, index) => [
      index + 1, 1, ...(treeTable ? treeColumns.map(column => values[column] ?? index + 1)
        : view === 'harvests' ? ['2026-11-13', String(index % 3 + 1), 12.5, 1.44, 10, 2.5]
          : ['2026-11-13', String(index % 3 + 1), index + 1, 'Abete bianco']),
    ]),
  };
  const baseColumnDefs = view === 'marks' ? buildMarkTreeColumnDefs(digest.columns, true)
    : view === 'samples' ? SAMPLED_TREE_COLUMNS
    : view === 'harvests' ? buildPrelieviColumnDefs(digest.columns, ['Abete bianco'])
    : { [VERSION]: { hidden: true }, [S.COL_DATE]: { type: 'date', width: '110px' },
      [S.COL_PARCEL]: { type: 'natural', width: '100px' }, [S.COL_NUMBER]: { type: 'number', width: '100px' },
      [S.COL_SPECIES]: { width: '180px' } };
  const columnDefs = treeTable ? withTreeColorColumns(baseColumnDefs, digest.columns, ['Abete bianco'], {groups:view === 'marks'}) : baseColumnDefs;
  const table = new TableWrapper({
    container: host, digest, canModify: !reader && !embedded, columnDefs,
    inlineToolbar: !embedded,
    selectable: !embedded,
    rowsPerPage: treeTable ? 20 : undefined,
    actions: reader || embedded ? {} : { onAdd() {}, onEdit() {}, onDelete() {},
      ...(treeTable ? { onEditSelected: async () => false } : {}),
      onDeleteSelected: async () => false },
    toolbar: { search: view !== 'harvests',
      actions: reader ? [] : [{ label: S.IMPORT_CSV, className: 'btn btn-import' }] },
    labels: { ...S.TABLE_LABELS, add: view === 'plan' ? S.NEW_INTERVENTION_LABEL
      : view === 'harvests' ? S.NEW_HARVEST_LABEL : S.NEW_TREE_LABEL },
  });
  if (view === 'harvests') table.wireSearchInput(scope.querySelector('.table-search'));
  await document.fonts.ready;
  await paint();
  if (embedded) {
    check(!host.querySelector('.table-toolbar-actions'), 'Embedded harvest summaries have no action toolbar');
    check(!host.querySelector('.col-actions'), 'Embedded harvest summaries have no selection or row actions');
    for (const header of host.querySelectorAll('.sortable-table-header')) {
      check(textAlign(header) === (header.classList.contains('numeric') ? 'right' : 'left'),
        'Embedded summary headers retain standard alignment');
    }
    return;
  }
  const toolbar = host.querySelector('.table-toolbar-actions');
  const actionLabels = [...toolbar.children]
    .filter(button => button.classList.contains('btn')).map(button => button.textContent);
  const newLabel = view === 'plan' ? S.NEW_INTERVENTION_LABEL
    : view === 'harvests' ? S.NEW_HARVEST_LABEL : S.NEW_TREE_LABEL;
  check(JSON.stringify(actionLabels) === JSON.stringify(reader ? [S.EXPORT]
    : [S.EXPORT, S.IMPORT_CSV, `+ ${newLabel}`]),
    'Workspace actions use export/import/new order, including empty tables');
  const controlRow = host.querySelector('.sortable-table-controls');
  const controlStyle = getComputedStyle(controlRow);
  near(parseFloat(controlStyle.paddingLeft), 0, 'Controls have no left padding');
  near(parseFloat(controlStyle.paddingRight), 0, 'Controls have no right padding');
  for (const button of scope.querySelectorAll('.btn')) {
    near(parseFloat(getComputedStyle(button).fontSize), 14,
      'Workspace buttons have a uniform 14px font inside and outside the table');
  }
  if (innerWidth >= 1400) {
    const lastAction = [...toolbar.children].filter(el => el.classList.contains('btn')).at(-1);
    near(rect(lastAction).right, rect(workspaceButton).right,
      'Table actions align with the workspace action above');
  }
  if (treeTable) {
    const grid = host.querySelector('.sortable-table');
    const wrapper = grid.closest('.sortable-table-wrapper');
    const minimum = parseFloat(getComputedStyle(grid).getPropertyValue('--st-table-min-width'));
    const expectedWidth = Math.max(minimum, wrapper.clientWidth);
    near(rect(grid).width, expectedWidth, 'Table fills the wrapper when there is room');
    for (const header of host.querySelectorAll('.sortable-table-header:not(.col-actions)')) {
      const label = columnDefs[header.dataset.column].label ?? header.dataset.column;
      const baseWidth = parseFloat(columnDefs[header.dataset.column].width);
      near(rect(header).width, baseWidth * expectedWidth / minimum, `${label} proportional width`);
      const text = document.createRange();
      text.selectNodeContents(header.firstChild);
      check(text.getClientRects().length === 1 && header.scrollWidth <= header.clientWidth + 1,
        `${label} and its sort indicator fit on one line`);
    }
  }
  for (const header of host.querySelectorAll('.sortable-table-header:not(.col-actions)')) {
    const label = columnDefs[header.dataset.column].label ?? header.dataset.column;
    const alignment = textAlign(header);
    check(alignment === (header.classList.contains('numeric') ? 'right' : 'left'),
      `${label} header uses the standard column alignment`);
    const cell = [...(host.querySelector('.sortable-table-row')?.children || [])]
      .find(element => element.dataset.column === header.dataset.column);
    if (cell) check(alignment === textAlign(cell), `${label} header aligns like its data cells`);
  }
  const all = host.querySelector('.table-select-all-checkbox');
  const heading = host.querySelector('.sortable-table-head');
  const firstRow = () => host.querySelector('.sortable-table-row');
  const rowBoxes = () => [...host.querySelectorAll('.table-delete-checkbox')];
  const headingHeight = rect(heading).height;
  const scroller = host.querySelector('.sortable-table-wrapper');
  scroller.classList.add('fixture-scroll-limited');
  for (const fraction of [0, .5, 1]) {
    scroller.scrollLeft = (scroller.scrollWidth - scroller.clientWidth) * fraction;
    scroller.scrollTop = empty ? 0 : 60;
    await paint();
    const box = rect(all), frame = rect(scroller);
    check(box.left >= frame.left && box.right <= frame.right,
      'Select-all stays inside the horizontal scroll viewport');
    const hit = document.elementFromPoint(centerX(all), box.top + box.height / 2);
    check(hit === all, 'The sticky header checkbox remains the topmost click target');
    if (!empty) {
      const visibleRow = [...host.querySelectorAll('.sortable-table-row')].find(row => {
        const bounds = rect(row);
        return bounds.top >= box.bottom && bounds.bottom < frame.bottom;
      });
      const checkbox = visibleRow.querySelector('.table-delete-checkbox');
      const bounds = rect(checkbox), cell = checkbox.closest('td');
      check(bounds.left >= frame.left && bounds.right <= frame.right,
        'Row checkboxes stay inside the horizontal scroll viewport');
      check(document.elementFromPoint(centerX(checkbox), bounds.top + bounds.height / 2) === checkbox,
        'The sticky row checkbox receives clicks above scrolled data');
      check(getComputedStyle(cell).backgroundColor !== 'rgba(0, 0, 0, 0)',
        'Sticky selection cells have an opaque background');
      checkbox.click();
      check(table.getSelectedRows().length === 1, 'A visible sticky checkbox selects exactly its row');
      await Promise.all(visibleRow.getAnimations().map(animation => animation.finished));
      check(getComputedStyle(cell).backgroundColor === getComputedStyle(visibleRow).backgroundColor,
        'Sticky cells retain selected-row highlighting');
      host.querySelector('.table-selection-clear').click();
    }
  }
  scroller.classList.remove('fixture-scroll-limited');
  scroller.scrollLeft = scroller.scrollTop = 0;
  await paint();
  check(Boolean(all), 'Selection is available without entering a mode');
  check(!host.querySelector('.action-edit,.action-delete'), 'Operational rows contain checkboxes instead of actions');
  check(all.disabled === empty, 'Empty tables disable select-all');
  if (!empty) {
    const rowHeight = rect(firstRow()).height;
    near(centerX(all), centerX(rowBoxes()[0]), 'Header and row checkboxes align');
    firstRow().click();
    check(table.getSelectedRows().length === 0, 'A row action does not select the row');
    rowBoxes()[0].click();
    rowBoxes()[3].dispatchEvent(new MouseEvent('click', {bubbles:true, shiftKey:true}));
    check(rowBoxes().slice(0,4).every(box=>box.checked), 'Checkbox selection supports ranges');
    check(all.indeterminate && !all.checked, 'A partial selection gives a mixed header state');
    near(rect(firstRow()).height, rowHeight, 'Selecting retains row height');
    near(rect(heading).height, headingHeight, 'Selecting retains header height');
    const buttons = [...host.querySelectorAll('.table-delete-bar > .btn')].filter(button => !button.hidden);
    for (const button of buttons) near(rect(button).width, rect(buttons[0]).width,
      'Selection buttons have matching widths');
    all.click();
    check(table.getSelectedRows().length === 32, 'Select-all spans every page');
    check(all.checked && !all.indeterminate, 'Select-all checks the header');
    const edit = host.querySelector('.table-selection-edit');
    check(Boolean(edit) === !reader, 'Readers have no edit action');
    check(Boolean(host.querySelector('.table-selection-delete')) === !reader, 'Readers have no delete action');
    if (edit) {
      check(edit.disabled === !treeTable && !edit.hidden, 'Unsupported bulk editing stays visible and disabled');
      if (edit.disabled) check(edit.title === S.TABLE_LABELS.bulkEditUnavailable,
        'Disabled editing explains why');
    }
    host.querySelector('.table-selection-clear').click();
    check(table.getSelectedRows().length === 0 && !all.checked, 'Clear retains the persistent checkboxes');
    near(rect(heading).height, headingHeight, 'Clearing retains header geometry');
  }
}

try { await run(); }
catch (error) { failures.push(error.stack || String(error)); }
window.layoutFixtureResult = { view, embedded, width: innerWidth, reader, empty,
  checks, failures, passed: failures.length === 0 };
const output = document.getElementById('results');
output.className = failures.length ? 'fail' : 'pass';
output.textContent = `${view}: ${checks.length - checks.filter(item => !item.ok).length}/${checks.length} checks passed\n`
  + (failures.length ? failures.join('\n') : 'PASS');
