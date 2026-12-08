(() => {
    const publicHome = document.querySelector('[data-pg-home]');
    const learningDestination = { '#pgChecklist': '/learn/checklist', '#pgSpotGame': '/learn/spot-the-phish' }[location.hash];
    if (learningDestination && (location.pathname === '/workspace/analyzer' || (publicHome && location.pathname === '/'))) {
        location.replace(learningDestination);
        return;
    }
    const legacyAnchor = /^#(?:pgAnalyzer|pgChecklist|pgSpotGame|report-(?:overview|email-evidence|domain-urls|recommendations))$/;
    if (publicHome && location.pathname === '/' && legacyAnchor.test(location.hash)) {
        location.replace('/workspace/analyzer' + location.hash);
        return;
    }
    const accountMenu = document.querySelector('.pg-header-account');
    if (accountMenu) {
        document.addEventListener('pointerdown', event => {
            if (!accountMenu.contains(event.target)) accountMenu.open = false;
        });
        accountMenu.addEventListener('keydown', event => {
            if (event.key !== 'Escape' || !accountMenu.open) return;
            event.preventDefault();
            accountMenu.open = false;
            accountMenu.querySelector('summary').focus();
        });
    }
    const rail = document.getElementById("pgAppRail");
    if (!rail) return;
    const open = document.querySelector(".pg-open-rail");
    const close = rail.querySelector(".pg-close-rail");
    const header = rail.closest(".pg-site-header");
    const inner = rail.parentElement;
    const brand = open.parentElement;
    const actions = inner.querySelector(".pg-header-actions");
    let returnFocus = false;

    function fitsInline() {
        const style = getComputedStyle(inner);
        const available = inner.clientWidth - parseFloat(style.paddingInlineStart) - parseFloat(style.paddingInlineEnd);
        return brand.getBoundingClientRect().width + rail.getBoundingClientRect().width +
            actions.getBoundingClientRect().width + 2 * parseFloat(style.columnGap) <= available;
    }

    function updateHeader() {
        header.dataset.navMeasuring = "";
        delete header.dataset.navCompact;
        let fits = fitsInline();
        if (!fits) {
            header.dataset.navCompact = "";
            fits = fitsInline();
        }
        delete header.dataset.navMeasuring;

        const layout = fits ? "desktop" : "drawer";
        if (header.dataset.navLayout !== layout) {
            header.dataset.navLayout = layout;
            close.hidden = open.hidden = fits;
            open.setAttribute("aria-expanded", "false");
            if (fits) {
                if (rail.matches(":modal")) rail.close();
                if (!rail.open) rail.show();
            } else if (rail.open) {
                rail.close();
            }
        }
        document.documentElement.style.setProperty(
            "--pg-header-clearance", Math.ceil(header.getBoundingClientRect().height) + "px"
        );
    }

    open.addEventListener("click", () => {
        if (header.dataset.navLayout !== "drawer" || rail.open) return;
        returnFocus = true;
        rail.showModal();
        open.setAttribute("aria-expanded", "true");
        close.focus();
    });
    close.addEventListener("click", () => rail.close());
    rail.addEventListener("close", () => {
        open.setAttribute("aria-expanded", "false");
        if (returnFocus && !open.hidden) open.focus({ preventScroll: true });
        returnFocus = false;
    });
    rail.addEventListener("click", event => {
        if (!rail.matches(":modal")) return;
        const link = event.target.closest("a, button[data-rail-action]");
        const ordinary = event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey;
        if (link && ordinary) {
            returnFocus = false;
            rail.close();
        } else if (event.target === rail) {
            const bounds = rail.getBoundingClientRect();
            if (event.clientX < bounds.left || event.clientX > bounds.right ||
                event.clientY < bounds.top || event.clientY > bounds.bottom) rail.close();
        }
    }, true);
    if ("ResizeObserver" in window) new ResizeObserver(updateHeader).observe(inner);
    window.addEventListener("resize", updateHeader);
    document.addEventListener("pg-language-changed", updateHeader);
    document.fonts?.ready.then(updateHeader);
    updateHeader();

    if (new URLSearchParams(location.search).get("assistant") === "open" && typeof window.toggleAIChat === "function") {
        const launcher = document.querySelector('[data-rail-action][aria-controls="aiChatBox"]');
        if (launcher && document.getElementById("aiChatBox")?.hidden) window.toggleAIChat(launcher);
    }
})();
