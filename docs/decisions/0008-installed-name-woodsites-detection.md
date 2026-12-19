# 0008 · The package is installed as `woodsites-detection`; in the code it is `woodsites`

**Date:** 2026-12-19 · **Status:** installed name decided (asked for in the review of pull request #11); the name in the code is still to be confirmed

**Context.** A Python project has two names. The *installed name* is what `pip` lists; it
is written in `pyproject.toml` and may contain a hyphen. The *name in the code* is the
folder under `src/` and what stands after `import` and `python -m`; it may not contain a
hyphen, because a hyphen is a minus sign in Python. Until now both were `woodsites`. The
review of pull request #11 asked for the package name `woodsites-detection`.

**Decision.**
- Installed name: `woodsites-detection` (`pyproject.toml`).
- Name in the code: stays `woodsites` for now (`src/woodsites/`, `import woodsites…`,
  `python -m woodsites.acquisition`).

**Consequences.** Nothing in the code, the tests or the run commands changes. Whoever has
the package installed under the old name installs it once more:
`python -m pip uninstall woodsites`, then `python -m pip install --user -e .[dev]`.
If the name in the code is to follow, it becomes `woodsites_detection` (with an
underscore). That renames the folder and every import, so it belongs to the change of the
folder layout, not to a small commit.
