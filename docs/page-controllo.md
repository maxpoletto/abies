# Audit page ("Controllo")

Every signed-in user can open `/controllo`. This read-only table shows when a
change happened, who made it, the affected table, the action and the previous
and new values. Inserts have an empty previous value. Deletions have an empty
new value.

## Finding an event

The table opens on the last **90 calendar days**, including today in the
site time zone. **Includi anche gli eventi più vecchi di 90 giorni** loads
the entire available history. Clearing the checkbox returns to the recent
window. Search and sort settings survive both switches. Search and CSV export
use the loaded range. The range limits the download and has no effect on
the history retained in SQLite.

Rows start in reverse chronological order. **Data/Ora** displays local time
to the second. Sorting uses the UTC instant to the microsecond, even across a
daylight-saving change. Ties use the model label and numeric history ID in
descending order. CSV exports retain the precise UTC timestamp.

**Dettagli** on a tree operation opens a searchable, sortable breakdown of
the affected rows. It has its own CSV export. The main table includes the
count and shows individual values for up to three changed rows. For larger
operations the full breakdown is fetched only when the dialog opens. Tree
numbers are the ones recorded at the time. An unnumbered mark appears as
**(senza numero)**, with its row ID in the breakdown.

## Reading the history

Abies compares stored values, including reference IDs, before formatting the
audit row. A change between two interventions with the same plan, parcel and
year remains visible. The intervention label includes its ID. A change to a
derived total alone has no event.

Each event captures the actor and the names of referenced records. Renaming
a compresa, a tree species or an account does not rewrite those names.
Earlier records without captured labels use a current name marked
**(nome attuale)** or the stored ID if the record is gone. A blank actor
can indicate a device upload or a system operation. A field operator's name
and the Abies user who reviewed an import are separate pieces of information.

The first change to an imported map feature, a pre-existing rotation or
another record with a baseline uses that baseline as its previous value.
Baselines are hidden. Missing historical measurements, names and allocations
cannot be reconstructed from a later state.

## Trees, survey visits and imports

| Operation | Controllo entry |
| --- | --- |
| Add a tree, mark or measurement, or create a sample visit | No individual event. A first mark that changes the intervention state records that transition. |
| Edit or delete marks | One **Alberi martellati** event on the intervention. |
| Edit or delete sampled trees | One **Alberi campione** event on the survey. Deleting a measurement keeps the visit and physical tree. |
| Correct or recalculate selected trees | One event for the rows that actually changed. An unchanged selection creates no event. |
| Edit or delete through Bosco PAI | One **Alberi PAI** event on the compresa. Deletion includes every measurement of each selected tree across surveys, including earlier measurements without a PAI number. |
| Delete a survey | One **Rilevamento** deletion with the removed visits and measurements. Empty visits are included. |
| Import a tree or mark CSV | One count of newly imported rows for the destination. A duplicate-only import creates no tree event. |
| Import from Ipso | The reviewed upload records the destination and accepted, skipped or excluded counts. |

For a single edit the snapshot preserves both versions of the measurement,
including species, location, operator, and the recorded or calculated
quantities. A batch correction records the fields changed on each row with
its identifying context. A deletion captures the data before cleanup. The
history identifies physical trees removed after deleting marks or PAI
measurements. Shared trees still in use survive. When an edit changes shared
tree attributes, the snapshot also identifies other affected measurements
and marks.

## Harvests and plans

A harvest insert or edit includes the species and equipment percentages,
including changes that leave volume unchanged. A flags-only correction keeps
the original allocation. The harvest and its allocation history share a
transaction.

Controllo records plan metadata, activation, intervention targets, planned
years, dates, areas, flags and notes. Opening, closing and reopening a
worksite and correcting an opening have their own transition records.
**Turno di piano** identifies a rotation by plan and parcel. Reimporting a
coppice CSV with only the rotation changed records its old and new values.

### Deleted harvests

A deletion includes the percentages and the species breakdown in quintals,
for example `Specie (q): Abete: 100, Castagno: 50`. Each amount is the total
mass multiplied by that species' percentage. Zero amounts are omitted. Minor
and inactive species retain their own names. Fractional amounts use the
active locale's decimal separator with enough precision to show every
nonzero amount. Each harvest in a multi-row deletion retains its own entry.

