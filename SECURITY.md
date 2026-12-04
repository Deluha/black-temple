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

In scope: anything in this repository and the published `black-temple` package — for example a way to
make a plan execute code it does not name, make a check change the system or reach a host the plan
does not declare, or leak a secret into a result, a report, a log or an error message.

Out of scope, by design (see the [compatibility promise](docs/compatibility.md)): a plan is trusted
input. Whoever writes a plan chooses the programs it runs and the hosts it contacts, so run only
plans you would run as a script; and a verdict describes the moment it was taken, not the minutes
after it.
