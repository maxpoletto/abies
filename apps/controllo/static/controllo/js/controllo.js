/**
 * Controllo (audit) page: read-only sortable-table of change history.
 */

import * as cache from '../../base/js/cache.js';
import { fetchJSON } from '../../base/js/api.js';
import { dismiss, onDismiss, show, showError } from '../../base/js/modals.js';
import { TableWrapper } from '../../base/js/table.js';
import { cloneTemplate } from '../../base/js/templates.js';
import { showLoadingIn, wireCancelButtons } from '../../base/js/ui-widgets.js';
import {
  applyTableState, createPage, navigateWithParams, readTableState,
  tableSort, writeTableState,
} from '../../base/js/page-sync.js';
import * as S from '../../base/js/strings.js';
import { auditColumnDefs } from './columns.js';

const DATA_ID = 'audit';
const DATA_URL = '/api/controllo/data/';
const PAGE_PATH = '/controllo';
const CSS_URL = '/static/controllo/css/controllo.css';
const DEFAULT_SORT = { column: S.COL_TIMESTAMP, ascending: false };

let table = null;

cache.register(DATA_ID, DATA_URL);

const page = createPage({
  cssUrl: CSS_URL,
  dataIds: [DATA_ID],
  mount: buildPage,
  unmount: destroyPage,
  onQueryChange: applyParams,
  onUpdate: [[DATA_ID, data => table?.setData(data)]],
});

export const mount = page.mount;
export const unmount = page.unmount;
export const onQueryChange = page.onQueryChange;

function auditTable(container, digest, csvFilename, options) {
  return new TableWrapper({
    container, digest, csvFilename,
    columnDefs: auditColumnDefs(digest.columns, showDetails),
    canModify: false,
    labels: S.TABLE_LABELS,
    csvFormat: S.TABLE_CSV_FORMAT,
    ...options,
  });
}

function buildPage(el, params, data) {
  el.replaceChildren();

  const state = readTableState(params);
  table = auditTable(el, data, S.CSV_AUDIT, {
    sort: tableSort(state, DEFAULT_SORT),
    searchText: state.searchText,
    onSort: () => syncURL(),
    onSearch: () => syncURL(),
  });
}

async function showDetails(id) {
  const content = cloneTemplate('tmpl-audit-details');
  const host = content.querySelector('.audit-details');
  wireCancelButtons(content, dismiss);
  showLoadingIn(host);
  show(content);
  try {
    const { data } = await fetchJSON('/api/controllo/details/' + encodeURIComponent(id) + '/');
    if (!host.isConnected) return;
    host.replaceChildren();
    const details = auditTable(host, data, S.CSV_AUDIT_DETAILS);
    onDismiss(() => details.destroy());
  } catch {
    if (host.isConnected) showError(S.ERROR_NETWORK);
  }
}

function destroyPage() {
  if (table) { table.destroy(); table = null; }
}

function applyParams(params) {
  applyTableState(table, readTableState(params), DEFAULT_SORT);
}

function syncURL() {
  const params = new URLSearchParams();
  writeTableState(params, table);
  navigateWithParams(PAGE_PATH, params);
}
