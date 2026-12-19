# 0007 · `domain.py` is renamed to `shared_types.py`

**Date:** 2026-12-04 · **Status:** decided by the project owner

**Context.** `acquisition/domain.py` holds the frozen data classes that the parts of the
module pass to each other (`Polygon`, `Tile`, `RawImage`, `GeoTIFF`, `RunReport`,
`StateMismatch`, `TileFailure`) and the three error families. The name "domain" comes from
software design vocabulary and does not tell a reader what is in the file.

**Decision.** The file is called `shared_types.py`, its tests `test_shared_types.py`. The
content is unchanged.

**Consequences.** "Shared" means shared between the files of one module. It is not the
shared code between modules of decision 0001, which goes into a `util` folder. A later
module that needs such types of its own gets its own `shared_types.py`.
