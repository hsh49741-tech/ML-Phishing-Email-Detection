"use strict";

for (const toggle of document.querySelectorAll(".auth-password-toggle")) {
    const input = document.getElementById(toggle.getAttribute("aria-controls"));
    if (!input) continue;

    function updateToggle() {
        const hidden = input.type === "password";
        const action = hidden ? "auth.show" : "auth.hide";
        const field = pgLocale.t(toggle.dataset.passwordLabel).toLocaleLowerCase();
        toggle.textContent = pgLocale.t(action);
        toggle.setAttribute("aria-label", pgLocale.t(action + "_field", { field }));
    }

    updateToggle();
    document.addEventListener("pg-language-changed", updateToggle);
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
        input.type = input.type === "password" ? "text" : "password";
        updateToggle();
    });
}
