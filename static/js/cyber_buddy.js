(() => {
    "use strict";
    if (!document.getElementById("aiChatBox")) return;
    const { bind, t, unbind } = pgLocale;

    document.addEventListener("submit", event => {
        if (!event.target.matches('form[action="/logout"], form[action="/login"]')) return;
        try {
            sessionStorage.removeItem("phishguard.learning.member");
        } catch {
            // Storage can be unavailable, even when authentication works.
        }
    });
    function currentAnalysis() {
        return typeof latestAnalysis === "undefined" ? null : latestAnalysis;
    }
    function assessmentLocked() {
        return document.getElementById("results")?.classList.contains("pg-score-locked") ?? true;
    }

    let aiChatOpener = null;

    function setAIChatOpen(open, opener = document.activeElement) {
        const chatBox = document.getElementById("aiChatBox");
        if (open === !chatBox.hidden) return;

        if (open) aiChatOpener = opener;
        chatBox.hidden = !open;

        const launchers = document.querySelectorAll('[aria-controls="aiChatBox"]');
        launchers.forEach(launcher => launcher.setAttribute("aria-expanded", String(open)));

        if (open) {
            chatBox.querySelector(".cyber-buddy-close").focus();
        } else {
            const returnTarget = aiChatOpener?.getClientRects().length ? aiChatOpener
                : Array.from(launchers).find(launcher => launcher.getClientRects().length)
                  || document.querySelector(".pg-cyber-launcher, [data-open-sidebar]");
            returnTarget?.focus();
            aiChatOpener = null;
        }
    }

    function toggleAIChat(opener) {
        setAIChatOpen(document.getElementById("aiChatBox").hidden, opener);
    }

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !event.defaultPrevented &&
            !document.getElementById("aiChatBox").hidden) {
            event.preventDefault();
            setAIChatOpen(false);
        }
    });

    function addAIMessage(text, type) {
        const messages = document.getElementById("aiChatMessages");

        const message = document.createElement("div");
        message.className = "ai-message " + type;
        message.dir = "auto";
        message.textContent = text;

        messages.appendChild(message);
        messages.scrollTop = messages.scrollHeight;

        return message;
    }

    const quickQuestion = document.querySelector("[data-chat-question]");
    const report = document.getElementById("results");
    const questionByRisk = new Map([
        ["Likely Legitimate", "chat.quick_legitimate"],
        ["Suspicious - Review Required", "chat.quick_review"],
        ["Potential Phishing", "chat.quick_phishing"]
    ]);

    function questionKey(locked = assessmentLocked()) {
        return locked ? "chat.quick" :
            questionByRisk.get(currentAnalysis()?.trust_score?.classification) || "chat.quick";
    }

    if (quickQuestion && report) {
        const updateQuestion = () => bind(quickQuestion, questionKey());
        document.addEventListener("pg-analysis-rendered", updateQuestion);
        new MutationObserver(updateQuestion).observe(report, { attributeFilter: ["class"] });
    }

    async function sendAIMessage({ suggestedQuestion, omitLockedAssessment = false } = {}) {
        omitLockedAssessment ||= assessmentLocked();
        const latestAnalysis = currentAnalysis();
        const input = document.getElementById("aiChatInput");
        const sendButton = document.getElementById("aiSendButton");
        if (!input || !sendButton) return;
        const question = suggestedQuestion ? t(suggestedQuestion) : input.value.trim();

        if (!question || sendButton.disabled) {
            return;
        }

        addAIMessage(question, "ai-user");
        if (!suggestedQuestion) input.value = "";
        sendButton.disabled = true;

        const loadingMessage = addAIMessage("", "ai-bot pg-ai-pending");
        bind(loadingMessage, "chat.pending");

        try {
            const response = await fetch("/chat", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    message: question,
                    explain_report: Boolean(suggestedQuestion),
                    analysis: latestAnalysis ? {
                        ml_prediction: omitLockedAssessment ? undefined : latestAnalysis.ml_result?.prediction,
                        phishing_probability: omitLockedAssessment ? undefined : latestAnalysis.ml_result?.phishing_probability,
                        trust_score: omitLockedAssessment ? undefined : latestAnalysis.trust_score?.trust_score,
                        classification: omitLockedAssessment ? undefined : latestAnalysis.trust_score?.classification,
                        reasons: omitLockedAssessment ? undefined : latestAnalysis.trust_score?.reasons,
                        suspicious_phrases: latestAnalysis.content?.suspicious_phrases_found,
                        url_checks: (latestAnalysis.urls || []).map(url => ({
                            uses_https: url.uses_https,
                            has_ip_address: url.has_ip_address,
                            suspicious_word: url.suspicious_word,
                            domain_mismatch: url.domain_mismatch
                        }))
                    } : null
                })

            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || "AI request failed");
            }

            if (data.reply_key === "chat.unavailable") bind(loadingMessage, "chat.unavailable");
            else unbind(loadingMessage, data.reply);

        } catch (error) {
            bind(loadingMessage, "chat.failure");
            console.error(error);

        } finally {
            loadingMessage.classList.remove("pg-ai-pending");
            sendButton.disabled = false;
            if (!document.getElementById("aiChatBox").hidden) input.focus();
        }
    }

    document.getElementById("aiChatBox").addEventListener("click", event => {
        const choice = event.target.closest("[data-buddy-topic]");
        const topic = choice?.dataset.buddyTopic;
        if (!["sender", "links", "attachments", "requests"].includes(topic)) return;
        bind(addAIMessage("", "ai-user"), "reference.topic_" + topic);
        bind(addAIMessage("", "ai-bot"), "reference.guide_" + topic);
    });

    document.getElementById("aiChatInput")?.addEventListener(
        "keydown",
        function(event) {
            if (event.key === "Enter") {
                event.preventDefault();
                sendAIMessage();
            }
        }
    );

    function askWhyDangerous({ omitLockedAssessment = false } = {}) {
        if (!currentAnalysis()) {
            bind(addAIMessage("", "ai-bot"), "chat.no_report");
            return;
        }

        omitLockedAssessment ||= assessmentLocked();
        return sendAIMessage({
            suggestedQuestion: questionKey(omitLockedAssessment),
            omitLockedAssessment
        });
    }

    Object.assign(window, { setAIChatOpen, toggleAIChat, askWhyDangerous, sendAIMessage });
})();
