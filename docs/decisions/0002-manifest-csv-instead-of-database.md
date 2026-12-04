# 0002 · The archive keeps `manifest.csv` instead of a database for now

**Date:** 2026-11-20 · **Status:** decided

**Context.** The concept plans a `metadata.db` for the fetched images. An archive of 630
tiles with a `manifest.csv` (27 columns, checksums) already existed when the code was
rebuilt, and Module 2 is designed to read it.

**Decision.** The archive stays as it is: GeoTIFF tiles in state folders and
`manifest.csv`, described in [`../contracts/manifest.md`](../contracts/manifest.md). The
coordinator does not see the file: it talks to an `ImageStore` (protocol) with two methods,
`stored_tiles()` and `save()`. `FileImageStore` is the version for the manifest.

**Consequences.** The existing archive stays valid without conversion. A database later
means one new class with the same two methods and one changed line in the factory; the
coordinator, the tests of the other parts and Module 2's contract (if kept) are unaffected.
