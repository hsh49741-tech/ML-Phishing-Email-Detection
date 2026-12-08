"use strict";

(() => {
    const shell = document.getElementById("pgWorkspaceShell");
    if (!shell) return;

    const rail = document.getElementById("pgWorkspaceSidebar");
    const open = shell.querySelector("[data-open-sidebar]");
    const close = rail.querySelector("[data-close-sidebar]");
    const collapse = shell.querySelector("[data-collapse-sidebar]");
    const narrow = matchMedia("(max-width: 1024px)");
    let returnFocus = false;

    function syncCollapseLabel() {
        const collapsed = shell.classList.contains("is-collapsed");
        const label = pgLocale.t(collapsed ? "shell.expand" : "shell.collapse");
        collapse.setAttribute("aria-expanded", String(!collapsed));
        collapse.setAttribute("aria-label", label);
        collapse.title = label;
    }

    function syncViewport() {
        if (rail.matches(":modal")) rail.close();
        if (narrow.matches && rail.open) rail.close();
        if (!narrow.matches && !rail.open) rail.show();
        if (narrow.matches) rail.removeAttribute("role");
        else rail.setAttribute("role", "presentation");
        open.setAttribute("aria-expanded", "false");
    }

    collapse.addEventListener("click", () => {
        const collapsed = shell.classList.toggle("is-collapsed");
        syncCollapseLabel();
        document.cookie = "pg_sidebar=" + (collapsed ? "collapsed" : "expanded") +
            "; Path=/; Max-Age=31536000; SameSite=Lax" + (location.protocol === "https:" ? "; Secure" : "");
    });
    open.addEventListener("click", () => {
        if (!narrow.matches || rail.open) return;
        returnFocus = true;
        rail.showModal();
        open.setAttribute("aria-expanded", "true");
        close.focus();
    });
    close.addEventListener("click", () => rail.close());
    rail.addEventListener("close", () => {
        open.setAttribute("aria-expanded", "false");
        if (narrow.matches && returnFocus) open.focus({ preventScroll: true });
        returnFocus = false;
    });
    rail.addEventListener("click", event => {
        const assistant = event.target.closest("[data-rail-action]");
        if (assistant) {
            if (rail.matches(":modal")) {
                returnFocus = false;
                rail.close();
                window.toggleAIChat?.(open);
            } else window.toggleAIChat?.(assistant);
        } else if (event.target.closest("[data-workspace-target]") && rail.matches(":modal") &&
                   event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
            returnFocus = false;
            rail.close();
        } else if (event.target === rail && rail.matches(":modal")) {
            const bounds = rail.getBoundingClientRect();
            if (event.clientX < bounds.left || event.clientX > bounds.right ||
                event.clientY < bounds.top || event.clientY > bounds.bottom) rail.close();
        }
    }, true);
    narrow.addEventListener("change", syncViewport);
    document.addEventListener("pg-language-changed", syncCollapseLabel);
    syncViewport();
    syncCollapseLabel();
    if (new URLSearchParams(location.search).get("assistant") === "open") {
        const launcher = document.querySelector(".pg-cyber-launcher");
        if (launcher && document.getElementById("aiChatBox")?.hidden) window.toggleAIChat?.(launcher);
    }
})();
