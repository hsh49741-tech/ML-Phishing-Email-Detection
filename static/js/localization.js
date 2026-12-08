"use strict";

const pgMotion = (() => {
    const root = document.documentElement;
    const system = window.matchMedia("(prefers-reduced-motion: reduce)");
    const preference = root.dataset.motion || "system";

    function reduced() {
        return preference === "reduced" || (preference === "system" && system.matches);
    }

    function apply() {
        root.dataset.motionActive = reduced() ? "reduced" : "full";
    }

    apply();
    if (preference === "system") {
        system.addEventListener("change", () => {
            apply();
            document.dispatchEvent(new Event("pg-motion-changed"));
        });
    }
    return { reduced };
})();

const pgLocale = (() => {
    const { cookie: cookieName, settingsUrl, settingsCsrf } = document.currentScript.dataset;
    const { messages, terms } = pgTranslations;
    const root = document.documentElement;
    const attributes = ["aria-label", "placeholder", "title"];
    const marked = ["[data-i18n]", ...attributes.map(name => `[data-i18n-${name}]`)].join(",");
    const customErrors = new Set();
    let saveLanguageQueue = Promise.resolve();

    const t = (key, values = {}) => {
        if (!Object.hasOwn(messages, key)) {
            console.error("Missing PhishGuard translation", key);
            return key;
        }
        return messages[key][root.lang].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
    };

    const escape = value => String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[character]);

    function msg(key, values = {}) {
        return `<span data-i18n="${escape(key)}" data-i18n-values="${escape(JSON.stringify(values))}">${escape(t(key, values))}</span>`;
    }

    function bind(node, key, values = {}) {
        node.dataset.i18n = key;
        node.dataset.i18nValues = JSON.stringify(values);
        node.textContent = t(key, values);
    }

    function unbind(node, text) {
        delete node.dataset.i18n;
        delete node.dataset.i18nValues;
        node.textContent = text;
    }

    function attribute(node, name, key, values = {}) {
        node.setAttribute("data-i18n-" + name, key);
        node.setAttribute("data-i18n-" + name + "-values", JSON.stringify(values));
        node.setAttribute(name, t(key, values));
    }

    function refresh(node) {
        if (node.dataset.i18n) {
            node.textContent = t(node.dataset.i18n, JSON.parse(node.dataset.i18nValues || "{}"));
        }
        for (const name of attributes) {
            const key = node.getAttribute("data-i18n-" + name);
            if (key) attribute(node, name, key, JSON.parse(node.getAttribute("data-i18n-" + name + "-values") || "{}"));
        }
    }

    const termKey = (group, value) =>
        Object.hasOwn(terms[group], value) ? terms[group][value] : null;

    const term = (group, value) => {
        const key = termKey(group, value);
        return key ? msg(key) : escape(value);
    };

    function finding(value) {
        const count = /^The email contains (\d+) potentially suspicious phrase\(s\)\.$/.exec(value);
        return count ? msg("finding.phrase_count", { count: count[1] }) : term("finding", value);
    }

    function localizeValidity(input) {
        input.setCustomValidity("");
        const status = input.validity;
        const key = status.valueMissing ? "validation.required" :
            status.typeMismatch && input.type === "email" ? "validation.email" :
            status.tooShort ? "validation.min_length" :
            status.tooLong ? "validation.max_length" : null;
        if (key) {
            input.setCustomValidity(t(key, { min: input.minLength, max: input.maxLength }));
            customErrors.add(input);
        }
    }

    document.addEventListener("invalid", event => {
        if (event.target.validity) localizeValidity(event.target);
    }, true);
    document.addEventListener("input", event => {
        if (customErrors.delete(event.target)) event.target.setCustomValidity("");
    });
    document.addEventListener("reset", event => {
        for (const input of customErrors) {
            if (input.form === event.target) {
                input.setCustomValidity("");
                customErrors.delete(input);
            }
        }
    });

    function saveAccountLanguage(language) {
        if (!settingsUrl) return;
        const showFailure = key => {
            for (const status of document.querySelectorAll(".pg-language-status")) {
                if (key) bind(status, key);
                else unbind(status, "");
            }
        };
        showFailure(null);
        saveLanguageQueue = saveLanguageQueue.then(async () => {
            const response = await fetch(settingsUrl, {
                method: "POST",
                keepalive: true,
                headers: { Accept: "application/json" },
                body: new URLSearchParams({
                    action: "language", language, csrf_token: settingsCsrf
                })
            });
            if (!response.ok || response.redirected) throw new Error();
        }).catch(() => {
            if (root.lang === language) showFailure("settings.language_failed");
        });
    }

    document.addEventListener("click", event => {
        const button = event.target.closest("button[data-language]");
        if (!button || !["en", "ar"].includes(button.dataset.language)) return;
        const language = button.dataset.language;
        if (root.lang === language) return;

        root.lang = language;
        root.dir = language === "ar" ? "rtl" : "ltr";
        const secure = location.protocol === "https:" ? "; Secure" : "";
        document.cookie = `${cookieName}=${language}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
        saveAccountLanguage(language);
        document.querySelectorAll(marked).forEach(refresh);
        const { titleKey, titlePrefix = "", titleSuffix = "" } = document.body.dataset;
        if (titleKey) document.title = titlePrefix + t(titleKey) + titleSuffix;
        document.querySelectorAll("[data-language]").forEach(control => {
            control.setAttribute("aria-pressed", String(control.dataset.language === language));
        });
        const languageOption = document.querySelector('.account-choices input[name="language"][value="' + language + '"]');
        if (languageOption) languageOption.checked = true;
        for (const input of customErrors) input.setCustomValidity("");
        customErrors.clear();
        document.dispatchEvent(new Event("pg-language-changed"));
    });

    return { t, msg, bind, unbind, attribute, termKey, term, finding };
})();
