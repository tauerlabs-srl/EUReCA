# Triage labels

Record `Category: bug` or `Category: enhancement` near the top of
each triaged issue body. Use exactly one state from the table.

| Role | How to record it |
| --- | --- |
| needs-triage | Body line `Status: needs-triage` |
| needs-info | Body line `Status: needs-info` |
| ready-for-human | Label `for-human:bug` for bugs or `for-human:feature` for enhancements |
| ready-for-agent | Label `for-agent:spec` for a specification or `for-agent:ticket` for an implementation ticket |
| wontfix | Body line `Status: wontfix` |

For ready work, apply one of the four labels and remove the previous
triage status line. For other states, remove any ready label and set
the status line. Preserve unrelated labels and body content.

When listing a ready state, include both labels for that role.
When looking for other states, inspect the issue body. If states
conflict, ask the maintainer before changing them.
