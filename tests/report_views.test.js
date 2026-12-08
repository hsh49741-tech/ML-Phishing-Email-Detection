"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/report_views.js"), "utf8");
const names = ["overview", "email-evidence", "domain-urls", "recommendations"];

function workspace(initialHash = "") {
    const documentEvents = {};
    const windowEvents = {};
    const historyWrites = [];
    const location = { hash: initialHash };
    const panels = names.map(name => ({
        hidden: name !== "overview",
        dataset: { reportView: name },
        getAttribute: () => name
    }));
    const links = names.map(name => ({
        dataset: { reportViewLink: name },
        setAttribute() { this.current = true; },
        removeAttribute() { this.current = false; }
    }));
    const shortcuts = { contains: link => Boolean(link.shortcut), open: true };
    const notice = { hidden: true };
    const identity = { pgReportSender: { textContent: "" }, pgReportSubject: { textContent: "" } };
    let focus;
    let entering = false;
    let reportMode = false;
    const main = { classList: { toggle: (name, value) => {
        assert.equal(name, "pg-report-mode");
        reportMode = value;
    } } };
    const report = {
        classList: { toggle: (_, value) => { entering = value; } },
        querySelectorAll: () => panels,
        querySelector: () => ({ querySelectorAll: () => links }),
        scrollIntoView() {}
    };
    const document = {
        getElementById: id => ({
            results: report, pgWorkspace: main, pgReportShortcuts: shortcuts, pgReportUnavailable: notice, ...identity
        }[id] || { focus: () => { focus = id; } }),
        addEventListener: (event, listener) => { documentEvents[event] = listener; }
    };
    const window = { addEventListener: (event, listener) => { windowEvents[event] = listener; } };
    const history = Object.fromEntries(["replaceState", "pushState"].map(method => [
        method, (state, _, hash) => {
            location.hash = hash;
            historyWrites.push({ state, hash, method });
        }
    ]));
    let runNumber = 0;
    vm.runInNewContext(source, {
        document, window, history, location,
        crypto: { getRandomValues: () => [0, ++runNumber] }
    });
    return {
        api: window.pgReportViews,
        notice, identity, shortcuts, historyWrites, location,
        view: () => panels.filter(panel => !panel.hidden).map(panel => panel.dataset.reportView),
        current: () => links.filter(link => link.current).map(link => link.dataset.reportViewLink),
        focused: () => focus,
        entering: () => entering,
        reportMode: () => reportMode,
        click(name, options = {}) {
            let prevented = false;
            const link = { dataset: { reportViewLink: name }, shortcut: options.shortcut };
            documentEvents.click({
                button: 0,
                target: { closest: () => link },
                preventDefault: () => { prevented = true; },
                ...options
            });
            return prevented;
        },
        pop(entry) {
            location.hash = entry.hash;
            windowEvents.popstate({ state: entry.state });
        }
    };
}

test("report links select one view, move focus, and write only navigation state", () => {
    const page = workspace();
    page.identity.pgReportSender.textContent = "sender@example.test";
    page.identity.pgReportSubject.textContent = "A confidential subject";
    page.api.present();
    assert.equal(page.reportMode(), true);
    assert.deepEqual(page.view(), ["overview"]);
    for (const name of names.slice(1)) {
        assert.equal(page.click(name, { shortcut: true }), true);
        assert.deepEqual(page.view(), [name]);
        assert.deepEqual(page.current(), [name]);
        assert.equal(page.focused(), name);
    }
    assert.equal(page.shortcuts.open, false);
    assert.equal(page.identity.pgReportSubject.textContent, "A confidential subject");
    for (const entry of page.historyWrites) {
        assert.deepEqual(Object.keys(entry.state), ["pgReportRun"]);
        assert.ok(names.includes(entry.hash.slice(8)));
    }
});

test("Back and Forward select views within the same report without adding entries", () => {
    const page = workspace();
    page.api.present();
    page.click("email-evidence");
    page.click("domain-urls");
    const entries = [...page.historyWrites];
    assert.equal(page.entering(), true);
    page.pop(entries[1]);
    assert.deepEqual(page.view(), ["email-evidence"]);
    assert.equal(page.entering(), false);
    page.pop(entries[2]);
    assert.deepEqual(page.view(), ["domain-urls"]);
    assert.equal(page.entering(), false);
    assert.equal(page.historyWrites.length, entries.length);
});

test("clearing invalidates previous report entries and a new analysis opens Overview", () => {
    const page = workspace();
    page.api.present();
    page.click("recommendations");
    const oldEntry = page.historyWrites.at(-1);
    page.identity.pgReportSender.textContent = "sender@example.test";
    page.api.clear();
    assert.equal(page.reportMode(), false);
    assert.equal(page.identity.pgReportSender.textContent, "");
    assert.equal(page.location.hash, "#pgAnalyzer");
    page.api.present();
    assert.deepEqual(page.view(), ["overview"]);
    page.pop(oldEntry);
    assert.deepEqual(page.view(), ["overview"]);
    assert.equal(page.location.hash, "#pgAnalyzer");
    assert.equal(page.notice.hidden, false);
});

test("fresh report links fall back to Analyze and modified clicks remain native", () => {
    const page = workspace("#report-domain-urls");
    assert.equal(page.notice.hidden, false);
    assert.equal(page.location.hash, "#pgAnalyzer");
    page.api.present();
    assert.equal(page.notice.hidden, true);
    assert.equal(page.click("domain-urls", { ctrlKey: true }), false);
    assert.equal(page.click("unknown"), false);
    assert.deepEqual(page.view(), ["overview"]);
});
