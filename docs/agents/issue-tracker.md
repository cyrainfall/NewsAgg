# Issue tracker: Local Markdown

Issues and specs for this repo live as markdown files under `.scratch/`.
No GitHub Issues dependency: `gh` is not installed here and the remote is SSH-only
(`git@github-newsagg:cyrainfall/NewsAgg.git`, an SSH alias over port 443).

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Implementation issues are one file per ticket at
  `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, never a
  single combined tickets file
- Triage state is recorded as a `Status:` line near the top of each issue file
  (see `triage-labels.md` for the role strings)
- Comments and conversation history append to the bottom of the file under a
  `## Comments` heading

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/`, creating the directory if needed.

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the
issue number directly.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a file with one **child** file per ticket.

- **Map**: `.scratch/<effort>/map.md` (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`,
  with the question in the body. A `Type:` line records the ticket type
  (`research`/`prototype`/`grilling`/`task`); a `Status:` line records
  `claimed`/`resolved`.
- **Blocking**: a `Blocked by: NN, NN` line near the top. A ticket is unblocked
  when every file it lists is `resolved`.
- **Frontier**: scan `.scratch/<effort>/issues/` for files that are open,
  unblocked, and unclaimed; first by number wins.
- **Claim**: set `Status: claimed` and save before any work.
- **Resolve**: append the answer under an `## Answer` heading, set
  `Status: resolved`, then append a context pointer (gist + link) to the map's
  Decisions-so-far in `map.md`.

## What is NOT this issue tracker

This repo has several other things that look like issue storage. Don't confuse them:

- `reports/<YYYY-MM-DD>.md` — the daily brief. A run journal, not issues. It is
  load-bearing: the GitHub Actions watchdog (ADR-0038) decides the system is alive
  by whether today's brief exists and has all five sections.
- `.newsagg/triage/` — daily *content* triage output (opinion-card decisions).
  Runtime state for the `newsagg-triage` skill; gitignored; not this tracker.
- `docs/adr/` — decisions that stuck, not work items. A ticket that concludes
  something durable promotes it into an ADR.

`.scratch/` is **not** gitignored today, so tickets commit with the repo. If you'd
rather keep working state out of history, add `.scratch/` to `.gitignore` — that
is a deliberate choice, not a default.
