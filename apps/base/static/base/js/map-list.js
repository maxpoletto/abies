/** The summary reflects the included rows even when a layer is hidden. */
export function setChoiceSummary(input, chosen, total, disabled = false) {
  input.disabled = !!disabled || !total;
  input.checked = total > 0 && chosen === total;
  input.indeterminate = chosen > 0 && chosen < total;
}

/** A whole-row checkbox for map layers without separate editing actions. */
export function mapListRow(host, id, name, onChange, swatch = null) {
  const row = document.createElement('li');
  row.className = 'map-workspace-list-row';
  const label = document.createElement('label');
  label.className = 'map-workspace-list-choice';
  const slot = document.createElement('span');
  slot.className = 'map-choice-control';
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.value = String(id);
  input.addEventListener('change', onChange);
  slot.appendChild(input);
  label.appendChild(slot);
  if (swatch) label.appendChild(swatch);
  const text = document.createElement('span');
  text.className = 'map-workspace-list-label';
  text.textContent = label.title = name;
  label.appendChild(text);
  row.appendChild(label);
  host.appendChild(row);
  return input;
}
