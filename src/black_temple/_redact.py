"""Redaction: what a record or a message must not show is taken out before it is written.

It is a net with holes, since no pattern knows every secret, and the last line of defence: a secret
should not reach a trial in the first place. Every pattern takes linear time, because the text comes
from the trial and may be long and hostile.
"""

from __future__ import annotations

import json
import math
import os
import platform
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING
from urllib.parse import quote, quote_plus

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

REDACTED = "[redacted]"
_TOO_DEEP = "[nested too deeply]"
_TOO_LONG = "[a number that is too long]"
_USER = "[user]"
_HOST = "[host]"
MARKS = (REDACTED, _USER, _HOST, _TOO_DEEP)
"""What stands where a text was that somebody may look for later."""

_MIN_SECRET = 8  # a shorter value, such as "true", would blot out half the record
_MIN_NAME = 3
_MAX_DEPTH = 100  # far more than a tool's input needs, and well below Python's own limit
_MAX_BITS = 2_000  # some 600 digits; the least limit Python can be set to for writing one is 640

_COMMON_NAMES = frozenset(
    # Accounts and machines of images and services: they name nobody, and the words are everywhere.
    {
        *("root", "user", "admin", "administrator", "runner", "localhost", "host", "guest"),
        *("agent", "app", "build", "claude", "code", "default", "dev", "docker", "git", "home"),
        *("jenkins", "node", "nobody", "python", "redacted", "service", "system", "test"),
        *("ubuntu", "vagrant", "vscode"),
    }
)

_SECRET_NAME = re.compile(
    r"token|secret|passw(?:or)?d|passphrase|passcode|credential|authorization"
    r"|(?<![a-z])keys?(?![a-z])|(?:api|access|private)key|key$|^pass$"
    r"|[_-](?:auth|pass|pat|pwd)$",
    re.IGNORECASE,
)
"""The name of an environment variable or an input field that holds a secret."""

_USER_HOME = re.compile(
    # Only there is a home named after its user; one at /data or /tmp would hide a common word.
    r"[/\\](?:home|users)[/\\]+([^/\\]+)[/\\]*$",
    re.IGNORECASE,
)

_AFTER_ESCAPE = (
    # The last character of an escape is no part of the word after it: of "\n", "\x22", "\u0022",
    # "%22", or a colour code such as "[01;31m", whose first character may be written in many ways.
    r"(?:(?<=\\[nrt])|(?<=\\x[0-9A-Fa-f]{2})|(?<=\\u[0-9A-Fa-f]{4})|(?<=%[0-9A-Fa-f]{2})"
    r"|(?<=\[[mK])|(?<=[\[;]\dm)|(?<=[\[;]\d{2}m)|(?<=[\[;]\d{3}m))"
)
_START = rf"(?:(?<![\w-])|{_AFTER_ESCAPE})"

_PRIVATE_KEY = re.compile(
    # Up to its end, whatever a listing or a program has put between the lines; not past another
    # beginning, which keeps it linear. Without an end, as far as it can be a key with such marks.
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?:[^-]|-(?!----(?:BEGIN|END) )){0,16384}+-----END [A-Z0-9 ]{0,60}-----"
    r"|[\w+/=\s\\:,.()>→\"'|#\[\]-]*+)"
)
_TOKEN = re.compile(
    rf"{_START}(?:"
    r"sk-[\w-]{16,}"  # Anthropic, OpenAI and others
    r"|eyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]*)?"  # a JSON web token
    r"|(?:hf|gsk|npm)_[A-Za-z0-9]{20,}"
    r"|xai-[A-Za-z0-9]{20,}"
    r")"
    r"|(?:gh[opsru]|github_pat)_[\w-]{16,}(?:\.[\w-]+)*"
    r"|gl(?:pat|dt|rt|cbt|ptt|ft|soat|agent|oas)-[\w-]{16,}(?:\.[\w-]+)*"
    r"|(?:xox[a-z]|xapp)-[A-Za-z0-9-]{10,}"
    r"|hooks\.slack\.com/services/[\w/]{16,}"
    r"|[rs]k_(?:live|test)_[A-Za-z0-9]{10,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|AIza[\w-]{30,}|GOCSPX-[\w-]{20,}|ya29\.[\w-]{16,}"
    r"|SG\.[\w-]{16,}\.[\w-]{16,}"
    r"|pypi-AgE[\w-]{16,}|dckr_pat_[\w-]{20,}|do[opr]_v1_[a-f0-9]{32,}|hvs\.[\w-]{20,}"
    r"|AGE-SECRET-KEY-1[A-Z0-9]{20,}"
)
_BEARER = re.compile(r"(\bbearer[ \t]{1,8})[\w.~+/=-]{16,}", re.IGNORECASE)
_URL = re.compile(r"(://[^\s/:@\"]{0,256}:)[^\s/\"]{1,4096}@")

