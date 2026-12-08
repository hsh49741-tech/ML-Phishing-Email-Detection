"""Version 1 projection of an authoritative analysis. Original email input is not accepted."""

import ipaddress
import json
import re

from localization import CATALOGUE


VERSION = 1
EVIDENCE_LIMIT = 65536
RESTRICTED_LIMIT = 32768
DNS_STATUSES = frozenset({
    "DNS lookup successful", "No MX records found", "Domain does not exist",
    "DNS lookup timed out", "DNS servers unavailable", "DNS lookup failed", "Not checked",
})
PHRASES = frozenset({
    "verify your account", "verify your identity", "confirm your account", "update your account",
    "reset your password", "click here", "urgent", "immediately", "account suspended",
    "account locked", "confirm your password", "enter your password", "security alert",
    "payment required",
})
DOMAIN_WORDS = frozenset({"verify", "secure", "account", "login", "update", "support", "payment"})
FINDINGS = frozenset({
    "finding.model", "finding.sender_format", "finding.domain_keyword", "finding.domain_format",
    "finding.url_https", "finding.url_mismatch", "finding.url_ip", "finding.url_dots",
    "finding.url_keyword", "finding.none",
})
RISK = frozenset({"Likely Legitimate", "Suspicious - Review Required", "Potential Phishing"})
PREDICTIONS = frozenset({"Legitimate", "Potential Phishing"})
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")


def _hostname(value, allow_ip=False):
    if not isinstance(value, str) or len(value) > 254:
        return None
    name = value.lower().removesuffix(".")
    if allow_ip and "%" not in name:
        try:
            ipaddress.ip_address(name)
            return name
        except ValueError:
            pass
    return name if HOST.fullmatch(name) else None


def _boolean(value):
    if type(value) is not bool:
        raise ValueError("Invalid snapshot observation.")
    return value


def _count(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Invalid snapshot count.")
    return value


def _url(item):
    matches = item["domain_matches_sender"]
    return {
        "host": _hostname(item["domain"], allow_ip=True),
        "https": _boolean(item["uses_https"]),
        "ip": _boolean(item["has_ip_address"]),
        "many_dots": _boolean(item["has_many_dots"]),
        "keyword": _boolean(item["suspicious_word"]),
        "matches_sender": _boolean(matches) if matches is not None else None,
        "mismatch": _boolean(item["domain_mismatch"]),
        "special_characters": _count(item["special_characters"], 50000),
    }


def _domain(domain):
    status = domain["dns_status"]
    if status not in DNS_STATUSES:
        raise ValueError("Unknown DNS status.")
    message = domain["message"]
    if not isinstance(message, str):
        raise ValueError("Invalid domain observation.")
    keyword = message.removeprefix("Potentially suspicious domain keyword: ")
    return {
        "host": _hostname(domain["domain"]) if domain["domain_exists_format"] is True else None,
        "valid_format": _boolean(domain["domain_exists_format"]),
        "keyword": keyword if keyword in DOMAIN_WORDS else None,
        "keyword_signal": _boolean(domain["suspicious_domain"]),
        "status": status,
        "dns_exists": _boolean(domain["dns_exists"]),
        "mx_exists": _boolean(domain["mx_exists"]),
        "mail_hosts": [_hostname(host) for host in domain["mail_servers"]],
        "present": bool(domain["domain"]),
    }


def _finding(reason, phrase_count):
    key = CATALOGUE["terms"]["finding"].get(reason)
    if key in FINDINGS:
        return {"key": key}
    if reason == f"The email contains {phrase_count} potentially suspicious phrase(s).":
        return {"key": "finding.phrase_count", "count": phrase_count}
    raise ValueError("Unknown analysis finding.")


def _copy(key):
    pair = CATALOGUE["messages"][key]
    return {language: pair[language] for language in ("en", "ar")}


def _recommendations(score, sender_valid, urls, findings):
    # Mirror the current live presentation rules. Save their selected text and
    # context now so reopening never applies newer recommendation rules.
    if score < 50:
        ids = ["pause", "secrets", "official", "report"]
    elif score < 70:
        ids = ["review", "request", "links"]
    else:
        ids = ["alert", "attachments", "independent"]
    if not sender_valid:
        ids.append("address")
    signals = [
        key for flag, key in (
            ("ip", "report.link_ip_signal"),
            ("mismatch", "report.link_mismatch_signal"),
            ("keyword", "report.link_keyword_signal"),
        ) if any(item[flag] for item in urls)
    ]
    if signals:
        ids.append("suspicious_links")

    items = []
    for key in ids:
        title = "verify" if key in ("official", "independent") else key
        context = {
            "address": ["report.syntax_failed"],
            "suspicious_links": signals,
            "alert": ["finding.none" if findings == [{"key": "finding.none"}] else "report.low_risk_guidance"],
        }.get(key, [])
        items.append({
            "id": key,
            "title": _copy(f"mission.{title}.title"),
            "advice": _copy(f"mission.{key}.advice"),
            "guidance": _copy(f"mission.{title}.guidance"),
            "context": [_copy(value) for value in context],
        })
    return items


def snapshot(report):
    content = report["content"]
    phrases = content["suspicious_phrases_found"]
    phrase_count = _count(content["number_of_suspicious_phrases"], len(PHRASES))
    if len(phrases) != phrase_count or any(value not in PHRASES for value in phrases):
        raise ValueError("Unknown or inconsistent matched phrases.")
    urls = [_url(item) for item in report["urls"]]
    email_valid = _boolean(report["email_valid"])
    scores = report["trust_score"]
    score = _count(scores["trust_score"], 100)
    classification = scores["classification"]
    prediction = report["ml_result"]["prediction"]
    probability = report["ml_result"]["phishing_probability"]
    if (classification not in RISK or prediction not in PREDICTIONS
            or type(probability) not in (int, float) or not 0 <= probability <= 1):
        raise ValueError("Unknown assessment values.")
    findings = [_finding(reason, phrase_count) for reason in scores["reasons"]]
    evidence = {
        "sender_valid": email_valid,
        "domain": _domain(report["domain"]),
        "phrases": phrases,
        "phrase_count": phrase_count,
        "content_flag": _boolean(content["has_suspicious_content"]),
        "urls": urls,
    }
    restricted = {
        "score": score,
        "classification": classification,
        "prediction": prediction,
        "probability": probability,
        "findings": findings,
        "recommendations": _recommendations(score, email_valid, urls, findings),
    }
    return _encode(evidence, EVIDENCE_LIMIT), _encode(restricted, RESTRICTED_LIMIT)


def _encode(payload, limit):
    payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(payload.encode("utf-8")) > limit:
        raise ValueError("Saved report exceeds the storage limit.")
    return payload
