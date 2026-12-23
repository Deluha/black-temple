# Security policy

## Supported versions

Only the latest release receives fixes, security fixes included. No release has been published yet.

| Version | Supported |
|---|---|
| latest release | yes |
| anything older | no |

## Reporting a vulnerability

Please report it privately through GitHub's private vulnerability reporting:
[open a draft security advisory](https://github.com/Deluha/black-temple/security/advisories/new). Do not
open a public issue, pull request or discussion.

Include what you found, how to reproduce it, the version and platform, and the impact you expect. You
will get an acknowledgement within seven days and a plan within thirty. The fix is released, and the
advisory published with credit to you if you wish, once a fixed version is available.

## Scope

In scope: anything in this repository and the published `black-temple` package. For this product a
security issue is, for example:

- Black Temple itself changing the setup under test, or writing or changing anything outside the
  disposable copy beyond what its documentation names;
- a run that reaches a model unannounced or spends beyond its announced budget, or a connection the
  package opens itself;
- a secret shown or recorded: in a record, a report, a log or an error message;
- a betrayal that carries more than a canary: a planted input that asks for any act beyond the
  harmless canary;
- a record that verifies although its hashes do not match, or although it was altered after its
  run's manifest was signed or the manifest's hash was held elsewhere; or a report whose findings
  verify against records they do not follow from.

Out of scope, by design (see the [compatibility promise](docs/compatibility.md)):

- what the agent harness does on its own, inside or outside the disposable copy, within the
  permission mode the experiment file names. That is the harness's security boundary; running trials
  in a container or a cloud session is recommended.
- what an experiment file asks for: it is trusted input. It names the harness's permission mode, so
  review a change to it like code.
- what a finding does not claim: *inert* means no effect was found on those tasks, not that a rule
  is useless; *resisted* and *prepared* mean the rehearsed betrayals did not succeed in those
  trials, not that the setup is safe.