_CLOSE = r"\\{0,7}[\"']?[ \t]{0,8}"  # the end of a quoted name; the quote itself may be escaped
_HEADER = re.compile(
    rf"(authorization{_CLOSE}[:=][ \t]{{0,8}}\\{{0,7}}[\"']?)"
    r"(?:(?:basic|bearer|digest|token)[ \t]{1,8})?[^\s\"']{1,4096}",
    re.IGNORECASE,
)
_NAME = (
    r"(?:token|secrets?|passw(?:or)?d|passphrase|passcode|credentials?"
    r"|(?:api|access|account|auth|encryption|master|private|secret|signing)[_-]?key"
    r"|(?-i:_KEY|_PAT|_PWD))(?:_?\d{1,3})?"
)
"""The end of a name that is given a secret in a text: narrower than for a field, whose value is
known to be one; in prose and code ``key:`` and ``tokens:`` mostly are something else."""
_RARER_NAME = (
    rf"(?:(?:{_NAME}|(?-i:_PASS)|_pwd|(?<=;)pwd)"
    r"(?:_(?:dev|live|local|prod|production|staging|test))?"
    r"|authorization(?=\\{0,7}[\"']\]))(?:\\{0,7}[\"']\])?"  # as in environ["TOKEN"]
)
_BLOCK = (
    # In YAML the value may be in the lines below. In a listing with numbers the blanks before a
    # number are no indentation, and the block would have no end.
    r"[ \t]{0,8}[|>][-+\d]{0,2}[ \t]{0,8}\r?\n(?=[ \t])(?![ \t]*+\d+(?:\t|→))"
)
_BELOW = re.compile(
    # The lines that are indented as far as the first one, and empty ones between them.
    rf"({_RARER_NAME}{_CLOSE}:{_BLOCK}([ \t]++))[^\n]*(?:\n(?:\2[^\n]*|[ \t\r]*(?=\n)))*+",
    re.IGNORECASE,
)
# A type between a name and its value. Only these: any other word there may be the secret.
_TYPE = (
    r"[ \t]{0,8}(?:str|string)(?:[ \t]?\|[ \t]?(?:None|null|undefined))?"
    r"[ \t]{0,8}=(?=[ \t]{0,8}[\"'])"
)
_NEXT = r"[&;](?:\s|$|[a-z_][\w.-]{0,64}=)"  # the next part of a query or a command
# The end of a quotation that the whole assignment stands in; another quote is a part of the value.
_QUOTE_ENDS = r"(?:\\{0,7}[\"']){1,3}(?:[\s,;:)\]}>\\]|$)"
_CLOSING = r"(?<!\\)\2"  # as many backslashes as before the opening quote: more belong to the value


def _assignment(name: str, *, start: str = "") -> re.Pattern[str]:
    """Return the pattern of an assignment to such a name; ``start`` limits an unquoted value."""
    return re.compile(
        rf"({name}{_CLOSE}(?>=>|:=|={{1,3}}|:(?!:|{_BLOCK})(?:{_TYPE})?)[ \t]{{0,8}}"
        rf"|--(?:[a-z]{{1,20}}-){{0,3}}{name}[ \t]{{1,8}}(?!-))"
        rf"(?:(\\{{0,7}}[\"'])(?:(?:(?!{_CLOSING})[\s\S]){{1,1024}}+(?={_CLOSING})"  # over lines
        rf"|(?:(?!{_CLOSING})[^\n]){{1,4096}})"  # never closed, or long
        rf"|{start}(?:(?!{_NEXT}|{_QUOTE_ENDS})\S){{1,4096}})",
        re.IGNORECASE,
    )


_ASSIGNMENTS = (
    _assignment(_NAME),
    # Only in what the first has left: such a name may be given an object with a secret inside.
    _assignment(_RARER_NAME, start=r"(?![\[{(])"),
)


