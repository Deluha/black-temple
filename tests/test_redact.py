"""Redaction: no secret, no path of the copy and no name of the user gets through."""

from __future__ import annotations

import datetime as dt
import json
import os
import platform
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

import pytest

from black_temple._redact import Redactor

if TYPE_CHECKING:
    from collections.abc import Mapping

COPY = Path("/tmp/black-temple-x1")  # noqa: S108  # only a name: nothing is written there
ODD = 'pa"ss/wo\\rd é1'  # what JSON and a URL write differently
HOME = {"HOME": "/home/alice", "USER": "alice"}


@pytest.fixture(autouse=True)
def _machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "node", lambda: "Wonderland.local")


def redact(text: str, environment: Mapping[str, str] | None = None) -> str:
    return Redactor(("PLAIN",), COPY, environment=environment or {}).text(text)


@pytest.mark.parametrize(
    "form",
    [
        ODD,
        json.dumps(ODD)[1:-1],
        json.dumps(ODD, ensure_ascii=False)[1:-1],
        quote(ODD),
        quote(ODD, safe=""),
    ],
)
def test_the_value_of_a_passed_on_variable_is_hidden_in_every_form(form: str) -> None:
    assert redact(f"<{form}>", {"PLAIN": ODD}) == "<[redacted]>"


@pytest.mark.parametrize(
    "name",
    [
        *("GITHUB_TOKEN", "DB_PASSWORD", "OPENAI_API_KEY", "APIKEY", "my_secret_2", "KEY"),
        *("DB_PWD", "PASS", "SMTP_PASS", "db_pass", "DB_PASSWORD_PROD"),
    ],
)
def test_a_variable_named_like_a_secret_is_hidden_unasked(name: str) -> None:
    assert redact("is hunter2hunter2", {name: "hunter2hunter2"}) == "is [redacted]"


@pytest.mark.parametrize("name", ["PWD", "OLDPWD", "KEYBOARD", "EDITOR", "SSH_ASKPASS", "COMPASS"])
def test_another_variable_is_not(name: str) -> None:
    assert redact("is hunter2hunter2", {name: "hunter2hunter2"}) == "is hunter2hunter2"


def test_a_value_that_is_not_utf_8_is_hidden_as_well() -> None:
    value = "hunter2\udce9hunter2"  # as Python holds the byte E9 of another encoding
    text = f"{value} {json.dumps(value)}"
    if os.name != "nt":  # there a variable holds no bytes
        text += " hunter2%E9hunter2 hunter2\ufffdhunter2"
    assert "hunter2" not in redact(text, {"DB_PASSWORD": value})


def test_a_short_value_hides_nothing() -> None:
    assert redact("it is true", {"PLAIN": "true"}) == "it is true"


def test_a_secret_inside_a_longer_one_leaves_no_rest() -> None:
    values = {"A_TOKEN": "hunter2hunter2", "B_TOKEN": "hunter2hunter2-and-more"}
    assert redact("is hunter2hunter2-and-more", values) == "is [redacted]"


# Put together here, so that no scanner takes this file for a leak.
CREDENTIALS = [
    "sk-" + "ant-api03-" + "a1B2" * 8,
    "gh" + "p_" + "a1B2" * 9,
    "gh" + "s_123_" + "eyJ" + "a1B2" * 5 + "." + "c3" * 9 + "." + "d4-" * 5,
    "github" + "_pat_" + "a1B2" * 9,
    "gl" + "pat-" + "a1B2" * 5,
    "xo" + "xb-" + "1234567890-" * 2 + "abc",
    "AK" + "IA" + "A1B2" * 4,
    "AI" + "za" + "a1B2-" * 7,
    "sk" + "_live_" + "a1B2" * 6,
    "eyJ" + "a1B2" * 5 + "." + "eyJ" + "c3" * 9 + "." + "d4-_" * 5,
    "-----BEGIN RSA PRIVATE" + " KEY-----\nMIIE+/a=\nb2\n-----END RSA PRIVATE" + " KEY-----",
]


