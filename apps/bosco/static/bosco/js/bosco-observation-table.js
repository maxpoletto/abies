import {
  DIGEST_OBSERVATIONS, FIELD_ARCHIVED, FIELD_REGION_ID, ROW_ID, VERSION,
} from '../../base/js/constants.js';
import { submitVersionedRows } from '../../base/js/forms.js';
import {
  applyTableState, readTableState, tableParamKeys, writeTableState,
} from '../../base/js/page-sync.js';
import * as S from '../../base/js/strings.js';
import { TableWrapper } from '../../base/js/table.js';
import { confirmDeleteSelection, versionedRows } from '../../base/js/table-delete.js';

const keys = tableParamKeys('o');
const defaultSort = { column: S.COL_DATE, ascending: false };
const columns = [
  ROW_ID, VERSION, S.BOSCO_OBSERVATION_CATEGORY, S.COL_DATE, S.COL_OPERATOR,
  S.COL_DESCRIPTION, S.COL_STATE,
];
const isArchived = row => row[columns.indexOf(S.COL_STATE)];
const statusLabel = archived => archived ? S.BOSCO_ARCHIVED : S.BOSCO_ACTIVE;

function digest(observations) {
  return {
    columns,
    rows: observations.map(o => [
      o.id, o.version, o.categoryNames.join(', '), o.date, o.operator, o.text, o.archived,
    ]),
  };
}

/** The table owns selection even when only the map and its action bar are visible. */
export function observationTable(root, state, { details, edit, deleteUrl, highlight, navigate, close }) {
  const container = root.querySelector('.bosco-observation-list');
  const selectionHost = root.querySelector('[data-target="observation-actions"]');
  const body = { [FIELD_REGION_ID]: state.regionId };
  const selectionActions = [{
    key: 'details', label: S.TAB_DETAILS,
    enabled: rows => rows.length === 1,
    onClick: rows => details(rows[0][0]),
  }];
  if (edit) selectionActions.push({
    key: 'archive',
    label: rows => isArchived(rows[0]) ? S.BOSCO_RESTORE : S.BOSCO_ARCHIVE,
    enabled: rows => rows.every(row => isArchived(row) === isArchived(rows[0])),
    onClick: rows => submitVersionedRows(
      DIGEST_OBSERVATIONS, versionedRows(rows, columns), '/api/bosco/observations/archive/',
      { body: { ...body, [FIELD_ARCHIVED]: !isArchived(rows[0]) } },
    ),
  });

  function syncQuery() {
    const params = new URLSearchParams(location.search);
    params.delete(keys.search);
    writeTableState(params, table, keys);
    navigate(params);
  }

  const table = new TableWrapper({
    container, digest: digest([]), rowsPerPage: 15, sort: defaultSort,
    columnDefs: {
      [VERSION]: { hidden: true },
      [S.BOSCO_OBSERVATION_CATEGORY]: { width: '150px' },
      [S.COL_DATE]: { type: 'date', width: '100px' },
      [S.COL_OPERATOR]: { width: '125px' },
      [S.COL_DESCRIPTION]: { width: '270px' },
      [S.COL_STATE]: { hidden: state.observationStatus !== 'all', formatter: statusLabel },
    },
    labels: S.TABLE_LABELS, selectionHost,
    toolbar: { export: null, actions: [{ label: S.BOSCO_CLOSE_TABLE, onClick: close }] },
    onSearch: syncQuery, onSort: syncQuery, onSelectionChange: highlight,
    selectable: true, canModify: !!edit, selectionActions,
    onRowClick: id => (edit || details)(id),
    actions: {
      onEdit: edit,
      onDeleteSelected: rows => confirmDeleteSelection({
        dataId: DIGEST_OBSERVATIONS, rows, columns, url: deleteUrl, body,
        descriptionColumns: [S.COL_DATE, S.COL_OPERATOR, S.COL_DESCRIPTION],
      }),
    },
  });

  // A pan or resize also updates the URL. Keep the rows and markers in place
  // unless the scoped observations or the search actually changed.
  let source, candidates, lastSearch;
  return {
    update(observations, filter, redraw) {
      const changed = source !== observations;
      if (changed) {
        source = observations;
        candidates = filter(observations);
        table.setData(digest(candidates));
      }
      applyTableState(table, readTableState(new URLSearchParams(location.search), keys), defaultSort);
      if (!changed && !redraw && lastSearch === table.getSearchText()) return null;
      lastSearch = table.getSearchText();
      const visible = new Set(table.getFilteredRows().map(row => row[0]));
      return candidates.filter(o => visible.has(o.id));
    },
    toggle: id => table.toggleSelection(id),
    selected: () => table.getSelectedRows(),
    destroy: () => table.destroy(),
  };
}
