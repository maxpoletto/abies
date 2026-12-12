/** Reuse one precomputed region outline while moving between parcel details. */
import * as cache from '../../base/js/cache.js';

export class MapLocator {
  constructor(host) {
    this.host = host;
    this.dataId = null;
    this.parcelId = null;
  }

  show(scope) {
    this.parcelId = scope?.parcelId ?? null;
    const dataId = scope ? `region_locator_${scope.regionId}` : null;
    if (dataId !== this.dataId) {
      this.dispose?.();
      this.dataId = dataId;
      if (dataId) {
        cache.register(dataId, `/api/bosco/locators/${scope.regionId}/`);
        this.dispose = cache.onUpdate(dataId, () => this.render());
        // This decorative image can be absent while the worker catches up.
        cache.load(dataId).catch(() => {});
      }
    }
    this.render();
  }

  render() {
    const data = this.dataId ? cache.get(this.dataId) : null;
    if (data === this.renderedData && this.parcelId === this.renderedParcel) return;
    this.renderedData = data;
    this.renderedParcel = this.parcelId;
    this.host.replaceChildren();
    this.host.hidden = !data?.parcels.length || this.parcelId != null
      && !data.parcels.some(parcel => parcel.id === this.parcelId);
    if (this.host.hidden) return;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', data.view_box.join(' '));
    svg.setAttribute('aria-hidden', 'true');
    for (const parcel of data.parcels) {
      const path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', parcel.path);
      path.dataset.parcelId = parcel.id;
      path.classList.toggle('is-selected', this.parcelId == null || parcel.id === this.parcelId);
      svg.appendChild(path);
    }
    this.host.appendChild(svg);
  }

  destroy() {
    this.dispose?.();
    this.dataId = null;
    this.host.replaceChildren();
    this.host.hidden = true;
  }
}
