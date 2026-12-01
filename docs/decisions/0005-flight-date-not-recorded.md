# 0005 · The flight date is not recorded for now

**Date:** 2026-11-30 · **Status:** decided by the project owner

**Context.** Only some state services answer the question "when was this image flown?",
each in its own format, and the national service does not answer it at all. Reading it
reliably is a separate piece of work with its own checks.

**Decision.** The program does not ask for the flight date. The four flight-date columns of
`manifest.csv` stay (so the file layout is unchanged) and are left empty for every tile the
program fetches. Tiles of the first archive build keep the dates they have.

**Why the archive matters all the more.** A full rebuild of the archive on 2026-11-30 gave
pixel-identical tiles at most sites, but at two sites the servers now deliver different
imagery than in October 2026 (probably a newer flight). The archive is therefore the only
lasting copy of the images the labels were drawn on; it needs a backup, and new tiles next
to old ones can come from a different flight.

**Consequences.** If the flight date is needed later (e.g. to avoid mixing flights when
tiles are added), it is added as part of the image source, without changing the
coordinator; the columns are already there.