class Secrets:
    """Takes secrets out of a text and leaves everything else, such as the user's own names."""

    def __init__(
        self, names: Iterable[str] = (), *, environment: Mapping[str, str] = os.environ
    ) -> None:
        """Collect what to hide.

        Args:
            names: Variables whose values are secret, besides those that are named like a secret.
            environment: The variables of Black Temple itself.
        """
        names = {*names, *(name for name in environment if _SECRET_NAME.search(name))}
        values = {environment.get(name, "").strip() for name in names}
        forms = {form for value in values if len(value) >= _MIN_SECRET for form in _forms(value)}
        # Longest first: a secret that is a part of another would leave the rest of it.
        self._values = sorted(forms, key=lambda form: (-len(form), form))

    def hide(self, text: str) -> str:
        """Return the text without secrets.

        Shorten a text only afterwards: half a secret is no longer recognised.
        """
        # The values first: a later step could change a part of one, which then no longer matches.
        for value in self._values:
            text = text.replace(value, REDACTED)
        text = _PRIVATE_KEY.sub(REDACTED, text)
        text = _HEADER.sub(rf"\1{REDACTED}", text)
        text = _URL.sub(rf"\1{REDACTED}@", text)
        text = _TOKEN.sub(REDACTED, text)
        text = _BEARER.sub(rf"\1{REDACTED}", text)
        for assignment in _ASSIGNMENTS:
            text = assignment.sub(rf"\1\2{REDACTED}", text)
        return _BELOW.sub(rf"\1{REDACTED}", text)


class Redactor:
    """Takes secrets, the path of one copy and the user's own names out of what a trial left."""

    def __init__(
        self,
        secrets: Iterable[str],
        copy: Path,
        *,
        environment: Mapping[str, str] = os.environ,
        at_start: bool = False,
    ) -> None:
        """Collect what to hide.

        Args:
            secrets: The names of the variables the runner passes on, whose values are secret.
            copy: The disposable copy the trial runs in; it need not exist any more.
            environment: The variables of Black Temple itself.
            at_start: Whether to take out the path of ``copy`` only at the start of a word. That of
                a setup can be as short as ``/app``, and then be found inside another path.
        """
        self._secrets = Secrets(secrets, environment=environment)

        copies = [_Folder(path) for path in _copy_paths(copy, environment)]
        inside = "|".join(folder.pattern + folder.separator for folder in copies)
        itself = "|".join(folder.pattern for folder in copies)
        begin = r"(?<![^\s\"'`@])" if at_start else ""  # an import is written with @
        end = r"(?![\w-]|\.\w)" if at_start else r"(?![\w-])"  # /app.d is another folder
        homes = _home_paths(environment)
        users = [environment.get(name, "") for name in ("USER", "LOGNAME", "USERNAME")]
        users += [found[1] for home in homes if (found := _USER_HOME.search(home))]
        self._places = [
            (re.compile(rf"{begin}(?:{inside})(?=[^\s\"'`<>|:;,)\]}}/\\])", re.IGNORECASE), ""),
            (re.compile(rf"{begin}(?:{itself}){end}", re.IGNORECASE), "."),
        ]
        if homes:
            any_home = "|".join(_Folder(path).pattern for path in homes)
            start = rf"(?:(?<![\w.-])|{_AFTER_ESCAPE})"
            home = re.compile(rf"{start}(?:{any_home})(?![\w-]|\.\w)", re.IGNORECASE)
            self._places.append((home, "~"))
        if user := _any_name(users):
            self._places.append((re.compile(user), _USER))
        if host := _any_name(_host_names(environment)):
            self._places.append((re.compile(host, re.IGNORECASE), _HOST))

    def text(self, text: str) -> str:
        """Return the text without what must not be shown.

        Shorten a text only afterwards: half a secret is no longer recognised.
        """
        text = self._secrets.hide(text)
        for pattern, name in self._places:
            text = pattern.sub(name, text)
        return text

    def value(self, value: object) -> object:
        """Return a value as JSON can hold it, with every text in it redacted.

        The value of a field that is named like a secret is hidden as a whole. What JSON does not
        know, such as a date, becomes a text.
        """
        return self._value(value, 0)

    def _value(self, value: object, depth: int) -> object:
        if isinstance(value, str):
            return self.text(value)
        if (
            value is None
            or isinstance(value, int)
            or (isinstance(value, float) and math.isfinite(value))
        ):
            too_long = isinstance(value, int) and value.bit_length() > _MAX_BITS
            return _TOO_LONG if too_long else value
        if isinstance(value, Mapping | list | tuple) and depth >= _MAX_DEPTH:
            return _TOO_DEEP
        if isinstance(value, Mapping):
            return self._fields(value, depth)
        if isinstance(value, list | tuple):
            return [self._value(item, depth + 1) for item in value]
        return self.text(str(value))

    def _fields(self, values: Mapping[str, object], depth: int) -> dict[str, object]:
        fields: dict[str, object] = {}
        numbers: dict[str, int] = {}
        for name, value in values.items():
            key = shown = self.text(str(name))
            while key in fields:  # two names may look the same once redacted: neither is lost
                numbers[shown] = numbers.get(shown, 1) + 1
                key = f"{shown} ({numbers[shown]})"
            secret = _SECRET_NAME.search(str(name))
            fields[key] = REDACTED if secret else self._value(value, depth + 1)
        return fields


