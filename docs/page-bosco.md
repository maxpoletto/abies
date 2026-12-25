# Bosco page

## Overview

The "bosco" page provides insight into forest health and productivity.

The main view is map-based. Some data (e.g., harvest amount by region) is
displayed on the map directly. For other data, the map serves as a parcel- or
region-selection surface and the app then displays a full-page modal with
information about that area.

Information provided:

1. Parcel metadata
2. Dendrometric information by diameter class and species.
3. Historical production by parcel and region
4. Preserved trees (PAI)
5. Field observations
6. Satellite data
7. Planned harvest volumes and parcel cutting calendar, with printable maps.

## Visual appearance

The page layout is a map with sidebar, as described under `Maps` in
`ui-design-patterns.md`. The map fills the viewport; the navbar on the right
hosts (top to bottom):

1. Standard map nav header (status panel, region pulldown).
2. **Confini particelle** and **Viabilità**.
3. **Mode** radio group (the page's primary control):
   - Caratteristiche (default)
   - Evoluzione
   - Piante ad accrescimento indefinito
   - Osservazioni
4. Per-mode controls (see below).

The question mark below the sidebar toggle opens **Guida a Bosco**, with an
overview of the map modes and explanations of NDVI, NDMI and EVI. **Chiudi**
and Escape close the guide and return to the map.

**Confini particelle** toggles parcel outlines in all modes. Thematic
fills, hover information, parcel clicks and printable maps remain available.
**Viabilità** appears for a compresa with published roads. Its list starts
collapsed. The switch hides or shows the entire layer, preserving the chosen
road types even when the list is closed.
Each checkbox controls one configured road type across the Bosco modes. Hidden
type IDs are stored in the `ns` query parameter, so reloading the page keeps
the selection. The overlay comes from `/api/geo/roads.geojson`. Bosco frames
the opening view around the parcel outlines. A compresa with roads and no
parcels opens on its roads.

### Hover and click on the map

- **Hover** on a parcel: a small unobtrusive label shows the region and parcel
  name (e.g., `Valverde 11`, `Pianalto 2a`) and below it, the parcel type
  (Fustaia or Ceduo) and area (e.g., "Fustaia 24,3 ha", "Ceduo 7,9 ha").
  Uses the same mechanism as Campionamenti maps. Characteristics add their
  displayed value; the cutting calendar lists all planned harvest years.
- In Caratteristiche and Evoluzione, **click** on a parcel opens the
  **per-parcel page** as a full-screen overlay above the map (see "Per-parcel
  page" below). Closing the overlay restores the map exactly as it was.
- In Caratteristiche and Evoluzione, **click** on empty map space (no parcel
  underneath) opens the **per-region page** for the currently selected region
  (the same layout as the per-parcel page, scoped one level up — see below).
  The **Riepilogo compresa** button below the region selector opens the same
  view in every mode, including for comprese without published outlines.
- In PAI mode, hovering shows a tree’s details. Clicking the tree selects it.
  Clicking elsewhere on the map prompts writers to add a tree. The form
  includes the coordinates and the parcel containing the point, if any.
- In Osservazioni mode, hovering shows observation details and the photo
  count. Clicking selects the observation. **Dettagli** opens its photos.
- **Click** on a published road opens a read-only modal in every map mode.
  It shows the road's name, type and horizontal length along its vertices.
  A road click does not also select the parcel beneath it. While the ruler
  is active, the same click places a measurement point instead.

### Road details

The road modal is available to every reader. **Chiudi** and Escape return to
the unchanged map. Altitude details load when the published terrain data for
the compresa cover the road and reflect its current map and terrain models.
They use local data and never initiate downloads or terrain processing.
Each road's details are loaded lazily into the shared client cache. Reopening
shows the cached result immediately while a conditional request checks for
changes. This check runs once per opening; subsequent terrain changes appear
the next time the modal opens. Road details remain cached between openings.

A 10 m DTM supplies the sampled minimum and maximum ground elevation along
the road. A 1 m DTM takes precedence and also supplies an elevation profile.
Missing 1 m elevations remain gaps; they are not filled with 10 m values.
Partial coverage is identified explicitly, and extrema refer to the covered
parts. Roads without usable terrain still show their basic metadata.

The profile starts at the lower end of the road. With partial coverage, Bosco
compares the first and last available elevations and keeps gaps at either end.
Equal elevations preserve the stored direction. The horizontal axis shows
distance along the road in meters. The vertical axis shows ground elevation
in meters in the DTM's vertical reference.

Samples are normally 5 m apart. Bosco also samples each 250 m section
boundary and the final endpoint. A shorter section can appear at either end
because the section boundaries stay at the same locations when the profile
is reversed.

Bosco smooths short bumps in the profile and uses the same elevations for
tooltips and grades. The minimum and maximum above the chart are the original
DTM sample extrema. Average gradient is the signed difference between the
profile elevations at the ends of a section divided by its horizontal length,
in percent. A section containing missing samples has no gradient estimate.

The vertical axis fits the available elevations each time the modal opens.
Checking **Asse verticale da zero** below the profile heading extends the axis
to include zero. Negative elevations remain visible in both modes.
Roads at least 1 km long use a distance axis ending at the next whole
kilometer, with every kilometer labeled. Shorter roads use 100 m intervals.
The plotted line still ends at the road's actual length. The DTM source note
appears in the paragraph below the profile; without a profile, it stays below
the elevation range.

Profile colors indicate the absolute average gradient in the bands 0–3%,
3–6%, 6–9%, 9–12%, 12–15% and ≥15%; each upper limit is exclusive. Gray
indicates an unavailable gradient. Tooltips show elevation, section distances
and signed gradient. Colors encode steepness independently of whether a
section ascends or descends. For unusually long roads, sampling and section
spacing increase to bound request size and processing time.

### Mode panels

- **Caratteristiche**

  Pull-down with a subset of the features from the "Visualizza caratteristiche"
  part of Boscoscopio:
  - Caratteristiche
    - Mappa di base
    - Età media (a)
    - Governo
    - Alt. media (m)
    - Pendenza media (%)
  - Produzione
    - Prelievo storico
    - Prelievo previsto
    - Calendario di taglio
  - Dati satellitari
    - NDVI
    - NDMI
    - EVI

  The basemap selector offers ready hillshade layers alongside OSM, Topo and
  Satellite, with a resolution badge for each choice. Bosco and Cartografia
  use the same controls. Topo shows through terrain gaps and beyond the
  prepared rectangle. One-metre terrain has native tiles through zoom 20.
  [Terrain layers and coverage](terrain-models.md#map-display)

  Below the pulldown, a checkbox for "Aree catastali" (default unchecked, uses
  computed surface area from parcel geometries).

  **Mappa di base** (`q=0`) shows parcel outlines without a visible fill, using
  bright yellow (`#ffff00`) on Satellite, red (`#ff0000`) on Topo, and dark
  green (`#006400`) on OSM.
  Changing the basemap updates the outlines. Hover details and parcel clicks
  remain available; tooltips show parcel type/area without a metric value, and
  there is no value legend or satellite overlay. Existing links/defaults keep
  their metric IDs; Età media remains the default. Its printable map labels
  parcel names and forest type without a characteristic value, under the
  heading **Confini**.

  If harvest volume ("prelievo") is shown, then we also display another checkbox,
  "Valori per ettaro" (default unchecked) to display normalized per-hectare
  productivity.

  For "Prelievo previsto" and "Calendario di taglio", a shared "Piano di taglio"
  selector appears immediately
  above "Aree catastali". It lists plans with their year ranges. All readers
  can browse plans; changing the selection sets the `hp` URL parameter and
  projects the cached forecast snapshot onto that plan. It does not write to
  the database. Without `hp`, Bosco uses the explicitly active plan, falling
  back to a plan containing the current year with the greatest end year.
  No plans produces a disabled empty control with an explanatory message.
  The operational active flag is edited in **Modifica piano** and determines
  new Ipso martellata choices independently of Bosco browsing.

  "Calendario di taglio" colors parcels by their first planned harvest year.
  The yellow–dark-green scale spans the selected plan's entire year range,
  consistently across comprese (a single-year plan uses yellow). Tooltips list
  all distinct harvest years in order. Ceduo and fustaia both participate,
  including completed interventions and those without a volume estimate;
  region-wide interventions are excluded. Unscheduled parcels use a neutral
  fill and "Nessun taglio previsto". Calendar years are never divided by area.

  **Mappa stampabile…** is available for every field in the **Caratteristiche**
  and **Produzione** groups, to all roles. Satellite fields have no print action.
  Age labels use whole years (`a`); missing ages use `-`, and a recorded zero
  is shown as `0 a`. Governo labels show
  the localized forest type (`Ceduo` or `Fustaia`), or `-` if unavailable.
  Average altitude uses the mean of the parcel's minimum and maximum altitude,
  rounded to whole meters (`m`), or `-` if either bound is missing.
  Average slope uses the stored parcel slope rounded to a whole percentage
  (`%`); zero is valid, while a missing measurement is shown as `-`.

  Historical harvest labels sum all recorded harvests per parcel and use whole
  quintals (`q`). The **Valori per ettaro** choice is honored: normalized labels
  use two decimal places (`q/ha`) and the same area selected by **Aree catastali**
  on the map. The heading legend identifies that area source, and the filename
  adds `_per_ettaro`. A parcel with no harvest records shows zero; a missing or
  zero area produces `-` in per-hectare mode. The button stays disabled until
  the historical harvest digest has loaded.

  Forecast labels use the selected plan's estimated volume per parcel in cubic
  meters, with two decimal places (`m³`, or `m³/ha` for **Valori per ettaro**).
  The area choice and missing-area rules match historical harvest printouts.
  A parcel with no estimated volume shows zero. The subtitle identifies the
  plan and its forest-type year ranges as on the calendar, and the filename
  includes the plan's year range. Forecast printing requires a loaded plan
  snapshot.

  The action opens a modal for the entire selected compresa, independently of
  map pan/zoom. A **Scala** input shows `1 :` and a positive integer denominator
  (default `10000`, with suggestions `5000`, `10000`, `25000`). Changing it
  updates the preview, the north-up bounding rectangle's dimensions in cm,
  and the recommended sheet and orientation. The smallest suitable sheet from
  A4, A3, A2, A1 and A0 includes margins, headings and any label callouts.
  Geometry retains the requested physical scale; it is never resized to fit.
  Invalid scales and layouts exceeding A0 show an inline error and disable
  downloading. **Scarica PDF** downloads that same snapshot on the recommended
  sheet. The PDF heading records the scale; print at 100% / actual size on that
  paper to retain it. Resizing the PDF when embedding it in another document
  also changes the physical scale. The white page has
  black parcel boundaries and labels containing parcel name with a forest-type
  marker (`2a (C)` for ceduo, `1 (F)` for fustaia), followed by the selected
  value. It contains no raster basemap or parcel fill colors. Calendar
  labels show all planned years (`-` for unscheduled parcels). Plan subtitles
  use the plan's own name without an added "Piano di taglio:" prefix, followed
  by separate year ranges, for example
  `(fustaia 2027-2040, ceduo 2027-2050)`. Ranges use scheduled parcel
  interventions across the entire selected plan; a type with no interventions
  is omitted, and a single-year range is shown once.

  An 8 pt legend under the heading reads
  `(C) = Ceduo, (F) = Fustaia, (-) = Nessun taglio previsto.` for the calendar;
  other metrics use `(-) = Dato non disponibile.`
  The footer contains the export date and any selected-source attribution.

  Parcel names are 9 pt and values 8 pt. Labels fit inside parcel boundaries
  when possible, using wider value lines where space permits; narrow parcels
  use margin callouts. Callout columns are reserved only where needed and do
  not reduce the map scale. Split geometries are
  combined into one parcel label. Missing/unmatched geometries and layouts
  that cannot fit legibly produce an explanatory error, rather than omitting
  parcels. Preview and download retain their data snapshot even if a
  background refresh arrives. Calendar and forecast buttons are disabled while
  no plan snapshot is available; the other fields need no harvest plan.

  PDFs contain vector lines and selectable text, and can be included directly
  in LaTeX via `graphicx`, for example
  `\includegraphics[width=\linewidth]{calendario_taglio_Valverde_2026-2040.pdf}`.
  Use `trim`/`clip` if the document needs tighter margins. Geometry and labels
  share one layout between preview and PDF; see [map architecture](ui-maps.md).

  The modal stays open after downloading so another scale can be tried. Its
  action row contains **Chiudi** and the green **Scarica PDF** button.

  The **Scala** label uses 16 px text and sits on the same line as `1 :` and
  its input. The sidebar print action has no A4-only help text.

  **Strati cartografici** offers **Strade e sentieri**, **Corsi e specchi
  d’acqua**, and **Curve di livello**. Available layers start checked; empty
  layers remain disabled. The modal uses the same parcel data and print
  layers for preview and download. If the catalog has no matching print
  revision, the modal explains why the layers are unavailable and offers
  the plain parcel PDF. Late results after dismissal are discarded.
  Readers have the same context access as writers.

  Roads are gray, tracks/paths dashed, water blue with pale blue polygon fills
  preserving islands, and contours light brown with stronger 100 m index lines.
  Index elevations use 8 pt labels where there is room without overlapping
  parcel labels. Context paths are clipped to the map area, above which black
  parcel boundaries and labels remain visible. Parcel geometry retains its
  selected scale and extent; nearby downloaded context can occupy spare map
  space. The footer adds attribution only for selected sources and participates
  in paper sizing. Contours use the finest available DTM. The layer controls
  show the contour interval and indicate when the worker used Copernicus
  GLO-30, a roughly 30 m surface model that includes vegetation.

- **Evoluzione**

  Pull-down for the metric and two date pickers. Satellite metrics use
  year-month choices and follow Boscoscopio's "Visualizza differenze" behavior
  with "limita al bosco" always true. Prelievo uses years for which historical
  production data exists and maps `(to-year q.li) - (from-year q.li)` per
  parcel.

  Below the pickers, checkboxes for "media per particella" and "aree catastali";
  Prelievo also shows "valori per ettaro". By default satellite maps render
  the detailed pixel heatmap; "media per particella" switches to the
  precomputed per-parcel means.

  Map shows red-to-green diff heatmap (new − old).

- **Piante ad accrescimento indefinito**

  The parcel and species lists show counts for the selected compresa. Each
  list has a tri-state **Tutte** checkbox. The summary above the lists counts
  trees matching both filters and the table search, including trees outside
  the viewport. Trees without coordinates count toward the total and remain
  searchable in the table. The summary also shows how many lack coordinates.

  **Tabella** opens a sortable table below the map, or fills the workspace
  on a phone. It shows 15 rows per page, sorted by parcel and then tree
  number. Each row shows the latest measurement, with the same species
  color as the map and the sidebar. **Misurata** indicates whether the
  height was measured or estimated. A dash means the height is unknown.

  Checking a row highlights the corresponding tree in orange. Clicking a
  tree on the map also brings the selection to the top of the table, most
  recently selected first. **Raggruppa** does the same for rows checked
  by hand. Changing filters clears the selection. Closing the table keeps
  the search active, with a button to clear it in the sidebar.

  **Dettagli** shows one tree’s measurements, estimated birth year,
  coordinates, GPS accuracy and notes. With no selection, clicking a row
  opens these details for readers and the edit form for writers. Writers
  can also use **Modifica** with one tree selected or **+ Aggiungi** to
  enter a new tree. When the number is left blank, Abies assigns the next
  number in the parcel. Entering coordinates suggests the containing
  parcel. The writer can change it before saving.

  New-tree species choices exclude historical `Altro` and include `Altra
  conifera` / `Altra latifoglia`. Editing an existing Altro tree preserves its
  species; both the form and direct POST validation enforce this boundary.

  **Elimina** removes the selected physical trees and all their measurements,
  including measurements in other surveys and those without a PAI number.
  The confirmation lists the affected PAI entries, the number of measurements
  and the survey names. Survey visits and marks remain intact. If a mark still
  references a tree, Abies keeps its underlying record. Abies blocks deletion
  if a tree has measurements in another compresa or if its history changes
  during confirmation. To remove just one measurement, the writer can use
  the corresponding survey in Campionamenti.
  [Controllo](page-controllo.md) groups the removed measurements in one
  **Alberi PAI** event for the compresa and reports how many physical trees
  were removed. The breakdown retains each measurement's survey.

- **Osservazioni**

  **Stato**, the category checkboxes and the **Da** and **A** month selectors
  filter the map and **Tabella** together. The category heading includes a
  tri-state **Tutte** checkbox. The sidebar shows how many observations match.
  **Tabella** opens the searchable table below the map or fills the workspace
  on a phone. The table and the map share a selection and action bar.

  Writers see a `+ Aggiungi` button. Clicking it opens the standard
  `Nuova osservazione` modal for the current region with blank coordinates;
  clicking a blank map point in Osservazioni mode opens the same modal with
  lat/lon prefilled.

  The [observation guide](page-osservazioni.md#bosco-observations-layer)
  describes selection, photos, editing and archiving. Observations with an
  explicit region are shown even when their coordinates fall outside all parcel
  polygons. Legacy observations without a region are shown only when geometry
  can assign them to the current region.

### Map conventions

When mapping parcel types, coppices are yellow, high forest green.

When mapping values in a positive range ([0, 1], > 0, etc.), color range is
yellow-green (low) to dark-green (high).

When mapping values in a range around 0 (e.g., differences in NDVI values, [-1,
1]), range is red (min) to white (0) to green (max). Ranges are normalized to be
symmetric around 0 ([a,b] --> [-max(abs(a),abs(b)), max(abs(a),abs(b))]).

Heatmaps are rendered per pixel, unless "media per particella" is selected, in
which case the average pixel value per parcel is computed, and that value is
applied to every pixel in the parcel (behavior identical to "Boscoscopio").

## Per-parcel and per-region page

Reached by clicking a parcel on the map (per-parcel). **Riepilogo compresa**
or a click outside the parcels opens the currently selected region.
Rendered as a full-screen
overlay above the map; dismissable with Escape, the back button, or
a close button (x) at the top right.  The page is bookmarkable (the URL
encodes the scope) so it can be shared directly.

Both scopes use the same layout — the per-region view is useful
because many dendrometric stats (volume/ha, basimetric area/ha,
increment) are more meaningful at region level than at parcel level.
A small header at the top of the page indicates scope (regione |
regione + particella).

Beside the name, a 64 px high locator shows the region's parcel outlines.
The name occupies a consistent-width column so the locator stays in place
during keyboard navigation. The detail header is borderless.
The current parcel is filled in Abies green; region detail fills all parcels
green. Each parcel page uses the same north-up region extent, including
detached polygons and holes. The locator has no map tiles or controls.

The geographic worker prepares SVG paths from published parcel geometry,
simplified at subpixel precision in Web Mercator. One compressed path set
serves every parcel in the region. The browser applies the shared colors and
changes the highlight locally when navigating between parcels.
Self-intersecting legacy rings are normalized for this display without changing
their stored boundaries.

The worker checks parcel identities, versions and publication status during
its normal loop. A changed border, parcel addition, deletion or reassignment
reframes the entire affected region. Roads, drawings and name-only changes do
not replace the locator data. Each complete regional file is published by
atomic replacement under `data/digests/region_locator_<region-id>.json.gz`.
Initial imports and missing files are handled by the same worker pass,
independently of satellite credentials and terrain downloads.

`/api/bosco/locators/<region-id>/` serves these paths with a content ETag through
the shared client cache. Visible locators use the normal five-minute refresh;
opening another region revalidates its cached data. The locator is omitted
when no published geometry is available or its initial processing is pending.

The page is a single scrollable column of collapsible sections,
following the standard Abies idiom:

1. **Caratteristiche** (open by default)
   - Location, altitude min/max, esposizione, pendenza.
   - Surface area: cadastral and computed.
   - Comparto, Governo (Fustaia / Ceduo).
   - For parcels only: età media (a).
   - `Esporta`: downloads canonical `particelle.csv` rows for the current
     parcel or region. `Esporta tutto`: downloads all parcels in all regions.
     Exported CSV rows begin with `Compresa`, `Particella`, `Comparto`,
     `Governo`.
   - Descrizione vegetazione ("soprassuolo") (free text, multi-paragraph).
   - Descrizione geologia ("stazione") (free text, multi-paragraph).

   Writers see `Modifica` only for parcel detail, where it opens the standard
   metadata form. `Comparto` is editable there; `Governo` is derived from the
   selected comparto. Region detail is aggregate-only and has no edit action.
   Saving parcel area or governance patches `parcels` optimistically and marks
   `harvest_plan_items` plus `future_production` stale because both denormalize
   parcel area/type (including region-wide area totals). Those two full client
   caches are evicted by the save response.

2. **Dendrometria** (closed by default)
   - Species filter: a not very tall checkbox list of species to be displayed in
     the following graphs, with a tri-state **Tutte le specie** checkbox.

   - Units checkbox for the  ("Per ettaro"): if checked, data in the quantity
     charts is per hectare, otherwise for the whole parcel/region. (Default checked.)

   - Quantity charts: Three stacked-bar charts (stacked by species), for three
     parameters, all with x-axis = a five-centimeter diameter class. Class
     boundaries follow the site-wide **Classi diametriche** setting documented
     in `page-impostazioni.md` (centered, shifted up, or shifted down).
     - Tree count ("Numero alberi"), y-axis = number of trees
     - Tree total volume ("Volume totale"), y-axis = total volume
     - Tree basimetric area ("Area basimetrica"), y-axis = total basimetric area

   - Average height: scatter plot of individual trees x-axis = diameter, y-axis
     = height. Fit curves (with regression coefficients) plotted for species
     with more than N data points.

   - Percentage growth: line graph, one line per species, x-axis = diameter class, y-axis =
     Pressler percentage volume growth for diameter class.

   The choice of surveys used for this data is made in the settings page, see
   page-impostazioni.md. If no survey exists, displays a message to that effect.

   For every graph, displays the number of trees used to compute the data.

3. **Produzione storica**
   - Units checkbox as above: if checked, production is per hectare, otherwise
     per parcel/region.
   - Stacked bar chart of monthly/yearly q.li harvested in this scope (parcel or
     region), otherwise identical to the chart in Prelievi (see page-prelievi.md
     > Produzione).

   The compresa view adds **Prelievo medio negli anni di taglio**, in m³/ha.
   **Tutte le particelle**, **Solo ceduo**, and **Solo fustaia** use each
   parcel's current governo. The year selectors default to the full period.
   Both the report and compresa chart use prelievi assigned to a parcel and
   exclude Catastrofato and Fitosanitario, including those with a parcel.

   The yield is the volume in the report divided by the hectares counted.
   Several prelievi from one cantiere contribute one cut. A cantiere spanning
   several years contributes its entire volume and area in the year of its
   first recorded prelievo. Unlinked historical prelievi are grouped by parcel
   and calendar year. A coppice cut uses the positive **Superficie intervento**
   from its cantiere. Without a recorded intervention area, the parcel-year
   uses the full cadastral area once, including when other cuts in that same
   parcel-year have recorded areas. When every cut in the parcel-year has a
   recorded area, their areas are summed. A parcel-year with no available area
   appears in the details and contributes neither hectares nor volume to yield.

   The summary shows the volume and area used and how many parcels and harvest
   years they represent. **Dettaglio del calcolo** lists the harvest years,
   parcel, governo, volume, area, and area source for each parcel-year.
   The sortable table fills the workspace and shows 15 rows per page. Numeric
   values are right-aligned, and an unavailable area displays as `-`.
   **Esporta** downloads all rows in the current selection as CSV. The chart
   keeps the actual dates of the prelievi and includes inactive years within
   the selected period.
   **Apri in Prelievi** opens the compresa's full harvest records.

Sections render lazily on first expand.

## URL structure

- Path: `/bosco`
- Query parameters are grouped below by purpose.  See "Query parameter
  details" further down for per-mode specifics.

### Map and page-level controls

- `mt=o|t|s|h<resolution>` — OSM, Topo, Satellite or a terrain resolution,
  such as `h1m` or `h10m`. Default: `s`.
- `mc=NN.NNNNNN,NN.NNNNNN` — map center (lat,lng).  Absent → fits the
  active region's bounding box.
- `mz=NN` — map zoom.  Absent → fits the active region.
- `hp=N` — harvest plan viewed in planned-volume and cutting-calendar maps.
  Absent or unknown → the active/date-based default described above.
- `c=N` — id of the active region.  Effectively always present
  (every page state is scoped to one region; see also CLAUDE.md
  "Maps").  Stale `c=N` (deleted region) falls back to the first
  region by name.
- `nb=1` hides parcel outlines. `nr=1` hides all roads, and `ns=` lists
  the individually hidden road types.
- `m=1|2|3|4` — mode: 1 = Caratteristiche (default), 2 = Evoluzione,
  3 = Piante ad accrescimento indefinito, 4 = Osservazioni.

### Per-parcel / per-region overlay

- `v=1|2` — overlay open: `1` = per-parcel, `2` = per-region.
  Absent → no overlay (the default map view).
- `pa=N` — id of the parcel for the per-parcel overlay; required if
  `v=1`.  Same convention as Prelievi (see `prelievi.md`).
- `vo=<tokens>` — open sections within the overlay.  Single-char
  tokens, order irrelevant.  Tokens: `m` = Metadati (Caratteristiche),
  `d` = Dendrometria, `p` = Produzione storica,
  Absent → all sections open. Explicit empty (`?vo=`) → all closed.
- `ds=<id list>` — Dendrometria visible-species filter:
  comma-separated `species.id` values (e.g., `3,5,11`).  Absent →
  all species visible.
- `hg=coppice|highforest` — governo filter in the compresa production report.
  Absent → all parcels.
- `hy1=YYYY`, `hy2=YYYY` — first and last year in the production report.
  Absent bounds use the compresa's first and last year with ordinary prelievi.

When the overlay is closed, all `v=`/`pa=`/`vo=`/`ds=`/`hg=`/`hy1=`/`hy2=`
params are stripped from the URL — closing returns the user to a
clean map state.  Reopening uses the documented defaults.

### Mode-specific parameters

See "Query parameter details" below for the full list per mode.
Cross-mode summary:
- Caratteristiche (`m=1`): `q=` metric id, `fa=` parcel-average satellite flag, `fc=` cadastral flag, `fh=` per-hectare harvest flag.
- Evoluzione (`m=2`): `q=`, `d1=`/`d2=`, `fa=`, `fc=`, `fh=`.
- PAI (`m=3`): `pp=` parcel list, `ps=` species list. `pl=1` opens the table.
  `pf=`, `psc=` and `pso=` hold the search, sort column and order.
- Osservazioni (`m=4`): `oc=` category list, `oy1=`/`oy2=` inclusive month
  range (`YYYY-MM`). A year alone covers the full calendar year.
  `oa=archived|all` sets the status filter (default active). `ol=1` opens
  the table. `of=`, `osc=` and `oso=` hold the search, sort column and order.

### Cross-page links into Bosco

- From Campionamenti: `/bosco?c=<region_id>&v=1&pa=<parcel_id>` to
  land on a per-parcel overlay; `s=` carries through if specified.
- From Piano di taglio: same pattern when a particella cell is
  clicked.
- From Prelievi: same pattern.

### Cross-page links out of Bosco (per-parcel overlay)

- *Produzione storica* → "Apri in Prelievi" opens `/prelievi?f=...` with
  URL-encoded column filters such as `compresa:Valverde particella:1`.
  A region overlay supplies only the region term; names containing spaces are
  quoted. The filters appear in the Prelievi text box, where they can be edited
  or cleared with "Azzera filtri".

### Query parameter details

#### Caratteristiche (`m=1`)

- `q=0`–`10` — metric id (`0` = boundaries only, `10` = cutting calendar),
  matching the entries in the Caratteristiche pulldown.
- `fc=1` — "aree catastali" checked.
- `fh=1` — "valori per ettaro" checked for harvest metrics (Caratteristiche) or `q=4` Prelievo (Evoluzione).
- `fa=1` — "media per particella" checked for satellite metrics. Unchecked satellite metrics render raster pixels; checked metrics render parcel averages from `timeseries.json`.

#### Evoluzione (`m=2`)

- `q=1`–`4` — metric id, matching the entries in the
  "parametro" pulldown.
- `d1=YYYYMMDD`, `d2=YYYYMMDD` for satellite metrics — start and end
  dates of the comparison. Year granularity uses `YYYY0101`; month granularity
  uses `YYYYMM01`.
- `d1=YYYY`, `d2=YYYY` for `q=4` Prelievo — historical production years.
  The rendered value is `(d2 q.li) - (d1 q.li)` for each parcel.
- `fa=1` — "media per particella" checked for satellite metrics. Unchecked satellite metrics render raster pixels; checked metrics render parcel averages from `timeseries.json`.
- `fc=1` — "aree catastali" checked.
- `fh=1` — "valori per ettaro" checked when `q=4` Prelievo.

#### Piante ad accrescimento indefinito (`m=3`)

- `pp=<id list>` — comma-separated `parcel.id` values within the
  active region (e.g., `12,13,17,42`).  Absent → all parcels in the
  region visible; explicit empty `pp=` → none visible.
- `ps=<id list>` — comma-separated `species.id` values (e.g.,
  `3,5,11`).  Absent → all species visible; explicit empty `ps=` → none visible.

#### Entity references

All entity references in URLs use integer ids (`c=`, `pa=`, `pp=`,
`ps=`, `ds=`), not names.  Names are unstable under rename; ids
keep shared/bookmarked URLs working.  The lookups are cheap because
the relevant digests (`parcels.json`, `species.json`, etc.) are
already loaded by the time the URL is parsed.

## Data tables

Bosco mixes page-specific digests with several it shares with other
pages. Loading is staged: a small set is eager on page entry to
render the map immediately; the rest is lazy on overlay-open or
mode-switch.

### Eager-loaded (page entry)

- **`parcels.json`** — denormalized parcel table.  Drives the
  Caratteristiche heatmap (parcel-level metrics) and the per-parcel
  page's *Metadati* section. Invalidated on `parcel` writes and on changes to
  the active/default structured survey, its sample-area radius/parcel, or its
  coppice tree rows because `Ceppaie / ha` is materialized here.

  Columns: `row_id`, `version`, `Region id`, `Compresa`, `Particella`, `Classe`,
  `Coppice`, `Area (ha)`, `Area cat. (ha)`, `Età media (a)`, `Località`,
  `Alt. min. (m)`, `Alt. max. (m)`, `Esposizione`, `Pendenza (%)`, `Tipo`
  (alto fusto / ceduo), `Soprassuolo`, `Stazione`, `Piano dei tagli`,
  `Sistema di esbosco`, `Ceppaie / ha`, `Intervallo interventi`,
  `Matricine / ha`. `row_id` = `parcel.id`;
  `Coppice` is the stable boolean from `parcel.eclass.coppice`; `Tipo` is
  its localized display label. `Ceppaie / ha` is materialized from the
  active/default structured dendrometric surveys. It counts distinct physical
  stumps per sample (`sample_id`, `tree_id`), not individual shoot measurements,
  and divides by the combined area of samples containing coppice stumps. Each
  sample's area enters the denominator once; a later visit in another selected
  survey contributes its stump count and area again. Samples containing only
  high-forest standards and unstructured samples are excluded. `version`
  participates in optimistic locking for parcel metadata edits.

- **`species.json`** — shared with Campionamenti and Piano di taglio.
  Used here for color-coded species swatches in the PAI mode lists
  and per-parcel charts.

### Lazy on PAI mode (m=3)

- **`preserved_trees.json`** — current preserved/PAI tree rows, derived
  from the latest `tree_sample` row with a non-null `preserved_number` for
  each `(parcel_id, preserved_number)` identity. Invalidated on preserved-tree
  sample writes.

  The lookup spans all surveys. New observations created with **+ Aggiungi**
  are written to the canonical free survey `Alberi da preservare`; other
  surveys may also contain preserved-tree observations. Bosco/PAI writes also
  invalidate the affected surveys' `sampled_trees_<id>` digests, the sample and
  survey summaries, dendrometry digests, and the audit digest. Editing a shared
  physical tree invalidates every survey that contains an observation of it.

  Columns: `row_id`, `version`, `Tree id`, `Parcel id`, `Species id`,
  `Compresa`, `Particella`, `Specie`, `Numero`, `Data`,
  `Anno di nascita stimato`, `D (cm)`, `h (m)`, `h misurata`, `Lat`, `Lon`,
  `Acc_m`, `Note`. `h (m)` is blank for historical PAI rows whose height
  is unknown.
  `row_id` = `tree_sample.id`; `Numero` is the parcel-scoped
  `preserved_number`. Sorted by `(Compresa, Particella, Numero)`.

  The sidebar lists, table and map share this digest. Parcel and species
  filters and the table search run in the browser.

### Lazy on Osservazioni mode (m=4)

- **`observations.json`** — point observations with text, categories, GPS,
  operator, and photo count. Invalidated on observation imports/writes.

  Columns: `row_id`, `version`, `region_id`, `category_ids`, `Data`, `Testo`,
  `Lat`, `Lon`, `Acc_m`, `Operatore`, `Categorie`, `photo_count`, `archived`.
  The digest also includes active observation categories as top-level metadata.
  **Dettagli** fetches the photos separately. The browser filters the digest.
  Parcel geometry supplies optional parcel names and a display
  fallback for legacy rows with no stored `region_id`.

### Lazy on per-parcel/per-region overlay open

- **`parcel_dendrometry.json`** — per-(parcel, survey, species, classe
  diametrica) aggregated stats.  Invalidated on `tree_sample` writes within any
  of the involved surveys, on change of dendrometry surveys, and when the
  site-wide diameter-class mode changes.

  The top-level `diameter_class_mode` metadata records the convention used to
  build the rows, allowing all consumers to use the same interpretation. The
  setting save evicts this full cache; its next Bosco read lazily regenerates
  it. `parcel_dendrometry_points.json` is not invalidated by this setting because
  it contains raw diameters, not classes.

  Columns: `row_id`, `Parcel id`, `Survey id`, `Species id`,
  `Compresa`, `Particella`, `Rilevamento`, `Area saggi (ha)`, `Specie`,
  `Classe diam. (cm)`, `N. alberi`, `Volume (m³)`, `Area bas. (m²)`, `Altezza media (m)`,
  `Incremento %`.  Sorted by `(Compresa, Particella, Rilevamento, Specie,
  Classe diam. (cm))`.

  Tree count, volume, and basal area are expanded client-side by sampled-area
  coverage: per-hectare values divide observations by `Area saggi (ha)`, and
  whole-scope values multiply by selected parcel/region area over
  `Area saggi (ha)`. Region-scope aggregation is also done client-side by
  summing across the region's parcels.

  `row_id` is a sequential synthetic index; this digest is read-only
  and does not participate in the standard edit/cache-update flow.

- **`parcel_dendrometry_points.json`** — per-tree points for the Dendrometria
  section's diameter/height scatter plot. If the active computed hypsometric
  parameter set has "Usa questi rilevamenti per i grafici altezza/diametro"
  enabled, it uses that set's source surveys, otherwise it uses the same
  active-survey setting as `parcel_dendrometry.json`. It is invalidated when
  dendrometry settings or active hypsometric parameters change.

  Columns: `row_id`, `Parcel id`, `Survey id`, `Tree id`, `Species id`,
  `Compresa`, `Particella`, `Rilevamento`, `Specie`, `D (cm)`, `h (m)`.
  `row_id` = `tree_sample.id`.  Read-only.

- **`future_production.json`** — cached snapshots for all harvest plans. Its
  top-level fields are `columns`, `default_plan_id`, and `plans`. The columns
  describe the per-year volume forecast for fustaia parcels with a non-null
  planned volume. `default_plan_id` identifies the active/date-based default,
  or is null if there is none.

  Each entry in `plans` contains `selected_plan` metadata (`id`, `name`,
  `year_start`, `year_end`), forecast `rows`, and `calendar`. The calendar has
  `{parcel_id, years}` entries with sorted, distinct planned years for every
  parcel-scoped item in that plan, including ceduo, missing volume estimates,
  and completed interventions. Region-wide items are excluded. An empty plan
  still supplies its identity and empty data arrays.

  The browser selects the requested or default entry and combines it with
  `columns` for both map views and their print output. Each plan's data appears
  only once in the response.

  The existing plan/item/parcel invalidations rebuild the entire snapshot;
  changing activation also invalidates it to refresh the default. Browsing
  a different plan leaves the shared cache and database untouched.

- **`prelievi.json`** — shared with Prelievi (already documented). Drives the
  per-parcel page's *Produzione storica* stacked bar chart, as in
  page-prelievi.md.
- **`/api/bosco/historical-production/<region-id>/`** — live snapshot for
  the compresa's *Produzione storica*, loaded when that section opens and
  revalidated by ETag while visible. Top-level `region_id` identifies the
  compresa for parcel links in the report. `rows` contains ordinary parcel-linked
  prelievi grouped by `month` (YYYY-MM), `parcel_id`, and `worksite_id`.
  Each row carries the parcel name and governo, cadastral and intervention
  areas, and the summed `mass_q` and `volume_m3` for that month. The browser
  filters the report and groups its monthly rows into cuts before applying
  the selected report years.

### Map data

- **Road details** — `/api/bosco/roads/<road_id>/detail/` reads one published
  road. The JSON response contains `name`, `road_type`, `length_m`, nullable
  `altitude` and nullable `profile`. Altitude supplies `min_m`, `max_m`, nominal
  `resolution_m` and `complete`. Profile `points` are `[distance_m, elevation_m]`
  pairs, with `null` for missing elevations; `segments` carry `start_m`,
  `end_m` and nullable `gradient_pct`. The authenticated GET is compressed
  when supported. The shared client cache uses `road_detail_<road-id>` and a
  content ETag; unchanged responses return 304 without a body. The browser's
  HTTP cache is not used. Unpublished roads and parcel features return 404.

- **Printable-map context** — The terrain catalog supplies a print revision
  and the URLs of its metadata, road and water vectors, and contours.
  `/api/bosco/map-context/<region_id>/?revision=<uuid>` serves the metadata
  for that revision to authenticated readers using gzip and conditional GET.
  Omitting `revision` selects the compresa's current print revision.
  The metadata includes the compresa's stable key, name at build time, map
  and parcel bounds, parcel geometry hash, source credits and contour interval.
  Vector features have a `properties.layer` of `roads`, `water` or `contours`.
  Roads and water have a `kind`, and contours have an `elevation` in meters.
  Missing metadata returns `available: false`. An incompatible schema or
  changed parcel geometry adds `stale: true`. Bosco offers a plain parcel
  map until the worker publishes matching context.
  [Print context refresh](satellite-refresh.md#printable-map-context)

- **`/api/geo/map.geojson`** serves versioned parcel boundaries from SQLite,
  including the current forest type of each linked parcel. The map revalidates
  with an ETag on navigation.
- **`/api/bosco/terrain/<region_id>/layers/`** describes ready hillshade
  choices, their coverage, source, resolution and native zoom limit. Tile
  and thumbnail URLs include a published terrain revision UUID. The `mt`
  parameter uses `h1m`, `h10m`, and corresponding resolution keys.
- **Satellite data** — per-compresa `manifest.json`, `timeseries.json`,
  raw index rasters, and `parcel-mask.tif`, served from `SATELLITE_DIR` via
  `/api/bosco/satellite/<region_id>/...`. The terrain worker uses the
  published database map. Satellite metrics in both Caratteristiche and
  Evoluzione render raster pixels by default and use the precomputed per-parcel
  means in `timeseries.json` when `fa=1`. The summary identifies parcels by
  database ID. The parcel list order matches the pixel indices in the mask.
  Both products carry a fingerprint of the parcel IDs and published geometry.
  Renames preserve that fingerprint. Changes to the outlines or their parcel
  assignments require a fresh mask and summary before Bosco serves either
  product. Raster-mode overlays and tooltips use the same prefetched raster
  values. Bosco pins the revision returned in the manifest for its subsequent
  timeseries, mask, and raw raster requests.
  Raster dimensions use WGS84 ellipsoidal ground distances for the nominal
  10 m resolution. Every band's dimensions, CRS and transform are
  checked before replacing derived masks/manifests, preventing shifted or
  incompatible rasters from being combined.
  The worker searches January–February in March and June–July in August and
  adds an eligible date for each compresa. [Satellite refresh](satellite-refresh.md)
