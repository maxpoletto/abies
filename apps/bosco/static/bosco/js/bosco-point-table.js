/** PAI and Osservazioni share one table, including when only the map is visible. */
import { postJSON } from '../../base/js/api.js';
import { applyResponseChanges } from '../../base/js/cache.js';
import {
  COL_PARCEL_ID, COL_REGION_ID, COL_SPECIES_ID, COLUMNS, DIGEST_OBSERVATIONS,
  DIGEST_PRESERVED_TREES, FIELD_ARCHIVED, FIELD_CHECKSUM, FIELD_REGION_ID,
  MESSAGE, ROW_ID, ROWS, VERSION,
} from '../../base/js/constants.js';
import { fmtInt } from '../../base/js/format.js';
import { submitVersionedRows } from '../../base/js/forms.js';
import { showError } from '../../base/js/modals.js';
import {
  applyTableState, readTableState, tableParamKeys, writeTableState,
} from '../../base/js/page-sync.js';
import { withParcelLinks } from '../../base/js/parcel-links.js';
import * as S from '../../base/js/strings.js';
import { TableWrapper } from '../../base/js/table.js';
import { confirmDeleteSelection, versionedRows } from '../../base/js/table-delete.js';
import { renderTreeColorLabel } from '../../base/js/tree-colors.js';
import { NUMBERED_TREE_COLUMNS } from '../../base/js/tree-table-columns.js';
import { MODE_PAI } from './bosco-state.js';

export const OBSERVATION_DELETE_URL = '/api/bosco/observations/delete/';

function observationOptions(state, body) {
  const columns = [
    ROW_ID, VERSION, S.BOSCO_OBSERVATION_CATEGORY, S.COL_DATE, S.COL_OPERATOR,
    S.COL_DESCRIPTION, S.COL_STATE,
  ];
  const isArchived = row => row[columns.indexOf(S.COL_STATE)];
  return {
    columns,
    row: o => [o.id, o.version, o.categoryNames.join(', '), o.date, o.operator, o.text, o.archived],
    sort: { column: S.COL_DATE, ascending: false },
    columnDefs: {
      [VERSION]: { hidden: true },
      [S.BOSCO_OBSERVATION_CATEGORY]: { width: '150px' },
      [S.COL_DATE]: { type: 'date', width: '100px' },
      [S.COL_OPERATOR]: { width: '125px' },
      [S.COL_DESCRIPTION]: { width: '270px' },
      [S.COL_STATE]: { hidden: state.observationStatus !== 'all',
        formatter: archived => archived ? S.BOSCO_ARCHIVED : S.BOSCO_ACTIVE },
    },
    archive: {
      key: 'archive',
      label: rows => isArchived(rows[0]) ? S.BOSCO_RESTORE : S.BOSCO_ARCHIVE,
      enabled: rows => rows.every(row => isArchived(row) === isArchived(rows[0])),
      onClick: rows => submitVersionedRows(
        DIGEST_OBSERVATIONS, versionedRows(rows, columns), '/api/bosco/observations/archive/',
        { body: { ...body, [FIELD_ARCHIVED]: !isArchived(rows[0]) } },
      ),
    },
    remove: rows => confirmDeleteSelection({
      dataId: DIGEST_OBSERVATIONS, rows, columns, url: OBSERVATION_DELETE_URL, body,
      descriptionColumns: [S.COL_DATE, S.COL_OPERATOR, S.COL_DESCRIPTION],
    }),
  };
}

export function measuredLabel(measured) {
  if (measured == null || measured === '') return '-';
  return measured ? S.TABLE_LABELS.boolYes : S.TABLE_LABELS.boolNo;
}

