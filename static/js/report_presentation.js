"use strict";

// Interpret existing report fields for display. The analyzer and scorer own all findings.
const pgReportPresentation = (() => {
    const dnsStatuses = {
        "DNS lookup successful": ["diagnostic.dns_success", "observed"],
        "No MX records found": ["report.no_mx_answer", "neutral"],
        "Domain does not exist": ["report.nxdomain", "neutral"],
        "DNS lookup timed out": ["diagnostic.dns_timeout", "unavailable"],
        "DNS servers unavailable": ["diagnostic.dns_unavailable", "unavailable"],
        "DNS lookup failed": ["diagnostic.dns_failed", "unavailable"],
        "Not checked": ["result.unchecked", "unavailable"]
    };

    function reservedExample(value) {
        return /(?:^|\.)example\.?$/i.test(value || "");
    }

    function domainStatus(domain) {
        const status = Object.hasOwn(dnsStatuses, domain.dns_status) ? dnsStatuses[domain.dns_status]
            : ["report.lookup_unavailable", "unavailable"];
        const [primary, tone] = status;
        const lookupAvailable = tone !== "unavailable";
        return {
            primary,
            tone,
            dns: domain.dns_exists === true ? "report.record_returned"
                : domain.dns_status === "Not checked" ? "result.unchecked" : "report.record_unconfirmed",
            mx: domain.mx_exists === true ? "report.mx_returned"
                : domain.dns_status === "Not checked" ? "result.unchecked"
                : domain.dns_status === "DNS lookup successful" ? "report.no_mx_target"
                : lookupAvailable ? "report.no_mx_confirmed" : "report.lookup_unavailable",
            mail: domain.dns_status === "Not checked" ? "result.unchecked"
                : lookupAvailable ? "result.none" : "report.lookup_unavailable",
            reserved: reservedExample(domain.domain)
        };
    }

    function linkSignals(urls) {
        const links = urls || [];
        return [
            ["report.link_ip_signal", links.some(url => url.has_ip_address)],
            ["report.link_mismatch_signal", links.some(url => url.domain_mismatch)],
            ["report.link_keyword_signal", links.some(url => url.suspicious_word)]
        ].filter(([, present]) => present).map(([key]) => key);
    }

    return { domainStatus, reservedExample, linkSignals };
})();
