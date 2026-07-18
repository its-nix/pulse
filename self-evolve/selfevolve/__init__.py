"""selfevolve: turns labelled GitHub issues into autonomous, gated code
changes deployed to the live VPS.

Stdlib-only at runtime — orchestrates ``git``/``gh``/``docker`` via
``subprocess`` in later tasks. See docs/superpowers/plans/2026-07-18-A-self-evolve-ship-loop.md
and docs/superpowers/specs/2026-07-18-self-evolving-app-loop-design.md.
"""
