# Operations

Export JSON regularly and after completed cycles. The browser CSV archive escapes spreadsheet formulas and retains quality and provenance. The script `python -m scripts.export_data --owner "$OWNER_UUID" --output /secure/location/leaflab.json` creates a new file with owner-only permissions. Encrypt it at rest and keep it outside Git and ephemeral hosted storage.

To rehearse recovery, create an isolated fresh PostgreSQL database, migrate it, provision the restricted role, and configure `DATABASE_URL` for the destination. Run `python -m scripts.restore_export /secure/location/leaflab.json --owner "$OWNER_UUID"`. Restore preserves IDs and timestamps and aborts if the destination already contains owner data. Compare a new export by table, including observation values, revision links, and forecast points. Use the same owner UUID. If the Auth identity must be recreated with a different UUID, perform an audited migration of owner IDs before enabling access.

For database-wide disaster recovery, use an appropriately authorized logical `pg_dump` of the LeafLab schema or the provider-supported Supabase backup flow. Keep a restore rehearsal separate from production. Apply migrations first if using a data-only dump and restore under a privileged operator role. Provision runtime role grants separately. Record the database and Alembic versions with the backup. Auth identities and operator secrets require separate recovery. The initial migration is reversed by restoring a verified pre-change backup. [Supabase backup guidance](https://supabase.com/docs/guides/platform/backups)

If a provider suspends a project, resume the existing project from its dashboard, check Auth and runtime TLS, then retry the write in the original session. When an observation was saved and a forecast failed, retry the forecast from Dashboard. Check deployed compute usage in the Posit account and record unexpected failures without including row data or credentials in logs.

## Plant photos

The private `leaflab-photos` bucket contains one processed JPEG and one thumbnail for each photo. Object paths use the owner UUID and photo UUID that are in the database export. Back up these objects separately and restore them under the original keys. The Collection cover sorts by upload time, independent of when the picture was taken. The app strips embedded metadata and caps images at 2,048 pixels on the longest side.

For hosted setup, create a private Supabase Storage bucket named `leaflab-photos` with a JPEG MIME restriction and an 8 MB limit. Migration 0002 creates the owner policies when applied to Supabase. The app uses the signed-in owner's existing Supabase token on the server. No AWS or service-role key is needed at runtime.

## Species benchmarks

Refresh snapshots with `python -m scripts.refresh_benchmarks` using the privileged migration DSN. Refresh after consent withdrawals and before a research release. The app role can read the aggregate table and cannot refresh it. Each species requires at least ten opted-in growers. A qualifying leaf has a known emergence, at least three current observations, and a confirmed final length. The displayed distribution uses one median final length per grower, so prolific growers do not dominate it. No raw grower or plant details are written to the benchmark table.

### Field Lab

Apply migration `0005` before publishing the application. The Field Lab tab uses
the main journal's plant and leaf selectors. Existing owners can set their
research preference independently of public signup. Each shared result requires
separate confirmation. Withdrawing a contribution or turning off research
participation removes it from live aggregates. Cohorts require three distinct
growers, and matchups and studies require ten distinct growers for the selected
group and setup filter. Send batch codes through a private channel.

Share cards and yearbooks are generated on demand as PNG downloads. Calibrated
photos use a common physical scale. Passport copies are portable JSON files and
carry a growth summary and any selected provenance. These files are shared by the
owner. Field Lab records are included in owner exports and erasure. Storage
objects still use the existing photo backup and removal process.

Next Leaf Forecast records a new personal-history estimate when an expanding
leaf with a known emergence date is started or its readings change. The historical
estimate needs three qualifying cycles from the same plant and is distinct from
the existing Dashboard growth model. Existing leaves acquire Field Lab evidence
when next measured. Owner exports preserve these snapshots.

### Species, pots, propagation and labels

Collection groups plants by scientific name. Plant identification can be corrected
from the plant record. Plants can share a pot, and moving one keeps its plant and
leaf records intact. Existing plants have unassigned pots until their locations
are recorded. Pot events are recorded once on the pot record.

Propagation handles corms, cuttings, divisions and seedlings. A batch keeps its
original quantity as individuals are split out. Promoting an individual keeps
its propagation barcode as an entry point to its plant journal. Existing parent
leaves can be linked as provenance without rewriting archived forecasts. Use
the existing cross journal for pollinations.

Code 128 labels encode owner-scoped record IDs. Open **Print / Reprint label**
on a plant, pot or propagation record. Choose a width, then select the matching
label stock in the printer dialog. **Scan** beside **Add** opens the scanner and
starts the rear camera when available. Printed codes also work via manual entry.
Open the pot register through **Tools > Pots**.
The bundled ZXing and JsBarcode libraries keep barcode processing in the
browser. Their license notices are in `www/vendor`.

### Photo-traced leaves

When starting a leaf, choose a preset, inherit the plant outline, or choose
**Trace from photo**. The editor runs SAM 2.1 Tiny in the browser and downloads
the model on first use. The source photo stays in the browser. LeafLab stores
the confirmed vector outline and uses the blade attachment and tip to scale
it to the recorded dimensions. Use foreground and background points before
applying brush corrections, then confirm the outline and save the leaf.

The editor uses [Transformers.js](https://github.com/huggingface/transformers.js)
and the [ONNX Community conversion of Meta SAM 2.1 Tiny](https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX).