## Observations, fieldwork and maps

Archiving, restoring and deleting observations records their assigned
categories and photo IDs. SQLite retains photo checksums, media types and
sizes in these snapshots. Image recovery requires the media backup. The log
also covers observation fields such as text and position. Changing only a
category assignment or photo does not create a separate event.

**Caricamento Ipso** covers completed uploads, mode changes, conflicts,
rejections, import outcomes and inbox deletion. Unfinished transfer pages
are temporary. An imported walk records the session, saved name, destination
compresa and source ID. **Righe** counts the entries in the Ipso inbox
preview. **Punti** counts all GPS positions, including every position
within a trace. Forgetting the saved source records a
deletion even after inbox cleanup. Editing or clearing working drawings
does not delete the source or produce a drawing log.

Published parcel and road changes identify the feature and revision. Full
geometry resides in SQLite. Terrain dataset acceptance and subsequent
revisions, manual geographic refresh requests and their outcomes are
audited. An internal retry preserves the requester until a final outcome.
Scheduled processing and derived raster files are outside Controllo.

## Accounts and settings

Account changes include the username, personal names, login method, role,
active status and landing page. An email change is identified without
publishing the address. Email-based usernames use the account ID. An
explicit password change records **Password modificata.** Historical user
rows contain a change flag and no password hash. Login timestamps do not
create events. The Copernicus credential revision and removal are visible
without the client ID or secret. Backup configuration and transfers have
their own administration page and are outside Controllo.

## Storage and serving

The business write, history and cache invalidations share a transaction.
The history tables belong to the application database. They are useful for
investigation and do not provide independent tamper evidence. Reads,
rejected form submissions and direct SQL changes have no general audit trail.

- `GET /api/controllo/data/` serves `audit_recent.json.gz`. The cutoff is
  midnight 89 days before today. For an update the server also reads the
  preceding snapshot, even if it falls outside the window.
- `GET /api/controllo/data/?all=1` serves `audit.json.gz`. Each range has
  its own content validator. Both use the shared
  [digest protocol](data-architecture.md#json-digest-regeneration).
- `GET /api/controllo/details/<model-label>:<history-id>/` reads the selected
  operation's frozen rows, even after deletion of the parent. The endpoint
  serves only tree-operation fields to signed-in users.

The stable event key `row_id` is `<model-label>:<history-id>`. The hidden
`timestamp_label` contains the display time and `audit_details` controls
the detail button. Neither helper field appears in the main CSV.

### History-tracked models

`apps/base/audit.py` defines the field list for each model with a
django-simple-history manager. The generator and tests check coverage
against Django's app registry. `apps/base/history.py` captures event context
and marks both ranges stale. `apps/base/tree_history.py` stores child
operations on their owning model. The [database guide](database.md)
describes the stored fields.

| Domain | Models |
| --- | --- |
| Plans and harvests | `HarvestPlan`, `HarvestPlanItem`, `HarvestTransition`, `ParcelPlanDetail`, `Harvest` |
| Surveys and observations | `SampleGrid`, `SampleArea`, `Survey`, `Observation`, `ObservationCategory` |
| Forest and geography | `Region`, `Parcel`, `MapFeature`, `RoadType`, `TerrainDataset`, `TerrainRefresh` |
| Species and equations | `Species`, `Eclass`, `VolumeEquation`, `HypsoParamSet`, `HypsoParam` |
| Crews and equipment | `Crew`, `WorkHour`, `ProductionCredit`, `Tractor` |
| Accounts, settings and imports | `User`, `SiteSettings`, `SatelliteCredentials`, `IpsoUpload` |

`Sample`, `Tree`, `TreeMark` and `TreeSample` use the operation history
described above. Harvest allocation rows and observation attachments also
rely on parent events. The product catalog and reusable harvest instructions
have no separate history. A parcel's assignment to a harvest instruction is
tracked through `ParcelPlanDetail`.
