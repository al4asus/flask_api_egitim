"""Komut enjeksiyonuna karşı testler. Çalıştırmak için: cd deneme && python -m pytest"""
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Testler ağ veya veritabanı kullanmaz; dış kütüphanelerin yerine sahteleri konur.
for name in ("pika", "pika.exceptions", "psycopg2", "whois", "requests"):
    sys.modules.setdefault(name, MagicMock())

import worker  # noqa: E402
from validation import validate_job  # noqa: E402

ATTACKS = [
    "8.8.8.8; echo HACKED",
    "8.8.8.8 && id",
    "8.8.8.8 | cat /etc/passwd",
    "$(id)",
    "`id`",
    "8.8.8.8\nid",
    "-oN/tmp/out",
    "--script=evil",
    "",
    None,
    ["8.8.8.8"],
]


@pytest.mark.parametrize("job_type,param", [
    ("ping", "target"), ("os_detection", "target"),
    ("port_scan", "target"), ("whois_lookup", "domain"),
])
@pytest.mark.parametrize("attack", ATTACKS)
def test_host_attacks_are_rejected(job_type, param, attack):
    with pytest.raises(ValueError):
        validate_job({"job_type": job_type, param: attack})


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com", "-u http://example.com",
    "http://", "http://exa mple.com", "http://-x.com", None,
])
def test_bad_urls_are_rejected(url):
    with pytest.raises(ValueError):
        validate_job({"job_type": "katana", "url": url})


@pytest.mark.parametrize("job", [
    {"job_type": "command", "command": "id"}, {"job_type": ["ping"]}, {}, None, "ping",
    {"job_type": "port_scan", "target": "example.com", "ports": [0]},
    {"job_type": "port_scan", "target": "example.com", "ports": ["22"]},
    {"job_type": "port_scan", "target": "example.com", "ports": list(range(1, 102))},
])
def test_bad_jobs_are_rejected(job):
    with pytest.raises(ValueError):
        validate_job(job)


@pytest.mark.parametrize("host", ["8.8.8.8", "::1", "example.com", "scanme.nmap.org", "localhost"])
def test_valid_hosts_are_accepted(host):
    assert validate_job({"job_type": "ping", "target": host}) == {"job_type": "ping", "target": host}


def test_unknown_fields_are_dropped():
    job = validate_job({"job_type": "ping", "target": "8.8.8.8", "command": "id"})
    assert "command" not in job


@pytest.fixture
def run(monkeypatch):
    run = MagicMock()
    run.return_value.stdout = b"ok"
    monkeypatch.setattr(worker.subprocess, "run", run)
    monkeypatch.setattr(worker, "save_result_to_db", MagicMock())
    return run


def deliver(message):
    channel, method = MagicMock(), MagicMock(delivery_tag=1)
    worker.callback(channel, method, None, message)
    channel.basic_ack.assert_called_once_with(delivery_tag=1)


@pytest.mark.parametrize("job_type,expected", [
    ("ping", ["ping", "-c", "4", "example.com"]),
    ("os_detection", ["nmap", "-O", "example.com"]),
])
def test_worker_never_uses_a_shell(run, job_type, expected):
    deliver(json.dumps({"job_type": job_type, "target": "example.com", "job_id": "1"}))
    assert run.call_args.args[0] == expected
    assert not run.call_args.kwargs.get("shell")


@pytest.mark.parametrize("message", [
    json.dumps({"job_type": "ping", "target": "8.8.8.8; id", "job_id": "1"}),
    json.dumps({"job_type": "command", "command": "id", "job_id": "1"}),
    "not json",
])
def test_worker_rejects_messages_that_bypass_the_api(run, message):
    deliver(message)
    run.assert_not_called()
