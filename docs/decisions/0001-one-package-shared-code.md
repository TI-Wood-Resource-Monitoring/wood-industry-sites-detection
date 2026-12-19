# 0001 · One installable package; shared code only when a second module needs it

**Date:** 2026-11-20 · **Status:** decided

**Context.** The concept left open whether the five modules are flat packages
(`src/acquisition/`, …) or live below one common package, and where code used by several
modules goes, given that no module may import another.

**Decision.**
- One installable package `woodsites` with one subpackage per module:
  `src/woodsites/acquisition/`, `preparation/`, `training/`, `prediction/`, `review/`.
  QGIS helpers for drawing polygons live in `src/woodsites/manual_qgis_helpers/`, beside
  the modules and under the same rule.
  (Added 2026-12-19: the package is installed under the name `woodsites-detection`; in the
  code it stays `woodsites`. See [0008](0008-installed-name-woodsites-detection.md).)
- Code first lives in the module that uses it (e.g. the tile grid in `acquisition/`).
  Only when a second module needs the same code does it move into a folder `util`, which
  is created at that moment. No code is written twice.

**Consequences.** `python -m pip install --user -e .` makes the package importable from
anywhere; tests import `woodsites.<module>`. Modules still exchange files only.