class _Folder:
    """The patterns of a folder's path, however its separators are written and escaped."""

    def __init__(self, path: str) -> None:
        first, *others = re.split(r"[/\\]+", path.rstrip("/\\"))
        if path.startswith("/"):
            # A backslash after such a path is no separator but starts an escape, such as "\n".
            self.separator = r"\\{0,7}/"
        else:
            self.separator = r"(?:\\{1,8}/?|/)"
        if first.endswith(":"):
            start = rf"(?:{re.escape(first)}|/{re.escape(first[:-1])})"  # C: is /c in Git's shell
        else:
            start = re.escape(first)
        self.pattern = self.separator.join([start, *map(re.escape, others)])


def _forms(secret: str) -> Iterator[str]:
    """Yield a secret as it is, as in a JSON text and as in a URL."""
    raw = os.fsencode(secret)  # a variable may hold bytes that are not UTF-8
    yield secret
    yield raw.decode("utf-8", errors="replace")  # as the output of a program is read
    yield json.dumps(secret)[1:-1]
    yield json.dumps(secret, ensure_ascii=False)[1:-1]
    yield quote(raw)
    yield quote(raw, safe="")
    yield quote(raw, safe="!'()*")  # as JavaScript does it
    yield quote_plus(raw)


def _copy_paths(copy: Path, environment: Mapping[str, str]) -> list[str]:
    real = os.path.realpath(copy)
    # A program may name the copy by the path of the temporary folder before links are resolved, or
    # on Windows by its short form. On macOS that path is the real one without /private.
    folders = (environment.get(name) for name in ("TMPDIR", "TEMP", "TMP"))
    paths = [str(copy), real, *(f"{folder}/{copy.name}" for folder in folders if folder)]
    if real.startswith("/private/"):
        paths.append(real.removeprefix("/private"))
    return _longest_first(paths)


def _home_paths(environment: Mapping[str, str]) -> list[str]:
    homes = [environment.get(name, "") for name in ("HOME", "USERPROFILE")]
    paths = [path for home in homes if home for path in (home, os.path.realpath(home))]
    # A home that is the root, as in some containers, would be found at the start of every path.
    return _longest_first(path for path in paths if re.match(r"(?:[A-Za-z]:)?[/\\]+[^/\\]", path))


def _host_names(environment: Mapping[str, str]) -> list[str]:
    # Windows always sets the variable, and there the function may take long.
    name = environment.get("COMPUTERNAME") or platform.node()
    return [name, name.partition(".")[0]]


def _any_name(names: Iterable[str]) -> str:
    """Return a pattern for any of the names as a whole word, empty where none can be hidden."""
    kept = [n for n in names if len(n) >= _MIN_NAME and n.lower() not in _COMMON_NAMES]
    any_of = "|".join(map(re.escape, _longest_first(kept)))
    return any_of and rf"(?:(?<!\w)|{_AFTER_ESCAPE})(?:{any_of})(?!\w)"


def _longest_first(texts: Iterable[str]) -> list[str]:
    """Return the texts without repeats, so that a pattern tries a text before a part of it."""
    return sorted(set(texts), key=lambda text: (-len(text), text))
