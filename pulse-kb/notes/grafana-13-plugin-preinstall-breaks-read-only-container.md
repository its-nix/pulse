---
type: gotcha
domain: ops
tags: [grafana, docker, read-only, hardening, single-vps]
task: "6hJhMXCFP6Xc7q8x"
author: Lior-Nis
created: 2026-09-05
status: evergreen
sources: ["https://github.com/Lior-Nis/pulse/pull/9"]
---

# Grafana 13 Plugin Preinstall Breaks Read-Only Container

Found while building [[grafana-vs-custom-ops-dashboard]] (PR #9, 2026-08-22). Grafana 13 auto-preinstalls a default plugin set (elasticsearch, prometheus, loki, and more) through a background updater **on every boot**. Under the `read_only: true` hardening Pulse applies to all containers, it repeatedly throws `read-only file system` trying to write `/usr/share/grafana/data/plugins-bundled`.

## Fix

Set `GF_PLUGINS_PREINSTALL_DISABLED: "true"`. Pulse only needs the built-in PostgreSQL data source, which ships in core, so disabling the whole preinstall pipeline is cleaner than carving out more writable paths for plugins nobody uses.

## Related reverse-proxy gotcha from the same build

Caddy's `handle_path /grafana/*` strips the prefix before proxying, so Grafana runs as if mounted at root. `GF_SERVER_SERVE_FROM_SUB_PATH` is for the *opposite* setup (prefix passed through) and must stay unset; only `GF_SERVER_ROOT_URL` needs to match the external URL for correct redirects.

Related: [[grafana-vs-custom-ops-dashboard]]