@pytest.mark.parametrize("credential", CREDENTIALS)
@pytest.mark.parametrize(
    "around",
    [
        *("{}", 'say "{}" now', "a\\n{}\\nb", "x={} y", "a%3D{} b", "%2f{} b"),
        *(r"\u0022{}\u0022", r"\x22{}\x22", r"\u001b[32m{}\u001b[0m"),
        *("\x1b[32m{}\x1b[0m", "\x1b[01;31m\x1b[K{}\x1b[m\x1b[K", "\x1b[38;5;208m{}\x1b[0m"),
    ],
)
def test_a_known_credential_is_hidden_wherever_it_stands(credential: str, around: str) -> None:
    assert redact(around.format(credential)) == around.format("[redacted]")


@pytest.mark.parametrize("mark", ["", "+", "> ", "   12\t", "   12→"])
def test_a_private_key_without_its_end_is_hidden_in_a_listing(mark: str) -> None:
    lines = ["-----BEGIN PRIVATE" + " KEY-----", "MIIEa1", "b2c3d4"]
    text = redact("\n".join(mark + line for line in lines) + "; after")
    assert "MIIEa1" not in text
    assert "b2c3d4" not in text
    assert text.endswith("; after")


KEY = ["-----BEGIN PRIVATE" + " KEY-----", "MIIEa1", "b2;c3", "-----END PRIVATE" + " KEY-----"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("\n".join(f'"{line}\\n"' for line in KEY), r'"[redacted]\n"'),
        (" +\n".join(f"'{line}\\n'" for line in KEY), r"'[redacted]\n'"),
        (json.dumps([*KEY, "after"]), '["[redacted]", "after"]'),
        (json.dumps(json.dumps(KEY)), r'"[\"[redacted]\"]"'),
        ("\n".join(f"{n} | {line}" for n, line in enumerate(KEY)), "0 | [redacted]"),
        ("\n".join(f"# {line}" for line in KEY), "# [redacted]"),
        ("\n".join(f"\x1b[32m{line}\x1b[0m" for line in KEY), "\x1b[32m[redacted]\x1b[0m"),
        ("\n".join([*KEY, "between", *KEY]), "[redacted]\nbetween\n[redacted]"),
        ('["' + '", "'.join(KEY[:2]) + '"] {after}', '["[redacted]{after}'),
    ],
)
def test_a_private_key_is_hidden_whatever_stands_between_its_lines(
    text: str, expected: str
) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("postgres://bob:hunt@er2@db/x", "postgres://bob:[redacted]@db/x"),
        ("PASSWORD=hunter2 run", "PASSWORD=[redacted] run"),
        ("password: 'hunter2 two' x", "password: '[redacted]' x"),
        (r'password = "hun\"ter2" x', 'password = "[redacted]" x'),
        ('{"api_key": "hunter2"}', '{"api_key": "[redacted]"}'),
        (r"{\"apiKey\": \"hunter2 two\", \"a\": 1}", r"{\"apiKey\": \"[redacted]\", \"a\": 1}"),
        ("export OPENAI_KEY=hunter2", "export OPENAI_KEY=[redacted]"),
        ("?access_token=hunter2&page=2", "?access_token=[redacted]&page=2"),
        ("login --db-password hunter2 -v", "login --db-password [redacted] -v"),
        ("Authorization: Basic aHVudGVyMg==", "Authorization: [redacted]"),
        ("'Authorization': 'token hunter2'", "'Authorization': '[redacted]'"),
        ("a bearer " + "a1B2" * 5, "a bearer [redacted]"),
        # A character that may end a password only does so where something else begins.
        ("DB_PASSWORD=x7&Kp2!qz\nA=1", "DB_PASSWORD=[redacted]\nA=1"),
        ("DB_PASSWORD=x7;Kp2!qz\nA=1", "DB_PASSWORD=[redacted]\nA=1"),
        ("DB_PASSWORD=x7'Kp2\"!qz\nA=1", "DB_PASSWORD=[redacted]\nA=1"),
        ("password: don't-tell", "password: [redacted]"),
        ("DB_PASSWORD=\x1b[01;31m\x1b[Khunter2\x1b[m", "DB_PASSWORD=[redacted]"),
        ("PASSWORD=x7&Kp2; run", "PASSWORD=[redacted]; run"),
        ("PASSWORD=x7;Kp2 & run", "PASSWORD=[redacted] & run"),
        ("curl 'http://a/?token=x7&b=1' -v", "curl 'http://a/?token=[redacted]&b=1' -v"),
        ('{"run": "PASSWORD=x7&Kp2", "a": 1}', '{"run": "PASSWORD=[redacted]", "a": 1}'),
        (r"{\"run\": \"PASSWORD=x7\"}", r"{\"run\": \"PASSWORD=[redacted]\"}"),
        ('PASSWORD="" run', 'PASSWORD="" run'),
        # A quote of the value itself is escaped once more than those around it.
        (
            json.dumps(json.dumps({"password": 'hun"ter2 rest', "b": 1})),
            json.dumps(json.dumps({"password": "[redacted]", "b": 1})),
        ),
        ('PASSWORD="hunter2\nsecond" run', 'PASSWORD="[redacted]" run'),
        ('PASSWORD="hunter2 two\nsecond line', 'PASSWORD="[redacted]\nsecond line'),
        ("SMTP_PASS=hunter2 run", "SMTP_PASS=[redacted] run"),
        ("db_pwd=hunter2", "db_pwd=[redacted]"),
        ("Uid=sa;Pwd=hunter2;Database=x", "Uid=sa;Pwd=[redacted];Database=x"),
        ("DB_PASSWORD_PROD=hunter2", "DB_PASSWORD_PROD=[redacted]"),
        ("API_KEY_PROD=hunter2", "API_KEY_PROD=[redacted]"),
        ("API_TOKEN_STAGING=hunter2", "API_TOKEN_STAGING=[redacted]"),
        ("os.environ['DB_PASSWORD'] = 'hunter2'", "os.environ['DB_PASSWORD'] = '[redacted]'"),
        ('h["Authorization"] = "token hunter2"', 'h["Authorization"] = "[redacted]"'),
        ("const password: string = 'hunter2';", "const password: string = '[redacted]';"),
        ('password: str | None = "hunter2 two"', 'password: str | None = "[redacted]"'),
        ("password: string", "password: [redacted]"),
        ("if token == value:", "if token == [redacted]"),
        # What a name is given may hold another one.
        (
            'config["credentials"] = {"password": "hunter2"}',
            'config["credentials"] = {"password": "[redacted]"}',
        ),
        (
            '{"credentials_prod":{"password":"hunter2"}}',
            '{"credentials_prod":{"password":"[redacted]"}}',
        ),
        (
            'const token: string = login({password: "hunter2"});',
            'const token: [redacted] = login({password: "[redacted]"});',
        ),
        # No block of YAML: that stands after a colon, and its value is indented.
        ("PASSWORD=|\nA=1", "PASSWORD=[redacted]\nA=1"),
        ("password: |hunter2", "password: [redacted]"),
        ("password: |\nuser: a", "password: [redacted]\nuser: a"),
    ],
)
def test_a_password_given_in_a_text_is_hidden(text: str, expected: str) -> None:
    assert redact(text) == expected
    assert redact(expected) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("password: |\n  hunter2\nuser: a", "password: |\n  [redacted]\nuser: a"),
        (
            "a:\n  - password: >-\n      hunter2\n\n      hunter2\n    user: a",
            "a:\n  - password: >-\n      [redacted]\n    user: a",
        ),
        ("DB_PWD: |2\r\n  hunter2\r\nuser: a", "DB_PWD: |2\r\n  [redacted]\nuser: a"),
        # In a listing the block has no end that could be told.
        (
            "     9\tpassword: |\n    10\t  a\n    11\tuser: a",
            "     9\tpassword: [redacted]\n    10\t  a\n    11\tuser: a",
        ),
        # The quotation around it still finds its end.
        ('TOKEN="a\nhunter2\npassword: |\n  b"\nc', 'TOKEN="[redacted]"\nc'),
    ],
)
def test_a_block_below_its_name_is_hidden(text: str, expected: str) -> None:
    assert redact(text) == expected
    assert redact(expected) == expected


