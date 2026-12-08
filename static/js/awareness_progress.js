(() => {
    "use strict";

    const prefix = "phishguard.learning.";
    const topics = ["sender", "links", "attachments", "requests"];
    const center = document.querySelector("[data-awareness-mode]");
    const key = prefix + (center?.dataset.awarenessMode || "member");
    let progress = {};

    try {
        progress = JSON.parse(sessionStorage.getItem(key)) || {};
    } catch {
        // Training remains available when browser storage is disabled.
    }
    const guides = new Set(Array.isArray(progress.guides) ? progress.guides.filter(topic => topics.includes(topic)) : []);
    let best = Number.isInteger(progress.best) ? progress.best : null;
    let checklist = Number.isInteger(progress.checklist) ? progress.checklist : null;

    function save() {
        try {
            sessionStorage.setItem(key, JSON.stringify({ guides: [...guides], best, checklist }));
        } catch {
            // Keep the current interaction usable without storage.
        }
    }

    document.addEventListener("pg-learning-checklist", event => {
        checklist = event.detail;
        save();
    });

    document.addEventListener("pg-learning-score", event => {
        if (best === null || event.detail > best) {
            best = event.detail;
            save();
        }
    });

    if (center) {
        const buttons = center.querySelectorAll("[data-awareness-guide]");
        function render() {
            center.querySelector('[data-awareness-value="guides"]').textContent = guides.size + " / " + topics.length;
            center.querySelector('[data-awareness-value="best"]').textContent = best === null ? "—" : String(best) + " XP";
            center.querySelector('[data-awareness-value="checklist"]').textContent = checklist === null ? "—" : String(checklist) + " / 5";
            buttons.forEach(button => {
                const read = guides.has(button.dataset.awarenessGuide);
                button.setAttribute("aria-pressed", String(read));
            });
        }
        buttons.forEach(button => button.addEventListener("click", () => {
            const topic = button.dataset.awarenessGuide;
            if (guides.has(topic)) guides.delete(topic);
            else guides.add(topic);
            save();
            render();
        }));
        window.addEventListener("pageshow", event => {
            if (event.persisted) window.location.reload();
        });
        render();
    }
})();
