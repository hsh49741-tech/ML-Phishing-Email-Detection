import re
import dns.resolver
import dns.exception


# Check the sender address format without trying to verify who sent the email.
def is_valid_email_format(email):
    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    return re.match(pattern, email) is not None


# Take the part after the last @ so we can check the sender's domain.
def extract_domain(email):
    if "@" in email:
        return email.split("@")[-1].lower().strip()
    return ""


# Keep domain syntax, DNS status, and mail server results separate.
def check_domain_basic(domain):
    result = {
        "domain": domain,
        "domain_exists_format": False,
        "suspicious_domain": False,
        "dns_exists": False,
        "mx_exists": False,
        "mail_servers": [],
        "dns_status": "Not checked",
        "message": ""
    }

    if not domain:
        result["message"] = "No domain found."
        return result

    # Basic domain format validation
    if not re.fullmatch(
        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",
        domain
    ):
        result["message"] = "Invalid domain format."
        return result

    result["domain_exists_format"] = True

    # Suspicious domain keywords
    # Flag words that can be warning signs in a sender domain.
    suspicious_words = [
        "verify", "secure", "account", "login",
        "update", "support", "payment"
    ]

    for word in suspicious_words:
        if word in domain.lower():
            result["suspicious_domain"] = True
            result["message"] = (
                f"Potentially suspicious domain keyword: {word}"
            )
            break

    if not result["suspicious_domain"]:
        result["message"] = "No obvious suspicious domain keyword found."

    # DNS and MX validation
    # Use Google's DNS server and set time limits for lookups.
    resolver = dns.resolver.Resolver()
    resolver.nameservers = ["8.8.8.8"]
    resolver.timeout = 2
    resolver.lifetime = 4

    try:
        # Ask DNS which mail servers receive email for this domain.
        mx_records = resolver.resolve(domain, "MX")

        result["dns_exists"] = True
        result["dns_status"] = "DNS lookup successful"

        for record in mx_records:
            mail_server = str(record.exchange).rstrip(".")

            # Null MX means the domain does not accept email
            if mail_server:
                result["mail_servers"].append(mail_server)

        result["mx_exists"] = len(result["mail_servers"]) > 0

    # Record a different status for missing records, unknown domains, and lookup failures.
    except dns.resolver.NoAnswer:
        result["dns_status"] = "No MX records found"

    except dns.resolver.NXDOMAIN:
        result["dns_status"] = "Domain does not exist"

    except dns.exception.Timeout:
        result["dns_status"] = "DNS lookup timed out"

    except dns.resolver.NoNameservers:
        result["dns_status"] = "DNS servers unavailable"

    except dns.exception.DNSException:
        result["dns_status"] = "DNS lookup failed"

    # Check DNS existence independently of MX
    # Try an IPv4 address lookup if the MX check did not confirm the domain.
    if not result["dns_exists"]:
        try:
            resolver.resolve(domain, "A")
            result["dns_exists"] = True
        except dns.exception.DNSException:
            pass

    return result