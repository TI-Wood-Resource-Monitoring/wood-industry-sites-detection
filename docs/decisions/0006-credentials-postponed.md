# 0006 · Credentials only when a service needs them

**Date:** 2026-11-30 · **Status:** decided by the project owner; to be confirmed with the supervisor

**Context.** The concept plans an account and password per WMS service in a git-ignored
folder `authentification/`, read into `Settings`. None of the services used so far needs
one: the twelve state services are open, and the national service considered so far needs
no account either.

**Decision.** No credential handling is built until the first service needs it. The server
table (`configs/wms_services.toml`, git-ignored; template `wms_services.example.toml`) holds
address, layer and WMS version per service.

**Consequences.** When a service needs an account, `WmsService` gets two fields (the
password with `repr=False`, so it never appears in a printout or log) and `read_settings()`
reads them from `authentification/`. The coordinator and the protocols do not change.
