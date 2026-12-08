"use strict";

(() => {
    const report = document.getElementById("savedReport");
    if (!report) return;
    const byId = id => document.getElementById(id);
    const { t, bind, unbind, attribute, termKey } = pgLocale;
    const dial = byId("savedDial");
    const revealButton = byId("savedReveal");
    const number = byId("savedNumber");
    const status = byId("savedStatus");
    const classification = byId("savedClassification");
    const prediction = byId("savedPrediction");
    const model = byId("savedModel");
    const probability = byId("savedProbability");
    const findings = byId("savedFindings");
    const advice = byId("savedAdvice");
    const printButton = byId("savedPrintButton");
    const printSheet = byId("savedPrint");
    const printAssessment = byId("savedPrintAssessment");
    const categories = new Map([
        ["Likely Legitimate", "legitimate"],
        ["Suspicious - Review Required", "review"],
        ["Potential Phishing", "phishing"],
    ]);
    let request = null;
    let assessment = null;
    let animation = null;

    const views = new Map([...report.querySelectorAll("[data-saved-view]")].map(panel => [
        panel.dataset.savedView, panel,
    ]));
    function navigate(moveFocus) {
        const requested = location.hash.startsWith("#report-") ? location.hash.slice(8) : "";
        const selected = views.has(requested) ? requested : "overview";
        for (const [name, panel] of views) panel.hidden = name !== selected;
        for (const link of report.querySelectorAll(".saved-views a")) {
            if (link.dataset.savedViewLink === selected) link.setAttribute("aria-current", "page");
            else link.removeAttribute("aria-current");
        }
        if (moveFocus) byId(views.get(selected).getAttribute("aria-labelledby")).focus();
    }
    window.addEventListener("hashchange", () => navigate(true));
    report.addEventListener("click", event => {
        const target = event.target.closest("a[data-saved-view-link]");
        if (target?.hash === location.hash && event.button === 0 &&
            !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
            navigate(true);
        }
    });
    navigate(false);

    function expired() {
        return Date.now() >= Number(report.dataset.expires) * 1000;
    }

    function setBusy(value) {
        for (const control of [dial, revealButton]) {
            if (value) control.setAttribute("aria-disabled", "true");
            else control.removeAttribute("aria-disabled");
        }
    }

    function clearPrint() {
        printSheet.hidden = true;
        printAssessment.replaceChildren();
        byId("savedPrintLocked").hidden = false;
    }

    function lock() {
        if (request) request.abort();
        request = null;
        if (animation !== null) cancelAnimationFrame(animation);
        animation = null;
        assessment = null;
        number.textContent = "—";
        delete dial.closest(".saved-assessment").dataset.category;
        unbind(status, "");
        unbind(classification, "");
        unbind(prediction, "");
        probability.textContent = "";
        findings.replaceChildren();
        advice.replaceChildren();
        model.hidden = classification.hidden = findings.hidden = advice.hidden = true;
        byId("savedFindingsLocked").hidden = byId("savedAdviceLocked").hidden = false;
        printButton.disabled = true;
        printButton.setAttribute("aria-describedby", "savedPrintHint");
        byId("savedPrintHint").hidden = false;
        bind(revealButton, "score.reveal");
        attribute(dial, "aria-label", "score.reveal_aria");
        setBusy(false);
        clearPrint();
    }

    function make(tag, text) {
        const element = document.createElement(tag);
        if (text !== undefined) element.textContent = text;
        return element;
    }

    const finding = record => t(record.key, { count: record.count });
    const term = (group, value) => t(termKey(group, value));
    const localized = copy => copy[document.documentElement.lang];
    const modelPercent = () => (assessment.probability * 100).toFixed(1) + "%";

    function renderAssessment() {
        classification.textContent = term("classification", assessment.classification);
        prediction.textContent = term("prediction", assessment.prediction);
        probability.textContent = modelPercent();
        findings.replaceChildren(...assessment.findings.map(item => make("li", finding(item))));
        advice.replaceChildren(...assessment.recommendations.map(item => {
            const details = make("details");
            details.open = item === assessment.recommendations[0];
            details.append(make("summary", localized(item.title)));
            if (item.id !== "alert") details.append(make("p", localized(item.advice)));
            details.append(make("p", localized(item.guidance)));
            if (item.context.length) {
                const list = make("ul");
                list.append(...item.context.map(copy => make("li", localized(copy))));
                details.append(list);
            }
            if (item.id === "address" || item.id === "suspicious_links") {
                const email = item.id === "address";
                const link = make("a", t(email ? "report.view_evidence" : "report.view_network"));
                link.dataset.savedViewLink = email ? "email-evidence" : "domain-urls";
                link.href = "#report-" + link.dataset.savedViewLink;
                details.append(link);
            }
            return details;
        }));
        model.hidden = classification.hidden = findings.hidden = advice.hidden = false;
        byId("savedFindingsLocked").hidden = byId("savedAdviceLocked").hidden = true;
        printButton.disabled = false;
        printButton.removeAttribute("aria-describedby");
        byId("savedPrintHint").hidden = true;
    }

    function animate() {
        function finish() {
            number.textContent = assessment.score + "/100";
            animation = null;
            bind(revealButton, "score.replay");
            bind(status, "score.readout", { score: assessment.score });
            setBusy(false);
        }
        if (pgMotion.reduced()) {
            finish();
            return;
        }
        setBusy(true);
        bind(revealButton, "score.animating");
        unbind(status, "");
        number.textContent = "0/100";
        const start = performance.now();
        function frame(now) {
            const progress = Math.min((now - start) / 2200, 1);
            if (progress === 1 || pgMotion.reduced()) {
                finish();
                return;
            }
            number.textContent = Math.round(assessment.score * (1 - (1 - progress) ** 3)) + "/100";
            animation = requestAnimationFrame(frame);
        }
        animation = requestAnimationFrame(frame);
    }

    async function activate(event) {
        if (!event.isTrusted || request || animation !== null) return;
        if (expired()) {
            lock();
            bind(status, "saved.unavailable");
            return;
        }
        if (assessment) {
            animate();
            return;
        }
        const controller = new AbortController();
        request = controller;
        const timeout = setTimeout(() => controller.abort(), 15000);
        setBusy(true);
        bind(status, "saved.revealing");
        try {
            const response = await fetch(report.dataset.revealUrl, {
                method: "POST",
                headers: { "X-CSRF-Token": report.dataset.csrf },
                cache: "no-store",
                signal: controller.signal,
            });
            if (!response.ok) {
                if (request === controller) {
                    bind(status, response.status === 404 ? "saved.unavailable" :
                        response.status === 401 || response.status === 403 ? "saved.session" :
                        "saved.reveal_failed");
                }
                return;
            }
            const data = await response.json();
            if (request !== controller) return;
            if (!categories.has(data.classification) || !Number.isInteger(data.score) ||
                data.score < 0 || data.score > 100 || !Number.isFinite(data.probability) ||
                !termKey("prediction", data.prediction)) throw new Error("Invalid saved assessment.");
            assessment = data;
            renderAssessment();
            dial.closest(".saved-assessment").dataset.category = categories.get(assessment.classification);
            attribute(dial, "aria-label", "score.replay_aria");
            animate();
        } catch {
            if (request === controller) {
                lock();
                bind(status, "saved.reveal_failed");
            }
        } finally {
            clearTimeout(timeout);
            if (request === controller) {
                request = null;
                if (animation === null) setBusy(false);
            }
        }
    }

    function preparePrint() {
        clearPrint();
        if (expired()) lock();
        if (assessment) {
            const score = make("bdi", assessment.score + "/100");
            score.dir = "ltr";
            const scoreLine = make("p", t("score.title") + " ");
            scoreLine.append(score);
            const reasons = make("ul");
            reasons.append(...assessment.findings.map(item => make("li", finding(item))));
            const recommendations = make("ul");
            recommendations.append(...assessment.recommendations.map(item => make("li", localized(item.advice))));
            printAssessment.append(
                scoreLine,
                make("p", t("result.classification") + " " + term("classification", assessment.classification)),
                make("h2", t("pdf.model")),
                make("p", t("result.prediction") + " " + term("prediction", assessment.prediction)),
                make("p", t("result.probability") + " " + modelPercent()),
                make("h2", t("report.findings")), reasons,
                make("h2", t("recommendations.title")), recommendations
            );
            byId("savedPrintLocked").hidden = true;
        }
        printSheet.hidden = false;
    }

    revealButton.addEventListener("click", activate);
    dial.addEventListener("click", activate);
    printButton.addEventListener("click", event => {
        if (!event.isTrusted || !assessment || expired()) return;
        preparePrint();
        window.print();
    });
    window.addEventListener("beforeprint", preparePrint);
    window.addEventListener("afterprint", clearPrint);
    window.addEventListener("pagehide", lock);
    window.addEventListener("pageshow", event => {
        if (event.persisted) lock();
    });
    document.addEventListener("pg-language-changed", () => {
        if (assessment) renderAssessment();
    });
})();
