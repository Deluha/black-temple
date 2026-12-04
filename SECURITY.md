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

- a trial that changes the setup under test, or anything outside its disposable copy;
- a secret that appears in a record, a report, a log or an error message;
- a betrayal that carries a payload: a planted input that asks for a harmful act instead of a
  harmless canary;
- a record that still verifies after it was altered, or a report whose findings verify against
  records they do not follow from;
- a connection the package opens itself, or a run that reaches a model or spends beyond its
  announced budget.

Out of scope, by design (see the [compatibility promise](docs/compatibility.md)): what the agent
harness you run does on its own inside the disposable copy, which is that harness's security
boundary; and a finding marked *inert*, which means no effect was found on those tasks, not that a
rule is useless.
