# Backups

Abies runtime backups cover the state that cannot be rebuilt from the repository
or canonical data bundle:

- `data/db.sqlite3`, copied with SQLite's online backup API and verified with
  `PRAGMA integrity_check` before archiving, including current map features and
  their revision history;
- `data/observation-media`, the filesystem-backed photos attached to
  observations;
- `data/ipso-inbox`, included by default as operational evidence for staged
  mobile uploads;
- accepted terrain source rasters and every retained dataset revision,
  including original provider metadata, under `data/terrain/sources` and
  `data/terrain/datasets` (or `ABIES_TERRAIN_DIR`).

Canonical CSVs, generated digests, generated geodata, collected static files,
and deployment branding are intentionally not backed up by this mechanism. They
are either source inputs managed outside Abies or generated outputs.

Backups are gzip-compressed tar archives written under the instance backup mount
(`/var/backups/abies-prod` or `/var/backups/abies-dev` on the host, mounted as
`/app/backup` in the container). Archive names are timestamped in UTC:

```text
abies-prod-20260625T210000Z-scheduled.tar.gz
abies-prod-20260625T210000Z-predeploy.tar.gz
```

In a local checkout, the default archive directory is `backup/` next to
`manage.py`. Both the web process and `bin/backup` respect `ABIES_BACKUP_DIR`.
Both need the same `ABIES_INSTANCE` and `DJANGO_SECRET_KEY` for cloud copies.
The [security guide](security.md#microsoft-365-backups) describes where
the connection settings and receipts live.

Each archive contains:

```text
manifest.json
 db.sqlite3
 observation-media/...
 ipso-inbox/...
 terrain/sources/...
 terrain/datasets/...
```

`db.sqlite3` is the transactional consistency anchor. Backup takes an exclusive
cross-process lock at `data/.runtime-snapshot.lock` while copying the database,
observation-media and optional Ipso inbox into a private staging directory.
Media-mutating web requests hold a shared lock through the nonce transaction,
filesystem rollback and commit hooks. This prevents deletion/replacement of a
photo or staged payload between the database snapshot and filesystem capture.
Ordinary concurrent media requests can share the lock; photo GETs do not acquire
it. Any future command that mutates these files must participate in
the same protocol, or operate with the instance stopped.

The exclusive lock is released before checksum verification and compression;
those use only the private copies. A live photo deleted after capture remains
in that captured backup. Referenced photos must exist and match the database's
byte sizes and SHA-256 checksums, or the backup fails before publication/pruning.
Format-2 manifests record the validated photo references. Older databases
without the observation-photo table have no photo references to validate.

Terrain acceptance participates in the same snapshot lock. The copied
database determines which source checksums and immutable dataset manifests
are included, covering historical as well as current dataset revisions.
Backup and restore verify source sizes/checksums, provider metadata checksums
and agreement between dataset manifests and SQLite. Missing or corrupted
inputs prevent publication. Mirroring retains these inputs too.

Terrain upload staging, prepared numerical caches and regional hillshade/
print products are omitted. After restore or mirroring, the terrain worker
rebuilds missing products from the retained numerical sources. Read endpoints
advertise a revision only when its required files are ready.

Completed archives are published atomically from unique temporary files. An
existing final archive name is never overwritten, including same-second runs.
This does not serialize every maintenance/mirroring operation; target replacement
still requires the stopped-instance procedure below.

`data/observation-thumbnails` is a regenerable cache and is omitted. Main stored
photos and staged mobile photo bytes are included; thumbnails regenerate when
requested after a restore.

## Inspecting instance data

`make audit-data-local` examines this checkout. `make audit-data-dev` and
`make audit-data-prod` run the same `python manage.py audit_data` command
in the selected web container through `ABIES_DOCKER_CONTEXT`. The container
image must include the command. All three checks are read-only. They run
without contacting imagery providers or scheduling work.

The report lists logical file sizes under `data/`. A previous mirror's
`.pre-sync-*` directory may contain the only copy of local edits. Preserve
the database, inbox and media together if a rollback might be needed.
The inventory skips symlinks. A file with several hard links contributes
its length for each directory entry.

The checks help interpret the inventory.

- **Initial map.** Migration 0035 imports an existing `geo/terreni.geojson`.
  Check the count of published parcel outlines and confirm the installed
  map in Bosco before archiving that file. Migration status alone cannot
  establish which outlines were imported. `canonical/` holds separate
  inputs for initialization and resets.
- **Ipso.** Each session path is relative to the configured inbox. For
  each state, the report counts paths that fail validation and staged
  JSON files that cannot be read or fail their checksum checks. Keep the
  inbox with its database. The JSON check does not validate photo bytes.
- **Printable maps and hillshade.** Each region shows the worker state and
  last failure category, the selected print context and each active
  hillshade layer. A current print context has its required products and
  matches the published parcel geometry. Hillshade checks cover the layer
  manifest and thumbnail. The worker validates the tile layout.
- **Terrain cache.** The report identifies prepared TIFFs whose cache keys
  do not match active dataset inputs or layer mosaics. A running worker
  may be preparing a new layer. Recheck after it finishes. The accepted
  sources and retained dataset revisions are backup inputs.
- **Satellite imagery.** The report checks whether this instance can read
  its stored credentials without displaying them. It compares the selected
  dates and manifest against the seven expected files per date, checks
  the mask and summary against the parcel snapshot, and identifies parcels
  outside the raster grid. A complete date means the files exist. The
  command does not decode every band.
- **Legacy TIFFs.** For the same region, date and filename, two separate
  files with identical SHA-256 digests count as duplicates. Hard links to
  the same file count separately. A different grid can give the same
  acquisition different bytes. Keep the standalone imagery when the
  selected revision is missing or incomplete, since the worker can reuse
  those files during recovery.

The report describes a live instance. If a mirror, import or refresh
overlaps the scan, run it again afterward. Findings are for review and
do not cause cleanup. Backup verification checks photo and terrain source
integrity separately.

## Creating A Backup

Inside a running container:

```sh
docker exec abies-prod bin/backup --instance prod
```

From the deployment checkout, using the configured Docker context:

```sh
make backup-prod
make backup-dev
```

Deploys also run `bin/backup --reason predeploy --allow-missing` after the
new image is built and before migrations run. That keeps deploy-time snapshots
compressed and under the same retention policy as scheduled backups.

## Retention

After a successful backup, Abies thins local archives of the same instance.
It uses UTC times in archive names. Copying an archive or changing its
filesystem timestamp has no effect on its age.

| Age | Copies on the server |
| --- | --- |
| Under 7 days | All snapshots, including pre-deploy backups |
| 7 to under 31 days | One per week, ending on Saturday |
| 31 to under 365 days | One per calendar month |
| 365 days or more | None |

The latest scheduled backup in a period wins. If Saturday was missed,
Friday's backup can fill that week. A period with only unscheduled copies
keeps the latest one. Overlapping periods share a file where possible.
The policy bounds the history window. Actual disk use depends on archive
size and the number of deployments in the last seven days.

`--prune-only` applies this policy without creating or uploading an archive.
`--no-prune` skips both maintenance steps. Both switches are intended for
maintenance tools.

## Scheduling

A host timer runs the following command nightly inside the running container.

```sh
docker exec abies-prod bin/backup --instance prod
```

The same command works for dev with both names changed to dev.
`make backup-prod` and `make backup-dev` also count as scheduled runs.
The UTC date determines whether a run falls on Saturday. Deployments
create local snapshots without waiting for Microsoft 365.

The timer should report a nonzero exit status. A Microsoft failure leaves
the completed local archive available. The next scheduled run retries
eligible files that still exist locally. Local expiry continues during an
outage, so a prolonged outage can leave gaps in remote history.

## OneDrive and SharePoint

**Impostazioni → Backup** is available to administrators. A Microsoft 365
administrator grants the backup application access once. The Abies
administrator can then test the destination, save or rotate credentials,
change the schedule and disconnect from the browser. Microsoft 365 work
accounts support this unattended setup.

Use a private library or folder for one installation. Each archive contains
the database and other sensitive records. Abies sends the compressed archive
over HTTPS without an additional encryption layer. Restrict access to the
destination and consider Microsoft 365 retention controls. The application
has write permission, so a compromise of the application or its secret can
affect the remote files.

Keep the destination separate from any directory managed by a mirror.
In particular, [rclone sync](https://rclone.org/commands/rclone_sync/)
can propagate local expiry to the remote folder. A timer for this setup
runs only the backup command above.

### SharePoint library

1. Create a private document library and, optionally, a subfolder such as
   `Abies/Prod`. Register a dedicated single-tenant application in Microsoft
   Entra. Record its **Directory (tenant) ID** and **Application (client) ID**.
   Under **Certificates & secrets**, create a client secret, save its **value**
   securely and record its expiry. This application uses the
   [client credentials flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-client-creds-grant-flow).
   It needs no redirect URI. The application used for Abies login is separate.
2. Under **API permissions**, add the Microsoft Graph **application**
   permission `Lists.SelectedOperations.Selected` and grant administrator
   consent. [Selected permissions](https://learn.microsoft.com/en-us/graph/permissions-selected-overview)
   require a separate grant for the intended library.
3. Sign into [Graph Explorer](https://developer.microsoft.com/graph/graph-explorer)
   with an account authorized to administer the library. Use Microsoft
   Graph v1.0, substituting the site's hostname and path. Take the site
   `id` from the first response and find the intended library by its
   `webUrl` in the second response.

   ```text
   GET /sites/example.sharepoint.com:/sites/Forestry
   GET /sites/{site-id}/drives?$select=id,name,webUrl,sharepointIds
   ```

   The library's `id` is the **Drive ID** used in Abies. Its
   `sharepointIds.listId` is the **list ID** used in the access grant.
   [Site by path](https://learn.microsoft.com/en-us/graph/api/site-getbypath?view=graph-rest-1.0)
   · [Document libraries](https://learn.microsoft.com/en-us/graph/api/drive-list?view=graph-rest-1.0)
4. Grant the **backup application** write access to the chosen library.
   The administrator performing this one-time operation needs sufficient
   delegated permissions in Graph Explorer. Use the application ID from
   step 1 in the [library permission request](https://learn.microsoft.com/en-us/graph/api/list-post-permissions?view=graph-rest-1.0).

   ```text
   POST /sites/{site-id}/lists/{list-id}/permissions
   ```

   ```json
   {
     "roles": ["write"],
     "grantedToV2": {
       "application": {"id": "<application-client-id>", "displayName": "Abies Backup"}
     }
   }
   ```

5. In **Impostazioni → Backup → Configurazione OneDrive e SharePoint**,
   enter the tenant ID, application ID, secret value and Drive ID. Choose
   **Raccolta SharePoint o unità OneDrive**. Enter the existing folder path
   relative to the library, or leave the path empty for the library root.
   For example, `Abies/Prod` uses two folder names with no hostname or
   library prefix.

### OneDrive for work

For a dedicated [application folder](https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder),
use the Microsoft Graph application permission `Files.ReadWrite.AppFolder`
with administrator consent. The drive owner can get the Drive ID in Graph
Explorer with `GET /me/drive?$select=id`. Choose **Cartella dell’applicazione**
in Abies. Leave the path empty to use the application folder itself.
Microsoft creates that folder on first access. Optional subfolders must
already exist.

### Testing and operating the connection

**Verifica** signs in, locates the folder, opens an upload session for
a unique test filename and cancels the session without publishing a file.
**Salva** repeats the check before replacing the working configuration.
An empty secret field reuses the saved secret for the same tenant and
application. **Scollega** removes the local configuration and tracking
information. Administrators can separately revoke the application grant
or retire its secret in Entra.

**Ogni notte** copies each new scheduled backup. **Ogni sabato** copies
Saturday's scheduled backup. Enabling a destination or changing frequency
starts from that point. Older archives are not backfilled. Rotating a
secret for the same destination preserves tracking information.

Abies uploads files in [10 MiB chunks](https://learn.microsoft.com/en-us/graph/api/driveitem-createuploadsession?view=graph-rest-1.0).
It streams the completed file back once to verify its SHA-256 checksum.
This costs one upload and one download per new file. Microsoft Graph's
[hash metadata](https://learn.microsoft.com/en-us/graph/api/resources/hashes?view=graph-rest-1.0)
does not supply SHA-256. If a transfer was interrupted after publication,
the next run verifies the existing file. A conflicting file is never
overwritten.

The table combines the current local inventory with the last successful
remote listing. **Inviati** counts completed transfers to the configured
destination. **Presenti** counts matching files seen on the last check.
**Verificati** counts files with a successful checksum check whose remote
identity, size and version still match. Files removed by the owner disappear
from the listing at the next check. Abies neither deletes remote backups
nor recreates a completed transfer after removal.

Before relying on a destination, check that a scheduled upload succeeds.
Download one verified archive through Microsoft 365 and exercise the restore
procedure below in an isolated directory. Repeat after significant changes.

## Restore

To inspect or stage a restore from an archive:

```sh
docker exec abies-prod bin/backup \
  --restore /app/backup/abies-prod-YYYYMMDDTHHMMSSZ-scheduled.tar.gz \
  --dest /app/data/restore-check
```

The restore destination must be empty or absent. The command validates archive
paths, rejects links and unexpected members, extracts `manifest.json`,
`db.sqlite3`, `observation-media` and `ipso-inbox`, then runs
`PRAGMA integrity_check` on the restored SQLite database. It also verifies every
referenced photo's path, size and checksum, including for older archives whose
database contains photo metadata. Validation happens in a private staging
directory before the destination is exposed. A failure leaves the requested
destination absent/empty.

For a full restore, stop the instance and preserve the current data directory.
Run `bin/backup --restore` into a temporary directory. Copy the restored
`db.sqlite3` into `/var/lib/abies-prod/data/db.sqlite3`. Restore
`observation-media`, `ipso-inbox`, `terrain/sources` and `terrain/datasets`
from the same archive. Remove stale SQLite WAL/SHM files while the instance
is stopped. Fix ownership to `abies:abies` and start the container. On a new
host, reconnect the cloud destination in Settings. Check observation details,
open the restored photos and verify pending inbox operations as part of
the recovery drill. The archive
validation establishes photo-reference integrity; an operational restore drill
also checks the rest of the application and off-host recovery availability.

## Mirroring Runtime State Between Instances

Use `bin/mirror-instance-state` when remote dev should become a copy of
production for realistic testing:

```sh
make mirror-prod-to-dev MIRROR_ARGS=--yes
```

The tool copies the same runtime state covered by backups: `db.sqlite3`,
`observation-media`, and, by default, `ipso-inbox`. It intentionally does not
copy generated/static or deployment-owned inputs such as canonical CSVs,
satellite data, geodata, branding, collected static files, or compose
environment secrets.

The destination's encrypted Copernicus credentials survive the database
replacement. The mirror strips the source credential row before installing
the database and restores the destination pair after migrations. A restore
to the same installation uses its existing Django key. The terrain worker
rebuilds missing satellite revisions and any missing or outdated print-map
context.

The default `prod -> dev` flow is:

1. create a fresh source backup in the prod backup mount;
2. create a pre-mirror backup of the target dev state;
3. transfer the source archive into the target backup mount;
4. stop the target compose stack;
5. restore `db.sqlite3`, remove stale SQLite WAL/SHM files, and replace the
   target observation media and Ipso inbox with restored copies, or empty
   directories when the source archive has none;
6. run target migrations and regenerate digests using the target image;
7. start the target compose stack.

Run a plan without changing anything:

```sh
bin/mirror-instance-state prod dev --dry-run
```

Because mirroring overwrites target runtime state, non-interactive runs require
`--yes`. The tool refuses to target production unless `--allow-prod-target` is
also provided.
