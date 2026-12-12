import assert from 'node:assert/strict';
import { Element, installDOM } from '../../../../../test/js-dom.mjs';
import { COL_PARCEL_ID, COL_REGION_ID, FIELD_REGION_ID, ROW_ID } from './constants.js';
import * as S from './strings.js';
import { parcelUrl, withParcelLinks } from './parcel-links.js';

installDOM();
const columns = [ROW_ID, S.COL_PARCEL, COL_PARCEL_ID, COL_REGION_ID];
const source = {[S.COL_PARCEL]:{label:'Parcel', type:'natural', width:'85px', searchMatch:'exact'}};
const defs = withParcelLinks(source, columns);
assert.equal(source[S.COL_PARCEL].renderCell, undefined, 'Shared input metadata stays unchanged');
assert.equal(defs[S.COL_PARCEL].label, 'Parcel');
assert.equal(defs[S.COL_PARCEL].width, '85px');
assert.equal(defs[S.COL_PARCEL].searchMatch, 'exact');
assert.equal(defs[COL_PARCEL_ID].hidden, true);
assert.equal(defs[COL_REGION_ID].hidden, true);
for (const [parcel,region,name] of [[44,12,'1'],[55,13,'1'],[44,12,'Renamed <parcel>']]) {
  const cell = new Element('td');
  defs[S.COL_PARCEL].renderCell(cell,name,[7,name,parcel,region]);
  const link = cell.querySelector('a');
  assert.equal(link.href,`/bosco?c=${region}&v=1&pa=${parcel}`);
  assert.equal(link.textContent,name,'Labels are text, independently of URL identity');
  assert.equal(link.className,'parcel-link');
  for (const modifiers of [{ctrlKey:true},{metaKey:true},{shiftKey:true},{altKey:true},{button:1}]) {
    let prevented = false;
    link.listeners.click[0]({...modifiers,preventDefault(){prevented=true;}});
    assert.equal(prevented,false,'Modified clicks retain ordinary link behavior');
  }
}
for (const invalid of [null,undefined,true,false,0,-1,1.5,'44','44x',Infinity,Number.MAX_SAFE_INTEGER+1]) {
  assert.equal(parcelUrl(invalid,44),null);
  assert.equal(parcelUrl(12,invalid),null);
  const cell = new Element('td');
  defs[S.COL_PARCEL].renderCell(cell,'1',[7,'1',invalid,12]);
  assert.equal(cell.querySelector('a'),null);
  assert.equal(cell.textContent,'1');
}
for (const missing of [COL_REGION_ID,COL_PARCEL_ID]) {
  const subset=columns.filter(key=>key!==missing);
  const cell=new Element('td');
  withParcelLinks(source,subset)[S.COL_PARCEL].renderCell(cell,'1',subset.map(key=>({
    [ROW_ID]:7,[S.COL_PARCEL]:'1',[COL_REGION_ID]:12,[COL_PARCEL_ID]:44,
  })[key]));
  assert.equal(cell.querySelector('a'),null,'Legacy digests remain readable without guessing an identity');
}
assert.equal(withParcelLinks(source,[ROW_ID]),source,'Tables without a parcel column are unchanged');
const planColumns = [ROW_ID, S.COL_PARCEL, FIELD_REGION_ID, COL_PARCEL_ID];
const planDefs = withParcelLinks(source,planColumns,{regionColumn:FIELD_REGION_ID});
const planCell = new Element('td');
planDefs[S.COL_PARCEL].renderCell(planCell,'1',[7,'1',12,44]);
assert.equal(planCell.querySelector('a').href,'/bosco?c=12&v=1&pa=44');
assert.equal(planDefs[FIELD_REGION_ID].hidden,true);
console.log('Parcel links: stable identities, renamed labels, hidden IDs and native link behavior passed');
