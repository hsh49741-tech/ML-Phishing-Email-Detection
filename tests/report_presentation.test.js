"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/report_presentation.js"), "utf8");
const { domainStatus, reservedExample, linkSignals } = vm.runInNewContext(source + "\npgReportPresentation;");

test("NXDOMAIN is shown once and keeps secondary observations distinct", () => {
    const result = domainStatus({ domain: "university.example", dns_status: "Domain does not exist",
        dns_exists: false, mx_exists: false });
    assert.equal(result.reserved, true);
    assert.equal(result.primary, "report.nxdomain");
    assert.equal(result.tone, "neutral");
    assert.equal(result.dns, "report.record_unconfirmed");
    assert.equal(result.mx, "report.no_mx_confirmed");
    assert.equal(result.mail, "result.none");
});

test("no MX answer, successful lookup and unavailable outcomes remain distinct", () => {
    const cases = [
        ["No MX records found", "report.no_mx_answer"],
        ["DNS lookup successful", "diagnostic.dns_success"],
        ["DNS lookup timed out", "diagnostic.dns_timeout"],
        ["DNS servers unavailable", "diagnostic.dns_unavailable"],
        ["DNS lookup failed", "diagnostic.dns_failed"],
        ["Not checked", "result.unchecked"],
        ["Unrecognized result", "report.lookup_unavailable"]
    ];
    for (const [dns_status, primary] of cases) assert.equal(domainStatus({ dns_status }).primary, primary);
    const fallbackAnswer = domainStatus({ dns_status: "DNS lookup timed out", dns_exists: true, mx_exists: false });
    assert.equal(fallbackAnswer.dns, "report.record_returned");
    assert.equal(fallbackAnswer.mx, "report.lookup_unavailable");
    assert.equal(domainStatus({ dns_status: "DNS lookup successful", mx_exists: true }).mx, "report.mx_returned");
    assert.equal(domainStatus({ dns_status: "DNS lookup successful", mx_exists: false }).mx, "report.no_mx_target");
});

test("reserved examples are matched by hostname suffix", () => {
    assert.equal(reservedExample("sub.University.EXAMPLE."), true);
    assert.equal(reservedExample("university.example.com"), false);
    assert.equal(reservedExample("notexample"), false);
});

test("recommendation reasons correspond only to the existing URL flags", () => {
    assert.deepEqual([...linkSignals([{ uses_https: false }])], []);
    assert.deepEqual([...linkSignals([
        { has_ip_address: true }, { domain_mismatch: true, suspicious_word: true }, { suspicious_word: true }
    ])], ["report.link_ip_signal", "report.link_mismatch_signal", "report.link_keyword_signal"]);
});
