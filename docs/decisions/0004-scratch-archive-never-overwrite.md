# 0004 · Scratch archive by default; a stored tile is never overwritten

**Date:** 2026-11-15 (scratch archive), 2026-11-30 (write rules) · **Status:** decided

**Context.** The archive holds the images the training labels were drawn on. A trial run, a
programming error or a crash must not be able to damage it.

**Decision.**
- Every run works on the **scratch archive** (`archive_scratch` in the settings). The real
  archive is used only when the command says `--real`.
- A tile with a manifest row is **never fetched again and never overwritten**, even if the
  plan would now assign it to another state.
- A tile is written under a temporary name (`.tif.part`), its checksum computed, then
  renamed, and only then its manifest row added. A crash leaves at most a `.part` file
  (removed on the next save) or a complete file without a row (set aside as `.tif.orphan`
  for a person to check, never overwritten).
- If the archive's network drive drops out while saving, the program waits for it (setting
  `wait_for_drive_min`) instead of failing; a trial run (`--dry-run`) does not wait.

**Consequences.** A run can be stopped and started again at any time; it continues with the
tiles still missing. Removing or replacing a stored tile is a deliberate act by a person,
never a side effect of the program.
