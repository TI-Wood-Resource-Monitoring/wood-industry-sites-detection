# Decisions

Decisions that shape the code and cannot be read from it directly. One short file each:
context, decision, consequences. A decision is changed by a new file that replaces the old
one, not by editing it silently.

| # | Decision | Date |
|---|---|---|
| [0001](0001-one-package-shared-code.md) | One installable package; shared code only when a second module needs it | 2026-11-20 |
| [0002](0002-manifest-csv-instead-of-database.md) | The archive keeps `manifest.csv` instead of a database for now | 2026-11-20 |
| [0003](0003-error-families-per-protocol.md) | One error family per protocol; the coordinator handles them | 2026-11-30 |
| [0004](0004-scratch-archive-never-overwrite.md) | Scratch archive by default; a stored tile is never overwritten | 2026-11-15 |
| [0005](0005-flight-date-not-recorded.md) | The flight date is not recorded for now | 2026-11-30 |
| [0006](0006-credentials-postponed.md) | Credentials only when a service needs them | 2026-11-30 |
| [0007](0007-domain-renamed-shared-types.md) | `domain.py` is renamed to `shared_types.py` | 2026-12-04 |
| [0008](0008-installed-name-woodsites-detection.md) | The package is installed as `woodsites-detection`; in the code it is `woodsites` | 2026-12-19 |

The architecture these decisions fit into: [`../concept.md`](../concept.md),
[`../oop-roles.md`](../oop-roles.md); the archive: [`../contracts/manifest.md`](../contracts/manifest.md).
