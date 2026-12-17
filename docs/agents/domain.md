# Domain Docs

How the engineering skills should consume this repo's domain documentation when
exploring the codebase.

> 2026-12 refactor: `GROWTH.md`, `CRAFT.md`, `docs/adr/` and `knowledge/cards/` are archived under
> `archive/` — historical reference only. Current pipeline: `README-REFACTOR.md`; writing rules: `growth/WRITING.md`.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root — the single source of domain vocabulary
- **`docs/adr/`** — read the ADRs that touch the area you're about to work in

If any of these files don't exist, **proceed silently**. Don't flag their absence;
don't suggest creating them upfront. The `/domain-modeling` skill creates them
lazily when terms or decisions actually get resolved.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a
hypothesis, a test name), use the term as defined in `GLOSSARY.md`. Don't drift to
synonyms the glossary explicitly avoids (`_Avoid_:` lines).

If the concept you need isn't in the glossary yet, that's a signal: either you're
inventing language the project doesn't use (reconsider) or there's a real gap
(note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than
silently overriding:

> _Contradicts ADR-0017 (published content is not auto-edited), but worth reopening because…_

## This repo's layout (single-context)

```
/
├── GLOSSARY.md          ← terms, single source
├── GROWTH.md            ← 运行总纲 (operating charter, current)
├── growth/RULES.md      ← executable rules derived from GROWTH.md
├── CONTEXT.md           ← historical archive (self-declared, see its header)
├── DESIGN.md            ← historical archive
├── WALKTHROUGH.md       ← historical archive
└── docs/
    ├── adr/             ← ADR-0001 … ADR-0096 (96 files), append-only, next is 0097
    ├── agents/          ← this file and its siblings
    └── reviews/
```

### ADRs are rationale, not current law

`CONTEXT.md` declares that as of 2026-11-06 the operating charter is `GROWTH.md`,
and that `DESIGN.md` / `WALKTHROUGH.md` / `docs/adr/0001..0094` are **historical
archive**: readable, but no longer constraining runtime behaviour. (That header
names 0094; the directory actually holds 96 ADRs, up to 0096. Treat the header's
number as stale, not as a cutoff for what you may read.)

Read ADRs for *why* a shape exists — that reasoning is usually still valid. Do not
cite an ADR as the reason a runtime action is required today; cite `GROWTH.md` or
`growth/RULES.md` for that. If an ADR and `GROWTH.md` disagree, `GROWTH.md` wins,
and the disagreement is worth writing up as a new ADR rather than silently
resolving.
