"use strict";

(() => {
    const choices = document.getElementById("pgEmailMethods");
    const panel = document.getElementById("pgUploadPanel");
    const form = document.getElementById("pgAnalysisForm");
    if (!choices || !panel || !form) return;

    const { bind, unbind } = pgLocale;
    const fields = {
        sender: document.getElementById("sender"),
        subject: document.getElementById("subject"),
        body: document.getElementById("body")
    };
    const labels = { sender: "analyzer.sender", subject: "analyzer.subject", body: "analyzer.body" };
    const uploadForm = document.getElementById("pgExtractEmail");
    const picker = document.getElementById("pgEmailFile");
    const fileAction = document.getElementById("pgFileAction");
    const fileName = document.getElementById("pgFileName");
    const reviewSource = document.getElementById("pgReviewSourceName");
    const retained = document.getElementById("pgUploadRetained");
    const hint = document.getElementById("pgUploadHint");
    const pasteHint = document.getElementById("pgScreenshotPaste");
    const bodyCount = document.getElementById("pgBodyCount");
    const example = document.getElementById("pgWorkshopExample");
    function countBody() {
        bind(bodyCount, "shell.characters", {
            count: Array.from(fields.body.value).length, limit: Number(bodyCount.dataset.limit)
        });
    }
    const status = document.getElementById("pgUploadStatus");
    const review = document.getElementById("pgUploadReview");
    const reviewFields = document.getElementById("pgUploadFields");
    const metadataPanel = document.getElementById("pgImportMetadata");
    const metadataHeaders = document.getElementById("pgMetadataHeaders");
    const metadataAttachments = document.getElementById("pgMetadataAttachments");
    const metadataEmpty = document.getElementById("pgMetadataEmpty");
    const metadataLimited = document.getElementById("pgMetadataLimited");
    const focusedNote = document.getElementById("pgOcrFocused");
    const transcript = document.getElementById("pgOcrTranscript");
    const transcriptText = document.getElementById("pgTranscriptText");
    const transcriptLimit = document.getElementById("pgTranscriptLimit");
    const confirmed = document.getElementById("pgUploadConfirmed");
    const run = form.querySelector("button[type=submit]");
    const extract = uploadForm.querySelector("button[type=submit]");
    const csrf = document.querySelector('meta[name="pg-analysis-csrf"]').content;
    const options = {
        screenshot: { types: ".png,.jpg,.jpeg,image/png,image/jpeg", url: panel.dataset.screenshotUrl },
        eml: { types: ".eml,.msg,message/rfc822,application/vnd.ms-outlook", url: panel.dataset.emlUrl },
        msg: { url: panel.dataset.msgUrl }
    };
    let method = "manual";
    let draft = {};
    let extractedFields = null;
    let receipt = null;
    let receiptMethod = null;
    let operation = null;
    let analyzing = false;

    function readFields() {
        return Object.fromEntries(Object.entries(fields).map(([key, input]) => [key, input.value]));
    }

    function fillFields(values = {}) {
        for (const [key, input] of Object.entries(fields)) {
            input.setCustomValidity("");
            input.value = values[key] ?? "";
        }
    }

    function canAnalyze() {
        return method === "manual" || Boolean(receipt && confirmed.checked && !operation);
    }

    function refreshControls() {
        panel.hidden = method === "manual";
        pasteHint.hidden = method !== "screenshot";
        countBody();
        example.hidden = method !== "manual";
        example.disabled = analyzing || Object.values(fields).some(input => input.value);
        review.hidden = !receipt;
        form.hidden = method !== "manual" && !extractedFields;
        retained.hidden = !extractedFields || Boolean(receipt || operation);
        confirmed.parentElement.hidden = !receipt;
        const sourceName = picker.files[0]?.name ?? "";
        fileName.textContent = sourceName;
        fileName.hidden = !sourceName;
        reviewSource.textContent = receipt ? sourceName : "";
        const canEdit = !analyzing && (method === "manual" || Boolean(receipt));
        for (const [key, input] of Object.entries(fields)) {
            input.disabled = !canEdit;
            const descriptions = key === "body" ? ["pgBodyCount"] : [];
            if (receipt) descriptions.push("pgReviewField-" + key);
            if (descriptions.length) input.setAttribute("aria-describedby", descriptions.join(" "));
            else input.removeAttribute("aria-describedby");
        }
        choices.disabled = analyzing;
        picker.disabled = analyzing || Boolean(operation);
        extract.disabled = picker.disabled;
        confirmed.disabled = analyzing;
        run.disabled = analyzing || !canAnalyze();
    }

    function metadataValue(value) {
        const text = document.createElement("bdi");
        text.dir = "auto";
        if (value) text.textContent = value;
        else bind(text, "upload.metadata_missing");
        return text;
    }

    function presentMetadata(metadata) {
        if (!metadata) return;
        const headers = ["from", "to", "cc", "subject", "date", "reply_to", "message_id", "return_path"];
        if (metadata.headers.recipients && !metadata.headers.to && !metadata.headers.cc) {
            headers.splice(1, 2, "recipients");
        }
        for (const key of headers) {
            const row = document.createElement("div");
            const label = document.createElement("dt");
            const value = document.createElement("dd");
            bind(label, "upload.metadata_" + key);
            value.append(metadataValue(metadata.headers[key]));
            row.append(label, value);
            metadataHeaders.append(row);
        }
        for (const attachment of metadata.attachments) {
            const item = document.createElement("li");
            const type = document.createElement("span");
            const label = document.createElement("span");
            bind(label, "upload.metadata_type");
            type.append(label, metadataValue(attachment.content_type));
            item.append(metadataValue(attachment.filename), type);
            metadataAttachments.append(item);
        }
        metadataEmpty.hidden = metadata.attachments.length > 0;
        metadataLimited.hidden = !metadata.limited;
        metadataPanel.hidden = false;
    }

    function clearReview() {
        operation?.abort();
        operation = null;
        receipt = null;
        receiptMethod = null;
        confirmed.checked = false;
        reviewFields.replaceChildren();
        metadataHeaders.replaceChildren();
        metadataAttachments.replaceChildren();
        metadataPanel.hidden = true;
        metadataPanel.open = false;
        focusedNote.hidden = true;
        transcript.hidden = true;
        transcript.open = false;
        transcriptText.value = "";
        transcriptLimit.hidden = true;
        delete status.dataset.state;
        unbind(status, "");
    }

    choices.addEventListener("change", event => {
        if (!event.target.matches('input[name="pgEmailMethod"]')) return;
        if (method === "manual") draft = readFields();
        method = event.target.value;
        extractedFields = null;
        clearReview();
        picker.value = "";
        fillFields(method === "manual" ? draft : {});
        if (options[method]) {
            picker.accept = options[method].types;
            bind(hint, method === "screenshot" ? "upload.screenshot_help" : "upload.eml_help");
            bind(fileAction, method === "screenshot" ? "upload.screenshot_file_label" : "upload.file_label");
        }
        refreshControls();
    });

    document.getElementById("pgAnalyzer").addEventListener("paste", event => {
        if (method !== "screenshot" || analyzing || operation) return;
        const image = Array.from(event.clipboardData?.files || []).find(file =>
            ["image/png", "image/jpeg"].includes(file.type));
        if (!image) return;
        event.preventDefault();
        const transfer = new DataTransfer();
        transfer.items.add(image);
        picker.files = transfer.files;
        picker.dispatchEvent(new Event("change"));
    });
    example.addEventListener("click", () => {
        if (method !== "manual" || analyzing || Object.values(fields).some(input => input.value)) return;
        fillFields({
            sender: "events@university.example",
            subject: pgLocale.t("shell.example_subject"),
            body: pgLocale.t("shell.example_body")
        });
        refreshControls();
        fields.sender.focus();
    });

    picker.addEventListener("change", () => {
        extractedFields = null;
        clearReview();
        fillFields();
        refreshControls();
    });

    uploadForm.addEventListener("submit", async event => {
        event.preventDefault();
        const file = picker.files[0];
        if (!options[method] || !file || operation || analyzing) return;

        // A fresh extraction still requires a new review receipt and confirmation.
        // Carry forward only edits to the currently selected file.
        const edits = extractedFields ? Object.fromEntries(Object.entries(readFields())
            .filter(([key, value]) => value !== (extractedFields[key] ?? ""))) : {};
        clearReview();
        const submittedMethod = method === "eml" && file.name.toLowerCase().endsWith(".msg") ? "msg" : method;
        const task = new AbortController();
        operation = task;
        const timer = window.setTimeout(() => task.abort(), 25_000);
        const data = new FormData();
        data.append("email_file", file);
        bind(status, "upload.processing");
        refreshControls();

        try {
            const response = await fetch(options[submittedMethod].url, {
                method: "POST", headers: { "X-CSRF-Token": csrf }, body: data, signal: task.signal
            });
            const result = await response.json();
            if (operation !== task) return;
            if (!response.ok) {
                status.dataset.state = "error";
                bind(status, response.status === 401 ? "upload.sign_in" : result.error_key || "upload.failure");
                return;
            }
            extractedFields = result.fields;
            fillFields({ ...extractedFields, ...edits });
            receipt = result.review_ticket;
            receiptMethod = submittedMethod;
            presentMetadata(result.metadata);
            for (const [key, label] of Object.entries(labels)) {
                const row = document.createElement("div");
                row.dataset.state = result.truncated.includes(key) ? "truncated" :
                    result.uncertain?.includes(key) ? "uncertain" :
                    result.fields[key] ? "present" : "missing";
                const name = document.createElement("dt");
                const value = document.createElement("dd");
                value.id = "pgReviewField-" + key;
                bind(name, label);
                bind(value, `upload.${row.dataset.state}`);
                row.append(name, value);
                reviewFields.append(row);
            }
            if (result.ocr_transcript) {
                transcriptText.value = result.ocr_transcript;
                transcript.hidden = false;
                focusedNote.hidden = !result.ocr_focused;
                transcriptLimit.hidden = !result.ocr_transcript_truncated;
            }
            const languages = result.ocr_languages;
            bind(status, languages.length !== 1 ? "upload.success" :
                languages[0] === "eng" ? "upload.ocr_english_only" : "upload.ocr_arabic_only");
            review.hidden = false;
            const heading = document.getElementById("pgReviewTitle");
            heading.focus({ preventScroll: true });
            heading.scrollIntoView({ block: "center", behavior: "instant" });
        } catch {
            if (operation === task) {
                status.dataset.state = "error";
                bind(status, "upload.failure");
            }
        } finally {
            window.clearTimeout(timer);
            if (operation === task) {
                operation = null;
                refreshControls();
            }
        }
    });

    confirmed.addEventListener("change", refreshControls);
    form.addEventListener("input", event => {
        if (method !== "manual" && Object.values(fields).includes(event.target)) {
            confirmed.checked = false;
        }
        refreshControls();
    });
    form.addEventListener("reset", () => {
        method = "manual";
        draft = {};
        extractedFields = null;
        choices.querySelector('[value="manual"]').checked = true;
        picker.value = "";
        clearReview();
        queueMicrotask(refreshControls);
    });

    window.pgEmailInput = {
        canAnalyze,
        reviewFields: () => method === "manual" ? {} :
            { method: receiptMethod || method, reviewed: confirmed.checked, review_ticket: receipt },
        setBusy(value) {
            analyzing = value;
            refreshControls();
        }
    };
    const manual = choices.querySelector('[value="manual"]');
    const file = choices.querySelector('[value="eml"]');
    manual.checked = true;
    refreshControls();
    if (file && new URLSearchParams(window.location.search).get("input") === "file") {
        file.checked = true;
        file.dispatchEvent(new Event("change", { bubbles: true }));
    }
})();
