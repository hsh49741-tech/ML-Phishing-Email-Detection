"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const script = fs.readFileSync(path.join(root, "static/js/cyber_buddy.js"), "utf8");
const { messages } = JSON.parse(fs.readFileSync(path.join(root, "translations.json"), "utf8"));

function chatFixture(language, classification, locked, guest = false) {
    const messagesLog = [];
    const requests = [];
    let selectTopic;
    const chatBox = { hidden: true, addEventListener: (_, handler) => { selectTopic = handler; } };
    const report = { classList: { contains: () => locked } };
    const questionLabel = {};
    const input = { value: "An unsent draft", addEventListener() {} };
    const nodes = {
        aiChatBox: chatBox,
        aiChatInput: guest ? null : input,
        aiChatMessages: { appendChild: node => messagesLog.push(node) },
        aiSendButton: { disabled: false },
        results: report
    };
    const callbacks = {};
    const document = {
        getElementById: id => nodes[id],
        querySelector: selector => selector === "[data-chat-question]" ? questionLabel : null,
        addEventListener: (event, callback) => { callbacks[event] = callback; },
        createElement: () => ({ classList: { remove() {} } })
    };
    const pgLocale = {
        t: key => messages[key][language],
        bind: (node, key) => { node.textContent = messages[key][language]; },
        unbind: (node, value) => { node.textContent = value; }
    };
    const latestAnalysis = {
        ml_result: { prediction: "Potential Phishing", phishing_probability: 0.8 },
        trust_score: { trust_score: 40, classification, reasons: ["Example finding"] },
        content: { suspicious_phrases_found: ["verify your account"] },
        urls: [{ uses_https: false }]
    };

    const window = {};
    const fetch = async (url, options) => {
        requests.push({ url, payload: JSON.parse(options.body) });
        return { ok: true, json: async () => ({ reply: "Synthetic reply" }) };
    };
    class TestObserver { observe() {} }
    vm.runInNewContext(script, {
        document, pgLocale, window, latestAnalysis, fetch, MutationObserver: TestObserver
    });
    callbacks["pg-analysis-rendered"]();
    return { window, messagesLog, requests, questionLabel, input, selectTopic };
}

test("locked reports keep contextual questions neutral and omit protected findings", async () => {
    for (const language of ["en", "ar"]) {
        const fixture = chatFixture(language, "Potential Phishing", true);
        await fixture.window.askWhyDangerous();
        const question = messages["chat.quick"][language];
        assert.equal(fixture.questionLabel.textContent, question);
        assert.equal(fixture.messagesLog[0].textContent, question);
        assert.equal(fixture.input.value, "An unsent draft");
        assert.equal(fixture.requests.length, 1);
        assert.equal(fixture.requests[0].url, "/chat");
        const { payload } = fixture.requests[0];
        assert.equal(payload.message, question);
        assert.equal(payload.explain_report, true);
        assert.deepEqual(Object.keys(payload.analysis).sort(), ["suspicious_phrases", "url_checks"]);
    }
});

test("revealed reports use a natural question matched to the classification", async () => {
    const cases = [
        ["Likely Legitimate", "chat.quick_legitimate"],
        ["Suspicious - Review Required", "chat.quick_review"],
        ["Potential Phishing", "chat.quick_phishing"],
        ["Unknown", "chat.quick"]
    ];
    for (const language of ["en", "ar"]) {
        for (const [classification, key] of cases) {
            const fixture = chatFixture(language, classification, false);
            await fixture.window.askWhyDangerous();
            const question = messages[key][language];
            assert.equal(fixture.questionLabel.textContent, question);
            assert.equal(fixture.messagesLog[0].textContent, question);
            assert.equal(fixture.requests[0].payload.message, question);
            assert.equal(fixture.requests[0].payload.analysis.classification, classification);
        }
    }
});

test("guest topics provide localized guidance without making an assistant request", async () => {
    for (const language of ["en", "ar"]) {
        const fixture = chatFixture(language, null, true, true);
        fixture.selectTopic({ target: { closest: () => ({ dataset: { buddyTopic: "links" } }) } });
        assert.equal(fixture.messagesLog[0].textContent, messages["reference.topic_links"][language]);
        assert.equal(fixture.messagesLog[1].textContent, messages["reference.guide_links"][language]);
        await fixture.window.sendAIMessage();
        assert.equal(fixture.requests.length, 0);
    }
});
