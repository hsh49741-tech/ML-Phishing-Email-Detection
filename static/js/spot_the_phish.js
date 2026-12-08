"use strict";

(() => {
    const game = document.getElementById("pgSpotGame");
    if (!game) return;

    // The earlier quiz remains hidden by the workspace until this game is ready.
    document.getElementById("pgQuizQuestions")?.closest(".pg-extra")?.remove();

    const { bind, msg, t, unbind } = pgLocale;
    const levels = [
        { id: "brand", from: "security@paypa1-alert.example", phish: true, hasLink: true },
        { id: "library", from: "library@university.example", phish: false, hasLink: false },
        { id: "prize", from: "prizes@winner-reward.example", phish: true, hasLink: true },
        { id: "meeting", from: "team@company.example", phish: false, hasLink: false },
        { id: "otp", from: "it-helpdesk@campus-login.example", phish: true, hasLink: true }
    ];

    const practice = document.getElementById("pgGamePractice");
    const subject = document.getElementById("pgGameSubject");
    const sender = document.getElementById("pgGameSender");
    const body = document.getElementById("pgGameBody");
    const linkLabel = document.getElementById("pgGameLinkLabel");
    const linkText = document.getElementById("pgGameLinkText");
    const feedback = document.getElementById("pgGameFeedback");
    const choiceButtons = [...document.querySelectorAll("#pgGameChoices button")];
    const next = document.getElementById("pgGameNext");
    const progress = document.getElementById("pgGameBar");
    const levelLabel = document.getElementById("pgGameLevel");
    const pointsLabel = document.getElementById("pgGamePoints");
    const streakLabel = document.getElementById("pgGameStreak");
    const xpLabel = document.getElementById("pgGameXP");
    const recap = document.getElementById("pgGameRecap");
    const recapTitle = document.getElementById("pgGameRecapTitle");
    const final = document.getElementById("pgGameFinal");
    const recapRounds = document.getElementById("pgGameRecapRounds");
    progress.max = levels.length;

    let level = 0;
    let correct = 0;
    let streak = 0;
    let bestStreak = 0;
    let answered = false;
    let finished = false;
    const answers = [];

    const choiceKey = choice => choice === "phish" ? "game.phishing" : "game.safe";
    const isCorrect = (choice, item) => (choice === "phish") === item.phish;

    function updateStats() {
        bind(xpLabel, "game.xp", { count: correct * 100 });
        bind(pointsLabel, "game.correct", { count: correct });
        bind(streakLabel, "game.streak", { count: streak });
        progress.value = level + Number(answered);
    }

    function showText(target, text, clue) {
        const start = clue ? text.indexOf(clue) : -1;
        if (start === -1) {
            target.textContent = text;
            return;
        }
        const mark = document.createElement("mark");
        mark.textContent = clue;
        target.replaceChildren(text.slice(0, start), mark, text.slice(start + clue.length));
    }

    function renderMessageText() {
        const item = levels[level];
        showText(sender, item.from, answered && item.id === "brand" ? "paypa1" : "");
        showText(body, t("game." + item.id + ".body"), answered ? t("game." + item.id + ".clue") : "");
    }

    function renderRound(moveFocus = false) {
        answered = false;
        finished = false;
        const item = levels[level];
        bind(levelLabel, "game.round", { number: level + 1, total: levels.length });
        updateStats();
        bind(subject, "game." + item.id + ".subject");
        bind(linkLabel, item.hasLink ? "game.link" : "game.no_link");
        if (item.hasLink) bind(linkText, "game." + item.id + ".link");
        else unbind(linkText, "");
        linkText.hidden = !item.hasLink;
        renderMessageText();
        feedback.replaceChildren();
        delete feedback.dataset.outcome;
        next.hidden = true;
        practice.hidden = false;
        choiceButtons.forEach(button => {
            button.disabled = false;
            button.setAttribute("aria-pressed", "false");
        });
        if (moveFocus) subject.focus();
    }

    choiceButtons.forEach(button => button.addEventListener("click", () => {
        if (answered || finished) return;
        answered = true;
        const item = levels[level];
        const choice = button.dataset.choice;
        const good = isCorrect(choice, item);
        answers.push(choice);
        if (good) {
            correct++;
            streak++;
            bestStreak = Math.max(bestStreak, streak);
        } else {
            streak = 0;
        }
        button.setAttribute("aria-pressed", "true");
        choiceButtons.forEach(control => { control.disabled = true; });
        renderMessageText();

        const headline = document.createElement("strong");
        const verdict = msg(item.phish ? "game.phishing" : "game.safe_this_round");
        headline.innerHTML = msg(good ? "game.correct_feedback" : "game.wrong_feedback") +
            " · " + verdict + (good ? " · " + msg("game.xp", { count: "+100" }) : "");
        const explanation = document.createElement("p");
        bind(explanation, "game." + item.id + ".why");
        feedback.dataset.outcome = good ? "correct" : "incorrect";
        feedback.replaceChildren(headline, explanation);
        updateStats();
        bind(next, level === levels.length - 1 ? "game.see_results" : "game.next");
        next.hidden = false;
        next.focus();
    }));

    function renderRecap() {
        document.dispatchEvent(new CustomEvent("pg-learning-score", { detail: correct * 100 }));
        bind(levelLabel, "game.complete");
        bind(final, "game.final", { xp: correct * 100, correct, total: levels.length, best: bestStreak });
        recapRounds.innerHTML = answers.map((choice, index) => {
            const item = levels[index];
            const good = isCorrect(choice, item);
            const answer = item.phish ? "phish" : "safe";
            return `<li class="pg-spot-recap-round" data-outcome="${good ? "correct" : "incorrect"}">
                <div class="pg-spot-round-heading">
                    <span class="pg-spot-round-number" aria-hidden="true" dir="ltr">${String(index + 1).padStart(2, "0")}</span>
                    <h4>${msg("game." + item.id + ".subject")}</h4>
                    <span class="pg-spot-round-outcome">${msg(good ? "game.correct_feedback" : "game.wrong_feedback")}</span>
                </div>
                <dl>
                    <div><dt>${msg("game.player_choice")}</dt><dd>${msg(choiceKey(choice))}</dd></div>
                    <div><dt>${msg("game.expected_choice")}</dt><dd>${msg(choiceKey(answer))}</dd></div>
                </dl>
                <details${good ? "" : " open"}>
                    <summary>${msg("game.explanation")}</summary>
                    <p>${msg("game." + item.id + ".why")}</p>
                </details>
            </li>`;
        }).join("");
        practice.hidden = true;
        feedback.replaceChildren();
        delete feedback.dataset.outcome;
        recap.hidden = false;
        bind(next, "game.restart");
        recapTitle.focus();
    }

    next.addEventListener("click", () => {
        if (finished) {
            level = 0;
            correct = 0;
            streak = 0;
            bestStreak = 0;
            answers.length = 0;
            recap.hidden = true;
            recapRounds.replaceChildren();
            unbind(final, "");
            renderRound(true);
            return;
        }
        if (!answered) return;
        if (level < levels.length - 1) {
            level++;
            renderRound(true);
            return;
        }
        finished = true;
        renderRecap();
    });

    document.addEventListener("pg-language-changed", () => {
        if (!finished) renderMessageText();
    });
    renderRound();
})();