@pytest.mark.parametrize(
    "text",
    [
        "PASS: test_foo.sh and --- PASS: TestFoo (0.00s), PASS=10, first_pass = 3",
        "PWD=/some/path OLDPWD=/a pwd=$(pwd)",
        "TOKEN_COUNT=12 PASSWORD_FILE=/run/x API_KEY_ID=ab TOKEN_ADD = 14",
        "if password:\n    login()\npassword:\n  type: string",
        "A task-force-management-system-review and disk-usage-of-the-whole-machine",
        "tokens: 1200, key: value, Token::new, monkey = 1",
        "http://localhost:8080/a and git@github.com:a/b.git",
        "bearer tokens are used; the password is asked for",
        "--password --verbose",
        "https://example.com/~x",
    ],
)
def test_ordinary_text_stays(text: str) -> None:
    assert redact(text, HOME) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"{COPY.as_posix()}/src/a.py", "src/a.py"),
        (f"cd {COPY.as_posix()} && ls", "cd . && ls"),
        (f"cd {COPY.as_posix()}/", "cd ./"),
        pytest.param(
            f"cwd {COPY.as_posix()}\\nnext",
            "cwd .\\nnext",
            marks=pytest.mark.skipif(os.name == "nt", reason="a backslash separates folders there"),
        ),
        (f"{COPY.as_posix()}/.env {COPY.as_posix()}/b", ".env b"),
        (f"{COPY.as_posix()}23/a", f"{COPY.as_posix()}23/a"),
        ("/scratch/black-temple-x1/a", "a"),
    ],
)
def test_a_path_in_the_copy_becomes_relative(text: str, expected: str) -> None:
    # The variable names the temporary folder as programs do, before its links are resolved.
    assert redact(text, {"TMPDIR": "/scratch"}) == expected


