import { mapListRow, setChoiceSummary } from '../../base/js/map-list.js';
import { roadStyle } from '../../base/js/map-palette.js';
import { vectorOptions } from '../../base/js/map-common.js';

/** Published roads for one compresa, independently switchable by type. */
export class BoscoRoads {
  constructor(map, features, panel, onToggle, {onSelect, capturesClicks = () => false} = {}) {
    this.map = map;
    this.groups = new Map();
    const controls = panel.querySelector('[data-target="road-types"]');
    controls.replaceChildren();
    this.all = panel.querySelector('[data-action="choose-matching"]');
    this.all.onchange = () => onToggle([...this.groups.keys()], this.all.checked);
    panel.hidden = !features.length;
    const style = {...roadStyle(), ...vectorOptions(map, 'roads')};
    for (const feature of [...features].sort((a, b) =>
      a.properties.sort_order - b.properties.sort_order ||
      a.properties.road_type.localeCompare(b.properties.road_type))) {
      const {name, road_type, road_type_id} = feature.properties;
      if (!this.groups.has(road_type_id)) {
        const checkbox = mapListRow(controls, road_type_id, road_type,
          () => onToggle([road_type_id], checkbox.checked));
        this.groups.set(road_type_id, {layer: L.featureGroup(), checkbox});
      }
      const tip = document.createElement('span');
      tip.textContent = name + ' · ' + road_type;
      L.geoJSON(feature, {
        style, bubblingMouseEvents: false,
        onEachFeature: (_, layer) => layer.on('click', event => {
          if (capturesClicks() || !onSelect) map.fire('click', event);
          else onSelect(feature);
        }),
      }).bindTooltip(tip, {sticky: true}).addTo(this.groups.get(road_type_id).layer);
    }
  }

  apply(hidden, hideGroup = false) {
    let chosen = 0;
    for (const [id, {layer, checkbox}] of this.groups) {
      checkbox.checked = !hidden.includes(id);
      checkbox.disabled = hideGroup;
      if (checkbox.checked) chosen++;
      if (checkbox.checked && !hideGroup) layer.addTo(this.map);
      else layer.remove();
    }
    setChoiceSummary(this.all, chosen, this.groups.size, hideGroup);
  }
}
