"use strict";

(() => {
    const sheet = document.getElementById("pgPrintSheet");
    const button = document.getElementById("pgDownloadPDF");
    if (!sheet || !button) return;
    const { t, msg, term, finding } = pgLocale;

    function escape(value) {
        return String(value ?? "").replace(/[&<>"']/g,
            char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
    }

    function fullReport() {
        const data = latestAnalysis;
        const score = Number(data.trust_score.trust_score);
        const { sender, subject } = latestAnalysisInput;
        const recommendations = Array.from(document.querySelectorAll("#pgRecommendationList .pg-recommendation"),
            item => item.textContent);
        const reasons = data.trust_score.reasons || [];
        const list = (items, render) => items.map(value => "<li>" + render(value) + "</li>").join("");
        const scoreClass = score < 50 ? "pg-print-high" : score < 70 ? "pg-print-medium" : "pg-print-low";
        const date = new Date().toLocaleString(document.documentElement.lang);
        return (
            "<h1>🛡 PhishGuard</h1><p>" + msg("pdf.subtitle") + "</p><hr>" +
            "<h2>" + msg("pdf.info") + "</h2>" +
            "<p><strong>" + msg("pdf.sender") + '</strong> <bdi dir="ltr">' + escape(sender) + "</bdi></p>" +
            "<p><strong>" + msg("pdf.subject") + '</strong> <bdi dir="auto">' + escape(subject) + "</bdi></p>" +
            "<p><strong>" + msg("pdf.date") + '</strong> <bdi dir="auto">' + escape(date) + "</bdi></p>" +
            "<h2>" + msg("workspace.assessment") + '</h2><div class="pg-print-box">' +
            '<div class="pg-print-score ' + scoreClass + '"><bdi dir="ltr">' + escape(score) + "/100</bdi></div>" +
            "<p><strong>" + msg("result.classification") + "</strong> " +
            term("classification", data.trust_score.classification) + "</p></div>" +
            "<h2>" + msg("pdf.model") + "</h2><p><strong>" + msg("result.prediction") + "</strong> " +
            term("prediction", data.ml_result?.prediction) + "</p><p><strong>" + msg("result.probability") +
            '</strong> <bdi dir="ltr">' +
            escape((Number(data.ml_result?.phishing_probability ?? 0) * 100).toFixed(1)) + "%</bdi></p>" +
            "<h2>" + msg("result.reasons") + "</h2><ul>" + list(reasons, finding) + "</ul>" +
            "<h2>" + msg("recommendations.title") + "</h2><ul>" + list(recommendations, escape) + "</ul>" +
            '<p class="pg-print-footer">' + msg("pdf.footer") + "</p>"
        );
    }

    function clear() {
        document.body.classList.remove("pg-printing-report");
        sheet.hidden = true;
        sheet.replaceChildren();
    }

    function prepare() {
        clear();
        if (!window.pgReportReveal.presented()) return;
        // Native browser printing uses the same gate and the same complete document.
        if (window.pgReportReveal.isRevealed()) sheet.innerHTML = fullReport();
        else sheet.textContent = t("pdf.reveal_first");
        sheet.hidden = false;
        document.body.classList.add("pg-printing-report");
    }

    button.addEventListener("click", () => {
        if (!window.pgReportReveal.isRevealed()) return;
        prepare();
        window.print();
    });
    window.addEventListener("beforeprint", prepare);
    window.addEventListener("afterprint", clear);
    document.addEventListener("pg-report-locked", clear);
})();