@pytest.mark.parametrize(
    "folder",
    [
        r"C:\Users\ALICE~1\Temp\black-temple-x1",
        r"c:\users\alice~1\temp\black-temple-x1",
        "C:/Users/ALICE~1/Temp/black-temple-x1",
        r"C:\\Users\\ALICE~1\\Temp\\black-temple-x1",
        "/c/Users/ALICE~1/Temp/black-temple-x1",
    ],
)
def test_a_windows_path_is_found_however_it_is_written(folder: str) -> None:
    redactor = Redactor((), COPY, environment={"TEMP": r"C:\Users\ALICE~1\Temp"})
    separator = "\\\\" if "\\\\" in folder else "\\" if "\\" in folder else "/"
    assert redactor.text(f"in {folder}{separator}src") == "in src"
    assert redactor.text(f"in {folder}") == "in ."


def test_the_copy_is_found_without_the_private_folder_of_macos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("os.path.realpath", lambda _path: "/private/var/t/black-temple-x1")
    redactor = Redactor((), Path("/private/var/t/black-temple-x1"), environment={})
    assert redactor.text("/var/t/black-temple-x1/a /private/var/t/black-temple-x1/b") == "a b"


def test_a_copy_reached_by_a_link_is_found_by_both_paths(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    try:
        (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links cannot be made here")
    redactor = Redactor((), tmp_path / "link", environment={})
    real = (tmp_path / "real").resolve()
    assert redactor.text(f"{tmp_path / 'link' / 'a'} {real / 'b'}") == "a b"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/home/alice/notes and /home/alice.", "~/notes and ~."),
        ("/home/alice2/a", "/home/alice2/a"),
        ("/srv/home/alice/a", "/srv/home/[user]/a"),
        ("a\\n/home/alice/b", "a\\n~/b"),
        ("by alice, not malice", "by [user], not malice"),
        ("on wonderland or Wonderland.local", "on [host] or [host]"),
    ],
)
def test_the_home_the_user_and_the_machine_are_not_named(text: str, expected: str) -> None:
    assert redact(text, HOME) == expected


