# GitHub Issues

Track issues and specs in `tauerlabs-srl/EUReCA`. The GitHub CLI defaults
to the upstream project in this clone. Pass `-R tauerlabs-srl/EUReCA`
on every `gh issue` and `gh label` command. Use the same explicit owner
and repo in API paths.

Before the first write, verify the target with
`gh repo view tauerlabs-srl/EUReCA --json nameWithOwner,hasIssuesEnabled`.

## Working with issues

- Publish a ticket or spec with `gh issue create -R tauerlabs-srl/EUReCA --title "..." --body-file -`.
- Fetch a ticket with `gh issue view N -R tauerlabs-srl/EUReCA --json number,title,body,labels,comments`.
- List open work with `gh issue list -R tauerlabs-srl/EUReCA --state open --json number,title,body,labels`.
  Check both labels and body fields. See [Triage labels](triage-labels.md).
- Use `--parent N` for sub-issues and `--blocked-by N,M` for dependencies.
  If unavailable, record `Part of #N` and `Blocked by: #N, #M` in the body.
  Work is unblocked when every blocker is closed.
- Use `gh issue edit` to update fields and labels. Preserve unrelated content.
  Post the reason with `gh issue comment` before `gh issue close`.

**PRs as a request surface: no.**

## Wayfinding

Use a parent issue for the map and sub-issues for tickets. Record the
map or ticket type in the body. Choose the first open, unassigned,
unblocked child in map order. Assign it to yourself before starting.
Comment with the answer, close the ticket, and link the answer under
`## Decisions so far` in the map.
