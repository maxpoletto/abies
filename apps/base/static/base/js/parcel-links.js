/** Shared parcel navigation, independent of display names and table context. */
import { COL_PARCEL_ID, COL_REGION_ID } from './constants.js';
import { navigate } from './router.js';
import * as S from './strings.js';

export function parcelUrl(regionId, parcelId) {
  if (![regionId,parcelId].every(id => Number.isSafeInteger(id) && id > 0)) return null;
  return `/bosco?${new URLSearchParams({c:regionId, v:'1', pa:parcelId})}`;
}

export function withParcelLinks(columnDefs, columns, {regionColumn = COL_REGION_ID} = {}) {
  if (!columns.includes(S.COL_PARCEL)) return columnDefs;
  const region = columns.indexOf(regionColumn), parcel = columns.indexOf(COL_PARCEL_ID);
  return {
    ...columnDefs,
    [regionColumn]: {...columnDefs[regionColumn], hidden:true},
    [COL_PARCEL_ID]: {...columnDefs[COL_PARCEL_ID], hidden:true},
    [S.COL_PARCEL]: {
      ...columnDefs[S.COL_PARCEL],
      renderCell(cell, value, row) {
        const url = parcelUrl(row[region], row[parcel]);
        if (!url || value == null || value === '') { cell.textContent = value ?? ''; return; }
        const link = document.createElement('a');
        link.className = 'parcel-link';
        link.href = url;
        link.textContent = value;
        link.addEventListener('click', event => {
          if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          navigate(url);
        });
        cell.appendChild(link);
      },
    },
  };
}