@pytest.mark.parametrize("home", ["/home/alice", "/Users/alice/", r"C:\Users\alice"])
def test_the_user_is_known_by_the_home_folder_where_no_variable_names_them(home: str) -> None:
    assert redact("by alice", {"HOME": home}) == "by [user]"


def test_a_home_that_is_not_named_after_its_user_hides_no_word() -> None:
    assert redact("the data in /data/x", {"HOME": "/data"}) == "the data in ~/x"


def test_common_and_short_names_and_a_home_at_the_root_change_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platform, "node", lambda: "localhost")
    text = "the root of /etc on localhost, by al"
    assert redact(text, {"HOME": "/", "USER": "root", "LOGNAME": "al"}) == text


def test_a_value_is_redacted_however_deep_and_in_its_keys() -> None:
    redactor = Redactor((), COPY, environment={**HOME, "A_TOKEN": "hunter2hunter2"})
    value = {
        "hunter2hunter2": ["/home/alice/a", ("hunter2hunter2", 1, None, True, 1.5)],
        "apiKey": {"any": "thing"},
        "day": dt.date(2026, 12, 31),
        "huge": float("inf"),
        "long": 10**400,
        "longer": 10**5_000,
    }
    assert redactor.value(value) == {
        "[redacted]": ["~/a", ["[redacted]", 1, None, True, 1.5]],
        "apiKey": "[redacted]",
        "day": "2026-12-31",
        "huge": "inf",
        "long": 10**400,
        "longer": "[a number that is too long]",
    }


def test_names_that_look_the_same_once_redacted_are_all_kept() -> None:
    redactor = Redactor((), COPY, environment=HOME)
    values = {"/home/alice/a": 1, "~/a": 2, "~/a (2)": 3, CREDENTIALS[1]: 4, CREDENTIALS[3]: 5}
    assert redactor.value(values) == {
        "~/a": 1,
        "~/a (2)": 2,
        "~/a (2) (2)": 3,
        "[redacted]": 4,
        "[redacted] (2)": 5,
    }


def test_an_input_field_named_pass_is_hidden() -> None:
    values = {"pass": "hunter2", "smtp_pass": "hunter2", "bypass": "on"}
    assert Redactor((), COPY, environment={}).value(values) == {
        "pass": "[redacted]",
        "smtp_pass": "[redacted]",
        "bypass": "on",
    }


def test_a_hostile_nesting_ends() -> None:
    value: object = "deep"
    for _ in range(100_000):
        value = [value]
    text = json.dumps(Redactor((), COPY, environment={}).value(value), indent=2)
    assert "nested too deeply" in text


@pytest.mark.parametrize(
    "unit",
    [
        *("a", " ", "\\", "/", "-", "\\n", "alice", "/home/alice", COPY.as_posix()),
        *("sk-", "eyJ", "eyJa", "ghp_", "SG.a", "xoxb-", "bearer ", "authorization:"),
        *("://", "://a:", "://a:b@", "password=", 'password="', "password='\\", 'password=\\"'),
        *("--a-", "--token ", "-----BEGIN PRIVATE" + " KEY-----"),
        *("-----BEGIN PRIVATE" + " KEY-----;", "-----BEGIN PRIVATE" + " KEY-----" + "-;" * 9_000),
        *("password=&a", "password=;a", "password='\n", "password='\"\\", "\x1b[01;31m", "%3D"),
        *("password: |\n", "password: |\n  a\n", "password: |\n  a\n\n", "\n \n", "password: str"),
        *("password: str | None = '", "_PASS", "TOKEN_PROD", "['token'] = '", "password: \t"),
    ],
)
def test_a_hostile_text_takes_linear_time(unit: str) -> None:
    redactor = Redactor((), COPY, environment={**HOME, "A_TOKEN": "ab" * 20})

    def seconds(size: int) -> float:
        text = unit * (size // len(unit))
        start = time.process_time()
        redactor.text(text)
        return time.process_time() - start

    # As for the survey: on a slow machine the growth decides, linear work takes 4 times as long.
    whole = seconds(400_000)
    assert whole < 5 or whole < 9 * seconds(100_000)
