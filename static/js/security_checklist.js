(() => {
    "use strict";
    const checkContainer = document.getElementById("pgSafetyChecks");
    if (!checkContainer) return;
    const { bind } = pgLocale;
    const checklistProgress = document.getElementById("pgChecklistProgress");
    const checklistCompletion = document.getElementById("pgChecklistCompletion");
    const checklistSegments = document.querySelectorAll("#pgChecklistSegments > span");
    let reviewedCount = 0;

    function updateChecklist() {
        const reviewed = checkContainer.querySelectorAll("input:checked").length;
        if (reviewed === reviewedCount) return;
        reviewedCount = reviewed;
        bind(checklistProgress, "checklist.progress", {
            count: reviewed, total: checklistSegments.length
        });
        checklistSegments.forEach((segment, index) => {
            segment.toggleAttribute("data-reviewed", index < reviewed);
        });
        checklistCompletion.hidden = reviewed !== checklistSegments.length;
        document.dispatchEvent(new CustomEvent("pg-learning-checklist", { detail: reviewed }));
    }

    checkContainer.addEventListener("change", updateChecklist);
    window.addEventListener("pageshow", updateChecklist);
})();
