"use strict";

(() => {
    const report = document.getElementById("results");
    if (!report) return;
    const panels = new Map(Array.from(report.querySelectorAll("[data-report-view]"), panel => [
        panel.dataset.reportView, panel
    ]));
    const nav = report.querySelector(".pg-report-nav");
    const shortcuts = document.getElementById("pgReportShortcuts");
    const unavailable = document.getElementById("pgReportUnavailable");
    const defaultView = "overview";
    let run = null;
    let active = defaultView;

    function requestedView() {
        const name = location.hash.startsWith("#report-") ? location.hash.slice(8) : "";
        return panels.has(name) ? name : null;
    }

    function writeView(method, name) {
        // Browser history holds navigation state only. The report stays in the DOM/current page.
        history[method]({ pgReportRun: run }, "", "#report-" + name);
    }

    function selectView(name, moveFocus, animate = false) {
        report.classList.toggle("pg-report-entering", animate && name !== active);
        active = name;
        document.getElementById("pgWorkspace")?.classList.toggle("pg-report-mode", Boolean(run));
        for (const [view, panel] of panels) panel.hidden = view !== name;
        for (const link of nav.querySelectorAll("[data-report-view-link]")) {
            if (link.dataset.reportViewLink === name) link.setAttribute("aria-current", "page");
            else link.removeAttribute("aria-current");
        }
        if (moveFocus) {
            const heading = document.getElementById(panels.get(name).getAttribute("aria-labelledby"));
            heading.focus({ preventScroll: true });
            report.scrollIntoView({ block: "start", behavior: "instant" });
        }
    }

    function discardUnavailableView(moveFocus) {
        if (!requestedView()) return;
        history.replaceState(null, "", "#pgAnalyzer");
        unavailable.hidden = false;
        if (moveFocus) document.getElementById("sender").focus();
    }

    document.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 ||
            event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const link = event.target.closest?.("a[data-report-view-link]");
        if (!link) return;
        const name = link.dataset.reportViewLink;
        if (!run || !panels.has(name)) return;
        event.preventDefault();
        if (shortcuts.contains(link)) shortcuts.open = false;
        if (name !== active) writeView("pushState", name);
        selectView(name, true, true);
    });

    window.addEventListener("popstate", event => {
        const name = requestedView();
        if (!name) return;
        if (run && event.state?.pgReportRun === run) {
            selectView(name, true);
        } else {
            discardUnavailableView(true);
        }
    });

    window.pgReportViews = {
        present() {
            run = Array.from(crypto.getRandomValues(new Uint32Array(2))).join("-");
            unavailable.hidden = true;
            selectView(defaultView, false);
            writeView("replaceState", defaultView);
        },
        clear() {
            if (!run) return;
            run = null;
            selectView(defaultView, false);
            for (const id of ["pgReportSender", "pgReportSubject"]) {
                document.getElementById(id).textContent = "";
            }
            if (requestedView()) history.replaceState(null, "", "#pgAnalyzer");
        }
    };
    discardUnavailableView(false);
})();