function paiOptions(state, body, color) {
  const columns = [
    ROW_ID, VERSION, S.COL_PARCEL, S.COL_NUMBER, S.COL_SPECIES, S.COL_DATE,
    S.COL_D_CM, S.COL_H_M, S.COL_H_MEASURED, S.COL_ESTIMATED_BIRTH_YEAR, S.COL_NOTE,
    COL_REGION_ID, COL_PARCEL_ID, COL_SPECIES_ID,
  ];
  const speciesIndex = columns.indexOf(COL_SPECIES_ID);
  return {
    columns,
    row: t => [t.id, t.version, t.parcel, t.number, t.species, t.date, t.dCm, t.hM,
      t.hMeasured, t.estimatedBirthYear, t.note, state.regionId, t.parcelId, t.speciesId],
    sort: { column: S.COL_PARCEL, ascending: true },
    columnDefs: withParcelLinks({
      ...NUMBERED_TREE_COLUMNS,
      [COL_SPECIES_ID]: { hidden: true },
      [S.COL_SPECIES]: {
        ...NUMBERED_TREE_COLUMNS[S.COL_SPECIES],
        renderCell: (cell, value, row) => renderTreeColorLabel(cell, value, color(row[speciesIndex])),
      },
      [S.COL_H_MEASURED]: {
        ...NUMBERED_TREE_COLUMNS[S.COL_H_MEASURED], formatter: measuredLabel,
      },
      [S.COL_ESTIMATED_BIRTH_YEAR]: { type: 'number', width: '180px', formatter: fmtInt },
      [S.COL_NOTE]: { width: '220px' },
    }, columns),
    remove: rows => confirmPaiDelete(body, versionedRows(rows, columns)),
  };
}

async function confirmPaiDelete(body, selection) {
  // Resolve every survey and current PAI number of the physical trees before
  // asking for confirmation. The server rechecks the snapshot at deletion.
  let result;
  try {
    result = await postJSON('/api/bosco/pai/delete-preview/', { ...body, [ROWS]: selection });
  } catch {
    showError(S.ERROR_NETWORK);
    return false;
  }
  const { data, status } = result;
  if (status !== 200) {
    applyResponseChanges(data);
    showError(data?.[MESSAGE] || S.ERROR_CONFLICT);
    return false;
  }
  return confirmDeleteSelection({
    dataId: DIGEST_PRESERVED_TREES, rows: data[ROWS], columns: data[COLUMNS],
    descriptionColumns: [S.COL_PARCEL, S.COL_NUMBER, S.COL_SPECIES], showRowId: false,
    message: data[MESSAGE], url: '/api/bosco/pai/delete/',
    body: { ...body, [FIELD_CHECKSUM]: data[FIELD_CHECKSUM] },
  });
}

export function pointTable(root, state, { details, edit, highlight, navigate, close }) {
  const keys = tableParamKeys(state.pointPrefix);
  const body = { [FIELD_REGION_ID]: state.regionId };
  let source, candidates, lastSearch;
  const options = state.mode === MODE_PAI
    ? paiOptions(state, body, id => source.colors.get(id))
    : observationOptions(state, body);
  const { columns, columnDefs, sort, remove, archive } = options;
  const selectionActions = [{
    key: 'details', label: S.TAB_DETAILS,
    enabled: rows => rows.length === 1,
    onClick: rows => details(rows[0][0]),
  }];
  if (edit && archive) selectionActions.push(archive);

  function syncQuery() {
    const params = new URLSearchParams(location.search);
    params.delete(keys.search);
    writeTableState(params, table, keys);
    navigate(params);
  }

  const table = new TableWrapper({
    container: root.querySelector('.bosco-point-list'),
    selectionHost: root.querySelector('[data-target="point-actions"]'),
    digest: { columns, rows: [] }, rowsPerPage: 15, sort, columnDefs, labels: S.TABLE_LABELS,
    toolbar: { export: null, actions: [{ label: S.BOSCO_CLOSE_TABLE, onClick: close }] },
    onSearch: syncQuery, onSort: syncQuery, onSelectionChange: highlight,
    selectable: true, canModify: !!edit, selectionActions,
    onRowClick: id => (edit || details)(id),
    actions: { onEdit: edit, onDeleteSelected: remove },
  });

  // Panning and resizing update the URL too. Only rebuild the rows and
  // markers when their source or filters change.
  return {
    update(points, filter, redraw) {
      const changed = source !== points;
      if (changed) {
        source = points;
        candidates = filter(points);
        table.setData({ columns, rows: candidates.map(options.row) });
      }
      applyTableState(table, readTableState(new URLSearchParams(location.search), keys), sort);
      if (!changed && !redraw && lastSearch === table.getSearchText()) return null;
      lastSearch = table.getSearchText();
      const visible = new Set(table.getFilteredRows().map(row => row[0]));
      return candidates.filter(point => visible.has(point.id));
    },
    toggle: id => table.toggleSelection(id),
    selected: () => table.getSelectedRows(),
    destroy: () => table.destroy(),
  };
}
