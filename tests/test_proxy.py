"""Wem der Dienst glaubt, wer anfragt: nur dem eigenen Rechner oder MUSTERDEPOT_FORWARDED_IPS – nie jedem. Sonst liesse sich die
Bremse der Anmeldung umgehen. Geprüft wird die Startzeile so, wie systemd sie an die Shell gibt, mit einem «uvicorn»,
das nur seine Angaben zeigt; danach entscheidet die echte Auswertung des Webservers mit der Liste, die dabei herauskommt."""
import asyncio
import re
import subprocess
import tempfile
from pathlib import Path

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ROOT = Path(__file__).resolve().parent.parent
UNIT = (ROOT / "deploy" / "musterdepot.service").read_text(encoding="utf-8")
START = re.search(r"^ExecStart=/bin/sh -c '([^']*)'$", UNIT, re.M).group(1)


def started(line, **settings):
    """Die Angaben, mit denen die Shell den Webserver startet."""
    with tempfile.TemporaryDirectory() as folder:
        for name, text in (("hostname", "echo '10.0.0.7 fd00::7 '"), ("uvicorn", 'printf "%s\\n" "$@"')):
            (Path(folder) / name).write_text("#!/bin/sh\n" + text + "\n")
            (Path(folder) / name).chmod(0o755)
        line = line.replace("/opt/musterdepot/venv/bin/uvicorn", "uvicorn")
        out = subprocess.run(["/bin/sh", "-c", line], capture_output=True, text=True,
                             env=dict(settings, PATH=folder + ":/usr/bin:/bin", MUSTERDEPOT_HOST="0.0.0.0", MUSTERDEPOT_PORT="8080"))
    return out.stdout.splitlines()


def seen(trusted, sender, claimed):
    """Wen der Webserver für den Absender hält, und über welches Protokoll."""
    found = []

    async def app(scope, receive, send):
        found.append((scope["client"][0], scope["scheme"]))
    headers = [(b"x-forwarded-for", claimed), (b"x-forwarded-proto", b"https")]
    asyncio.run(ProxyHeadersMiddleware(app, trusted_hosts=trusted)(
        {"type": "http", "client": (sender, 1), "scheme": "http", "headers": headers}, None, None))
    return found[0]


NORMAL = started(START.replace("$$", "$"))
NAMED = started(START.replace("$$", "$"), MUSTERDEPOT_FORWARDED_IPS="10.0.0.5")
TRUSTED = NORMAL[-1]


def test_only_this_machine_or_the_named_proxy_is_believed():
    assert "$" not in START.replace("$$", "") and "%" not in START and "*" not in START
    assert NORMAL[:5] == ["app.main:app", "--host", "0.0.0.0", "--port", "8080"] and NORMAL[-3:-1] == ["--proxy-headers", "--forwarded-allow-ips"]
    assert TRUSTED.rstrip(",") == "127.0.0.1,::1,10.0.0.7,fd00::7"
    assert NAMED[-1] == "10.0.0.5" and len(NAMED) == len(NORMAL)


def test_a_stranger_cannot_pose_as_another_address():
    assert seen(TRUSTED, "10.0.0.99", b"6.6.6.6") == ("10.0.0.99", "http")
    assert seen("*", "10.0.0.99", b"6.6.6.6") == ("6.6.6.6", "https")      # so war es vorher


def test_behind_the_proxy_the_real_address_and_https_arrive():
    assert all(seen(TRUSTED, own, b"203.0.113.9") == ("203.0.113.9", "https") for own in ("127.0.0.1", "::1", "10.0.0.7", "fd00::7"))
    assert seen("10.0.0.5", "10.0.0.5", b"203.0.113.9") == ("203.0.113.9", "https")


def test_what_a_visitor_claims_before_the_proxy_does_not_count():
    assert seen(TRUSTED, "127.0.0.1", b"6.6.6.6, 203.0.113.9")[0] == "203.0.113.9"
    assert seen("*", "127.0.0.1", b"6.6.6.6, 203.0.113.9")[0] == "6.6.6.6"      # so war es vorher
