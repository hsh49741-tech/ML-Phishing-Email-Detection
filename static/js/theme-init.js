/* SAFA_Solution theme initialization pattern, adapted for the Flask UI. */
(() => {
    const root = document.documentElement;
    const match = document.cookie.match(/(?:^|;\s*)pg_theme=(light|dark|system)(?:;|$)/);
    const preference = match ? match[1] : "system";
    root.dataset.themePref = preference;
    root.dataset.theme = preference === "system"
        ? (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark")
        : preference;
})();
