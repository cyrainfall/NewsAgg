# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those
roles to the strings used in this repo's issue tracker.

| Role (canonical) | Label in our tracker | Meaning                                  |
| ---------------- | -------------------- | ---------------------------------------- |
| `needs-triage`   | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`     | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`| `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`| `ready-for-human`    | Requires human implementation            |
| `wontfix`        | `wontfix`            | Will not be actioned                     |

Two **category** roles are also in use: `bug` and `enhancement`. Every triaged
ticket should carry exactly one category and one state role.

Because the tracker is local markdown (see `issue-tracker.md`), these strings are
not real labels — write them where the ticket records state, e.g. a
`Status: ready-for-agent` line near the top, plus `Label: bug` for the category.

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the
corresponding string from this table.
