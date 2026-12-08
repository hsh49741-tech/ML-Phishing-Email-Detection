"use strict";

const pgVoice = (() => {
    const enabled = () => !/(?:^|;\s*)pg_voice=off(?:;|$)/.test(document.cookie);
    function stop() {
        window.speechSynthesis?.cancel();
    }
    function speak(text) {
        if (!enabled() || !window.speechSynthesis) return;
        stop();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = document.documentElement.lang === "ar" ? "ar" : "en-US";
        window.speechSynthesis.speak(utterance);
    }
    document.addEventListener("DOMContentLoaded", () => {
        const form = document.getElementById("voice-settings");
        if (!form) return;
        form.elements.namedItem("voice").value = enabled() ? "on" : "off";
        form.addEventListener("submit", event => {
            event.preventDefault();
            const off = form.elements.namedItem("voice").value === "off";
            document.cookie = "pg_voice=" + (off ? "off" : "on") +
                "; Path=/; Max-Age=31536000; SameSite=Lax" + (location.protocol === "https:" ? "; Secure" : "");
            if (off) stop();
            pgLocale.bind(document.getElementById("voice-settings-status"), "settings.saved");
        });
    });
    return {enabled, speak, stop};
})();
