"use strict";

(() => {
    const report = document.getElementById("results");
    if (!report) return;
    const ring = document.getElementById("scoreRing");
    const button = document.getElementById("pgAnimateScoreButton");
    const number = document.getElementById("scoreNumber");
    const readout = document.getElementById("pgScoreReadout");
    const model = document.getElementById("pgModelDetails");
    const modelLocked = document.getElementById("pgModelLocked");
    const modelResult = document.getElementById("mlResult");
    const printButton = document.getElementById("pgDownloadPDF");
    const printHint = document.getElementById("pgPrintAvailability");
    const { attribute, bind, msg, term, unbind } = pgLocale;
    let revealedReport = null;
    let animation = null;

    function presented() {
        return Boolean(latestAnalysis?.trust_score && getComputedStyle(report).display !== "none" &&
            !document.getElementById("pgSolarAssessment").open);
    }

    function isRevealed() {
        return revealedReport !== null && latestAnalysis === revealedReport && presented();
    }

    function updatePrintAvailability(available) {
        printButton.disabled = !available;
        printHint.hidden = available;
        if (available) printButton.removeAttribute("aria-describedby");
        else printButton.setAttribute("aria-describedby", printHint.id);
    }

    function lock() {
        if (animation !== null) cancelAnimationFrame(animation);
        animation = null;
        revealedReport = null;
        report.classList.add("pg-score-locked");
        ring.style.setProperty("--score", "0%");
        ring.style.removeProperty("--ring-color");
        number.textContent = "—";
        unbind(readout, "");
        model.hidden = true;
        modelLocked.hidden = false;
        modelResult.replaceChildren();
        button.removeAttribute("aria-disabled");
        ring.removeAttribute("aria-disabled");
        bind(button, "score.reveal");
        attribute(ring, "aria-label", "score.reveal_aria");
        updatePrintAvailability(false);
        document.dispatchEvent(new Event("pg-report-locked"));
    }

    function activate(event) {
        // Both the score button and the dial require a native user activation.
        if (!event.isTrusted || animation !== null || !presented()) return;
        if (!isRevealed()) {
            revealedReport = latestAnalysis;
            const { prediction, phishing_probability: probability } = revealedReport.ml_result;
            modelResult.innerHTML = msg("result.prediction") + " <strong>" + term("prediction", prediction) +
                "</strong><br>" + msg("result.probability") + " <bdi dir=\"ltr\">" +
                (probability * 100).toFixed(1) + "%</bdi>";
            modelLocked.hidden = true;
            model.hidden = false;
            report.classList.remove("pg-score-locked");
            updatePrintAvailability(true);
        }

        const rawScore = Number(revealedReport.trust_score.trust_score);
        const score = Number.isFinite(rawScore) ? Math.max(0, Math.min(100, rawScore)) : 0;
        ring.style.setProperty("--ring-color", score < 50 ? "#ff6688" : score < 70 ? "#ffcf70" : "#65ffc2");
        attribute(ring, "aria-label", "score.replay_aria");
        const paint = value => {
            ring.style.setProperty("--score", value + "%");
            number.textContent = value + "/100";
        };
        function finish() {
            paint(score);
            animation = null;
            button.removeAttribute("aria-disabled");
            ring.removeAttribute("aria-disabled");
            bind(button, "score.replay");
            bind(readout, "score.readout", { score });
        }

        if (pgMotion.reduced()) {
            finish();
            return;
        }
        paint(0);
        button.setAttribute("aria-disabled", "true");
        ring.setAttribute("aria-disabled", "true");
        bind(button, "score.animating");
        unbind(readout, "");
        const start = performance.now();
        function step(now) {
            const progress = Math.min((now - start) / 2200, 1);
            if (progress === 1 || pgMotion.reduced()) {
                finish();
                return;
            }
            paint(Math.round(score * (1 - (1 - progress) ** 3)));
            animation = requestAnimationFrame(step);
        }
        animation = requestAnimationFrame(step);
    }

    button.addEventListener("click", activate);
    ring.addEventListener("click", activate);
    ring.addEventListener("keydown", event => {
        if ((event.key === "Enter" || event.key === " ") && !event.repeat) {
            event.preventDefault();
            activate(event);
        }
    });
    window.pgReportReveal = { lock, isRevealed, presented };
    lock();
})();
