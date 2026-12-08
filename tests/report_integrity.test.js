"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function setup(reduced = true) {
    function element(id) {
        const attributes = {};
        const listeners = {};
        const properties = {};
        let text = "";
        let html = "";
        return {
            id, attributes, listeners, properties, hidden: false, disabled: false, open: false,
            classList: new Set(),
            get textContent() { return text || html; },
            set textContent(value) { text = value; html = ""; },
            get innerHTML() { return html; },
            set innerHTML(value) { html = value; text = ""; },
            replaceChildren() { this.textContent = ""; },
            addEventListener(name, handler) { listeners[name] = handler; },
            setAttribute(name, value) { attributes[name] = value; },
            removeAttribute(name) { delete attributes[name]; },
            style: {
                setProperty(name, value) { properties[name] = value; },
                removeProperty(name) { delete properties[name]; }
            }
        };
    }
    const nodes = Object.fromEntries([
        "results", "scoreRing", "pgAnimateScoreButton", "scoreNumber", "pgScoreReadout", "pgModelDetails",
        "pgModelLocked", "mlResult", "pgDownloadPDF", "pgPrintAvailability", "pgSolarAssessment", "pgPrintSheet"
    ].map(id => [id, element(id)]));
    const body = element("body");
    let display = "block";
    let printCount = 0;
    let nextFrame = 0;
    const frames = new Map();
    const events = {};
    const document = {
        body, documentElement: { lang: "en" },
        getElementById: id => nodes[id],
        querySelectorAll: () => [{ textContent: "Advice one" }, { textContent: "Advice two" }],
        addEventListener: (name, callback) => { events[name] = callback; },
        dispatchEvent: event => { events[event.type]?.(event); }
    };
    const window = {
        addEventListener: document.addEventListener,
        print: () => { printCount++; }
    };
    const removeClass = element => { element.classList.remove = element.classList.delete; };
    removeClass(body);
    removeClass(nodes.results);
    const context = vm.createContext({
        window, document, getComputedStyle: () => ({ display }),
        latestAnalysis: {
            ml_result: { prediction: "Phishing", phishing_probability: .731 },
            trust_score: { trust_score: 40, classification: "Potential Phishing", reasons: ["A finding"] }
        },
        latestAnalysisInput: { sender: "notice@example.test", subject: "<strong>Original</strong>" },
        Event: class { constructor(type) { this.type = type; } },
        pgMotion: { reduced: () => reduced },
        performance: { now: () => 0 },
        requestAnimationFrame: callback => { frames.set(++nextFrame, callback); return nextFrame; },
        cancelAnimationFrame: id => { frames.delete(id); },
        pgLocale: {
            attribute: (node, key, value) => node.setAttribute(key, value),
            bind: (node, key, values) => { node.textContent = key + (values?.score ?? ""); },
            unbind: (node, text) => { node.textContent = text; },
            t: key => key, msg: key => key, term: (_, value) => value, finding: value => value
        }
    });
    for (const script of ["report_reveal.js", "report_print.js"]) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, "../static/js", script), "utf8"), context);
    }
    return {
        nodes, window, events, context, frames, setDisplay: value => { display = value; },
        displayPrintCount: () => printCount,
        click: (id, isTrusted = true) => nodes[id].listeners.click({ isTrusted })
    };
}

test("locked or unpresented reports cannot reveal scores or produce a score-bearing print", () => {
    const app = setup();
    const { nodes, click, window, events } = app;
    click("pgAnimateScoreButton", false);
    click("scoreRing", false);
    nodes.pgSolarAssessment.open = true;
    click("pgAnimateScoreButton");
    assert.equal(window.pgReportReveal.isRevealed(), false);
    assert.equal(nodes.mlResult.innerHTML, "");
    assert.equal(nodes.scoreNumber.textContent, "—");
    assert.equal(nodes.pgDownloadPDF.disabled, true);
    nodes.pgSolarAssessment.open = false;
    app.setDisplay("none");
    click("pgAnimateScoreButton");
    assert.equal(window.pgReportReveal.isRevealed(), false);
    app.setDisplay("block");
    click("pgDownloadPDF");
    assert.equal(app.displayPrintCount(), 0);
    events.beforeprint();
    assert.equal(nodes.pgPrintSheet.textContent, "pdf.reveal_first");
    events.afterprint();
    assert.equal(nodes.pgPrintSheet.textContent, "");
});

test("manual keyboard Reveal shows exact values and enables complete printing", () => {
    const app = setup();
    const { nodes, click, events } = app;
    nodes.scoreRing.listeners.keydown({ key: "Enter", isTrusted: true, preventDefault() {} });
    assert.equal(nodes.scoreNumber.textContent, "40/100");
    assert.match(nodes.mlResult.innerHTML, /73\.1%/);
    assert.equal(nodes.pgScoreReadout.textContent, "score.readout40");
    assert.equal(nodes.pgDownloadPDF.disabled, false);
    assert.equal(nodes.pgPrintAvailability.hidden, true);
    events.beforeprint();
    const report = nodes.pgPrintSheet.innerHTML;
    for (const value of ["40/100", "73.1%", "A finding", "Advice one", "Advice two", "&lt;strong&gt;Original&lt;/strong&gt;"]) {
        assert.ok(report.includes(value));
    }
    events.afterprint();
    click("pgDownloadPDF");
    assert.equal(app.displayPrintCount(), 1);
    assert.ok(nodes.pgPrintSheet.innerHTML.includes("Advice two"));
});

test("new analysis clears reveal and print data and cancels manual Replay in progress", () => {
    const app = setup(false);
    const { nodes, click, window, events, frames, context } = app;
    click("pgAnimateScoreButton");
    assert.equal(nodes.pgAnimateScoreButton.attributes["aria-disabled"], "true");
    assert.equal(nodes.pgAnimateScoreButton.disabled, false);
    click("scoreRing");
    assert.equal(frames.size, 1);
    const [lastFrame, finish] = frames.entries().next().value;
    frames.delete(lastFrame);
    finish(2200);
    assert.equal(nodes.pgAnimateScoreButton.textContent, "score.replay");
    assert.equal(Object.hasOwn(nodes.pgAnimateScoreButton.attributes, "aria-disabled"), false);
    click("pgAnimateScoreButton");
    assert.equal(frames.size, 1);
    events.beforeprint();
    assert.ok(nodes.pgPrintSheet.innerHTML.includes("40/100"));
    window.pgReportReveal.lock();
    context.latestAnalysis = { ...context.latestAnalysis };
    assert.equal(frames.size, 0);
    assert.equal(window.pgReportReveal.isRevealed(), false);
    assert.equal(nodes.pgPrintSheet.textContent, "");
    assert.equal(nodes.mlResult.innerHTML, "");
    assert.equal(nodes.pgDownloadPDF.disabled, true);
});
