/** Admin-only inventory. Opening this tab never contacts Microsoft. */
import { fetchJSON, postJSON } from '../../base/js/api.js';
import { ROW_ID } from '../../base/js/constants.js';
import { fmtDecimal, fmtInt } from '../../base/js/format.js';
import * as S from '../../base/js/strings.js';
import { TableWrapper } from '../../base/js/table.js';
import { wireCollapsibleToggle, showConfirmModal } from '../../base/js/ui-widgets.js';

const URL = '/api/impostazioni/backup/';
const B = S.BACKUP;
const columns = [ROW_ID, B.date, S.COL_TYPE, B.local, B.remote, B.verified];
const timestamp = iso => iso.slice(0, 19).replace('T', ' ');

function size(bytes) {
  if (bytes == null || bytes === '') return '—';
  let unit = 0;
  while (bytes >= 1024 && unit < B.units.length - 1) {
    bytes /= 1024;
    unit++;
  }
  return fmtDecimal(bytes, unit ? 2 : 0) + ' ' + B.units[unit];
}

function record(item, id) {
  const type = item.reason === 'scheduled' ? B.scheduled : item.reason === 'predeploy' ? B.predeploy : B.other;
  const verified = item.verified ? S.TABLE_LABELS.boolYes : S.TABLE_LABELS.boolNo;
  return [id, timestamp(item.created_at), type, item.local_bytes, item.remote_bytes,
    item.remote_bytes == null ? '—' : verified];
}

export function wireBackups(root) {
  const form = root.querySelector('form');
  const fields = form.elements;
  const controls = form.querySelector('fieldset');
  const message = form.querySelector('[role=status]');
  const error = root.querySelector('[role=alert]');
  const state = {};
  const sizes = { type: 'number', className: 'num', formatter: size, width: '130px' };
  wireCollapsibleToggle(root.querySelector('.collapsible-header'), root.querySelector('.collapsible-body'));

  function render(data) {
    state.version = data.version;
    const local = data.archives.filter(a => a.local_bytes != null);
    const available = data.archives.filter(a => a.remote_bytes != null).length;
    const total = local.reduce((bytes, a) => bytes + a.local_bytes, 0);
    root.querySelector('[data-field=summary]').textContent = local.length
      ? B.summary(fmtInt(local.length), size(total), timestamp(local[0].created_at)) : B.empty;
    const checked = data.checked_at ? B.checked(timestamp(data.checked_at)) : B.pending;
    root.querySelector('[data-field=cloud]').textContent = data.connected
      ? B.cloud(B[data.frequency], fmtInt(data.sent), fmtInt(available), fmtInt(data.verified)) + ' · ' + checked
      : B.disconnected;
    error.textContent = [data.overdue && B.overdue, data.error].filter(Boolean).join(' ');
    const digest = {columns, rows: data.archives.map(record)};
    if (state.table) state.table.setData(digest);
    else state.table = new TableWrapper({
      container: root.querySelector('[data-target=backups]'), digest, rowsPerPage: 15,
      toolbar: {export: null}, labels: S.TABLE_LABELS, sort: {column: B.date, ascending: false},
      columnDefs: {
        [B.date]: {width: '185px'}, [S.COL_TYPE]: {width: '145px'},
        [B.local]: sizes, [B.remote]: sizes,
      },
    });
    for (const key of ['tenant', 'client_id', 'drive_id', 'path']) fields[key].value = data[key] || '';
    fields.frequency.value = data.frequency || 'weekly';
    fields.root.value = data.app_folder ? 'app' : 'drive';
    fields.client_secret.value = '';
    fields.client_secret.required = !data.client_id;
    fields.client_secret.placeholder = data.client_id ? S.SECRET_CONFIGURED : '';
    fields.disconnect.hidden = !data.connected;
  }

  async function submit(action) {
    const body = {action, version: state.version};
    if (action !== 'disconnect') {
      for (const key of ['tenant', 'client_id', 'client_secret', 'drive_id', 'path', 'frequency']) {
        body[key] = fields[key].value;
      }
      body.app_folder = fields.root.value === 'app';
    }
    controls.disabled = true;
    message.classList.remove('text-error');
    message.textContent = S.LOADING;
    try {
      const {data, status} = await postJSON(URL, body);
      if (!root.isConnected) return;
      if (status === 200 && action !== 'test') render(data);
      message.classList.toggle('text-error', status !== 200);
      message.textContent = data.message;
    } catch {
      message.classList.add('text-error');
      message.textContent = S.ERROR_NETWORK;
    } finally {
      controls.disabled = false;
    }
  }

  form.addEventListener('submit', e => { e.preventDefault(); submit('save'); });
  fields.test.addEventListener('click', () => { if (form.reportValidity()) submit('test'); });
  fields.disconnect.addEventListener('click', () =>
    showConfirmModal(B.confirm, () => submit('disconnect'), {confirmLabel: B.disconnect}));
  fetchJSON(URL).then(({data}) => {
    if (!root.isConnected) return;
    render(data);
    controls.disabled = false;
  }).catch(e => { error.textContent = e.data?.message || S.ERROR_NETWORK; });
  return state;
}
