import re
import ipaddress
from urllib.parse import urlparse


# Find HTTP and HTTPS links in the email text.
def extract_urls(text):
    pattern = r"https?://[^\s<>'\"]+"
    urls = re.findall(pattern, text)

    # Trim punctuation that may belong to the sentence around the link.
    return [
        url.rstrip(".,;!?)]")
        for url in urls
    ]


def analyze_url(url, sender_domain=""):
    # Split the link into parts without opening the page.
    parsed_url = urlparse(url)

    domain = (parsed_url.hostname or "").lower()
    path = parsed_url.path

    # Look for words in the link that are common in account or password requests.
    suspicious_words = [
        "login",
        "verify",
        "secure",
        "account",
        "update",
        "password",
        "confirm"
    ]

    suspicious_word_found = any(
        word in url.lower()
        for word in suspicious_words
    )

    # Check for HTTPS by reading the link text without testing the connection.
    uses_https = parsed_url.scheme.lower() == "https"

    # Check whether the host is an IP address instead of a domain name.
    try:
        ipaddress.ip_address(domain)
        has_ip_address = True
    except ValueError:
        has_ip_address = False

    sender_domain = sender_domain.lower().strip()

    # Compare sender domain with URL domain
    # Subdomains of the sender's domain are accepted.
    if sender_domain and domain:
        domain_matches_sender = (
            domain == sender_domain
            or domain.endswith("." + sender_domain)
        )
        # Flag a different host when both domains are known.
        domain_mismatch = not domain_matches_sender
    else:
        domain_matches_sender = None
        domain_mismatch = False

    # Return the link details, including length, many dots, and special characters.
    return {
        "url": url,
        "length": len(url),
        "uses_https": uses_https,
        "has_ip_address": has_ip_address,
        "has_many_dots": domain.count(".") >= 3,
        "suspicious_word": suspicious_word_found,
        "domain": domain,
        "path": path,
        "domain_matches_sender": domain_matches_sender,
        "domain_mismatch": domain_mismatch,
        "special_characters": sum(
            char in "@?=&%"
            for char in url
        )
    }


# Run the same checks on every link found in the email.
def analyze_all_urls(text, sender_domain=""):
    urls = extract_urls(text)
    results = []

    for url in urls:
        results.append(
            analyze_url(url, sender_domain)
        )

    return results