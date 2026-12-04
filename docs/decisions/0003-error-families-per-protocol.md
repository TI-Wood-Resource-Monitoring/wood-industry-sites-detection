# 0003 · One error family per protocol; the coordinator handles them

**Date:** 2026-11-30 · **Status:** decided by the project owner; to be confirmed with the supervisor

**Context.** The concept says "adapters raise, the coordinator handles and logs". But the
coordinator only knows protocols, so it cannot catch the concrete error classes of the
adapters (`WmsError`, `ArchiveError`, …) without depending on them.

**Decision.** The error belongs to the agreement, like the methods. `shared_types.py` defines one
family per protocol: `PolygonSourceError`, `ImageSourceError`, `ImageStoreError`. Each
concrete error is a member of its family (`PolygonFileError`, `WmsError`, `ArchiveError`).
The coordinator handles the families:

| Error | Handling |
|---|---|
| `ImageSourceError` (one tile) | logged, counted as failed, next tile; after a set number of failures in a row the state is skipped for this run |
| `ImageStoreError` | logged, the run stops; tiles saved so far are kept |
| `PolygonSourceError` | logged, the run stops before anything is fetched |
| any other exception | not caught by the coordinator: a programming error must not be counted as a failed tile. `main` writes it to the log with its traceback and ends with exit code 1 (since 2026-12-03) |

Otherwise `main` only turns the `RunReport` into the exit code. A wrong settings file is
reported by `main` on the console, because the log file is named in the settings.

**Consequences.** A new source or store needs no change in the coordinator, only an error
of the right family.
