# NewsAgg — agent notes

## Current pipeline (2026-12 refactor)

Read `README-REFACTOR.md` first: one 21:00 task — last30days research → writing → publish → readback → brief.
Writing rules live in `growth/WRITING.md`; research/bridge code in `growth/research.py`, `growth/adapter.py`, `growth/hot.py`.

`GROWTH.md`, `CRAFT.md`, `docs/adr/`, `knowledge/cards/`, the old `growth/engine.py|craft.py|claim.py` and the
`newsagg-collect` / `newsagg-triage` skills were archived under `archive/` in the 2026-12 refactor and are
historical only — don't invoke them as operating rules.

## Agent skills

### Issue tracker

Issues and specs live as markdown under `.scratch/<feature-slug>/` (no `gh`, no GitHub Issues dependency). See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage roles, label string equal to role name, plus `bug`/`enhancement` categories. See `docs/agents/triage-labels.md`.

### Domain docs

Historical: root `GLOSSARY.md` + `docs/adr/`; see `docs/agents/domain.md` for the same caveat.

`reference/` is not in git but carries required local patches — before debugging a source
or the publish path, check `docs/reference-patches.md` (what was patched, what breaks if lost).
The DailyHotApi entries are historical (collection layer retired); the toutiao-ops publish patches still apply.
