"""Kullanıcıdan gelen iş parametrelerini doğrular.

Hem API hem worker aynı kuralları kullanır: API hatalı isteği kuyruğa hiç
almaz, worker ise kuyruğa başka yoldan giren bir mesaja da güvenmez.
"""
import ipaddress
import re
from urllib.parse import urlsplit

MAX_PORTS = 100

# Harf/rakamla başlar ve biter: "-oN" gibi bir değer komut seçeneği olarak geçemez.
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def validate_host(value):
    """Geçerli bir alan adı veya IP adresiyse döndürür, değilse ValueError verir."""
    if not isinstance(value, str):
        raise ValueError("Target must be a string")
    host = value.strip()
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    if not 0 < len(host) <= 253 or not all(_LABEL.fullmatch(p) for p in host.split(".")):
        raise ValueError("Target must be a valid domain name or IP address")
    return host


def validate_url(value):
    """Yalnızca geçerli http/https adreslerini kabul eder."""
    if not isinstance(value, str):
        raise ValueError("URL must be a string")
    url = value.strip()
    if any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError("URL must not contain whitespace")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("URL must start with http:// or https://")
    validate_host(parts.hostname)
    return url


def validate_ports(value):
    """1-65535 aralığında, sınırlı sayıda port kabul eder."""
    if not isinstance(value, list) or not 0 < len(value) <= MAX_PORTS:
        raise ValueError(f"Ports must be a list of 1 to {MAX_PORTS} numbers")
    if any(type(p) is not int or not 1 <= p <= 65535 for p in value):
        raise ValueError("Ports must be numbers between 1 and 65535")
    return value


# İş türü -> (parametre adı, doğrulayıcı). Burada olmayan iş türü çalışmaz.
JOB_PARAMS = {
    "ping": ("target", validate_host),
    "port_scan": ("target", validate_host),
    "os_detection": ("target", validate_host),
    "whois_lookup": ("domain", validate_host),
    "katana": ("url", validate_url),
    "http_headers": ("url", validate_url),
}


def validate_job(job):
    """Yalnızca bilinen ve doğrulanmış alanları içeren yeni bir iş döndürür."""
    if not isinstance(job, dict):
        raise ValueError("Request body must be a JSON object")
    job_type = job.get("job_type")
    if not isinstance(job_type, str) or job_type not in JOB_PARAMS:
        raise ValueError("Unknown job type")
    name, validator = JOB_PARAMS[job_type]
    clean = {"job_type": job_type, name: validator(job.get(name))}
    if job_type == "port_scan" and "ports" in job:
        clean["ports"] = validate_ports(job["ports"])
    return clean
