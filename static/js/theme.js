/* SAFA_Solution appearance behavior adapted to Flask's localization and layouts. */
(() => {
    const root = document.documentElement;
    const media = window.matchMedia("(prefers-color-scheme: light)");
    const choices = ["light", "dark", "system"];

    function apply(value, remember = false) {
        if (!choices.includes(value)) return;
        root.dataset.themePref = value;
        root.dataset.theme = value === "system" ? (media.matches ? "light" : "dark") : value;
        if (remember) {
            document.cookie = "pg_theme=" + value + "; Path=/; Max-Age=31536000; SameSite=Lax" +
                (location.protocol === "https:" ? "; Secure" : "");
        }
        for (const button of document.querySelectorAll("button[data-theme-choice]")) {
            button.setAttribute("aria-pressed", String(button.dataset.themeChoice === value));
        }
    }

    apply(root.dataset.themePref);
    media.addEventListener("change", () => {
        if (root.dataset.themePref === "system") apply("system");
    });
    document.addEventListener("click", event => {
        const button = event.target.closest("button[data-theme-choice]");
        if (button) {
            apply(button.dataset.themeChoice, true);
            const menu = button.closest("details.pg-theme");
            if (menu) {
                menu.open = false;
                menu.querySelector("summary").focus();
            }
        } else {
            for (const menu of document.querySelectorAll("details.pg-theme[open]")) {
                if (!menu.contains(event.target)) menu.open = false;
            }
        }
    });
    document.addEventListener("keydown", event => {
        const menu = event.target.closest("details.pg-theme[open]");
        if (menu && event.key === "Escape") {
            event.stopPropagation();
            event.preventDefault();
            menu.open = false;
            menu.querySelector("summary").focus();
        }
    });
    window.addEventListener("pageshow", () => {
        const match = document.cookie.match(/(?:^|;\s*)pg_theme=(light|dark|system)(?:;|$)/);
        apply(match ? match[1] : "system");
    });
})();
