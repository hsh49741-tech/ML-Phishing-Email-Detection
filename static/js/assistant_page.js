"use strict";

(() => {
    const panel = document.getElementById("assistant-workspace");
    if (!panel) return;
    const {bind, unbind, t} = pgLocale;
    const byId = key => document.getElementById(key);
    const threads = [];
    const form = byId("assistant-composer");
    const field = byId("assistant-message");
    const speech = byId("assistant-speak");
    const note = byId("assistant-note");
    const provider = byId("assistant-provider");
    const transcript = byId("assistant-transcript");
    let selected;

    function message(role, exact, key = null) { return {role, exact, key}; }
    function content(turn) { return turn.key ? t(turn.key) : turn.exact; }
    function render() {
        const list = byId("assistant-threads");
        list.replaceChildren(...threads.map((thread,index) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "btn";
            const first = thread.turns.find(turn => turn.role === "user");
            if (first) button.textContent = Array.from(content(first)).slice(0,60).join("");
            else bind(button,"completion.conversation",{count:index + 1});
            button.dir = "auto";
            button.setAttribute("aria-current",String(thread === selected));
            button.addEventListener("click",() => {
                selected = thread;
                render();
                field.focus();
            });
            return button;
        }));
        transcript.replaceChildren();
        const turns = selected?.turns.length ? selected.turns : [message("assistant","","chat.welcome")];
        for (const turn of turns) {
            const bubble = document.createElement("p");
            bubble.className = "assistant-turn";
            bubble.dir = "auto";
            bubble.dataset.role = turn.role;
            if (turn.key) bind(bubble,turn.key);
            else bubble.textContent = turn.exact;
            transcript.append(bubble);
        }
        if (selected?.pending) {
            const pending = document.createElement("p");
            bind(pending,"chat.pending");
            transcript.append(pending);
        }
        transcript.scrollTop = transcript.scrollHeight;
        form.querySelector("button").disabled = Boolean(selected?.pending);
        const answer = selected?.turns.some(turn => turn.role === "assistant");
        speech.disabled = !pgVoice.enabled() || !("speechSynthesis" in window) || !answer;
        byId("assistant-stop").disabled = !("speechSynthesis" in window);
    }

    function newConversation(focus = true) {
        if (threads.length >= 12) {
            bind(note,"completion.conversation_limit");
            return;
        }
        selected = {turns:[],pending:false};
        threads.push(selected);
        unbind(note,"");
        field.value = "";
        render();
        if (focus) field.focus();
    }

    function append(thread, turn) {
        thread.turns.push(turn);
        if (thread.turns.length > 60) thread.turns.shift();
    }

    byId("new-conversation").addEventListener("click",() => newConversation());
    byId("assistant-suggestions").addEventListener("click",event => {
        const topic = event.target.closest("[data-topic]")?.dataset.topic;
        if (!topic || selected.pending) return;
        append(selected,message("user","","reference.topic_" + topic));
        append(selected,message("assistant","","reference.guide_" + topic));
        render();
    });
    form.addEventListener("submit",async event => {
        event.preventDefault();
        const question = field.value.trim();
        const thread = selected;
        if (!question || thread.pending) return;
        const context = thread.turns.slice(-8).map(turn => ({role:turn.role,text:content(turn).slice(0,1400)}));
        const active = new AbortController();
        thread.request = active;
        thread.pending = true;
        field.value = "";
        append(thread,message("user",question));
        render();
        const timer = setTimeout(() => active.abort(),125000);
        try {
            const response = await fetch(panel.dataset.chat,{
                method:"POST",cache:"no-store",signal:active.signal,
                headers:{"Content-Type":"application/json"},body:JSON.stringify({message:question,thread:context})
            });
            const data = await response.json();
            if (thread.request !== active) return;
            if (!response.ok) throw new Error();
            if (data.reply_key === "chat.unavailable") {
                bind(provider,"completion.provider_offline");
                append(thread,message("assistant","","chat.unavailable"));
            } else {
                bind(provider,"completion.provider_online");
                append(thread,message("assistant",String(data.reply).slice(0,12000)));
            }
        } catch {
            if (thread.request === active) append(thread,message("assistant","","chat.failure"));
        } finally {
            clearTimeout(timer);
            if (thread.request === active) {
                thread.pending = false;
                thread.request = undefined;
                render();
            }
        }
    });
    speech.addEventListener("click",() => {
        const turn = selected.turns.findLast(item => item.role === "assistant");
        if (turn) pgVoice.speak(content(turn));
    });
    byId("assistant-stop").addEventListener("click",pgVoice.stop);
    document.addEventListener("pg-language-changed",render);
    let statusChecked = false;
    fetch(panel.dataset.provider,{cache:"no-store"}).then(response => response.json()).then(data => {
        if (!statusChecked) bind(provider,data.ready ? "completion.provider_online" : "completion.provider_offline");
    }).catch(() => { if (!statusChecked) bind(provider,"completion.provider_offline"); });
    form.addEventListener("submit",() => { statusChecked = true; });
    window.addEventListener("pagehide",() => {
        threads.forEach(thread => {
            thread.request?.abort();
            thread.request = undefined;
        });
        threads.length = 0;
        pgVoice.stop();
        newConversation(false);
    });
    newConversation(false);
})();
