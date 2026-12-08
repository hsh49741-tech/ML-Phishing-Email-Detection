"use strict";

(() => {
    const form = document.getElementById("bulk-form");
    if (!form) return;
    const id = name => document.getElementById(name);
    const {bind, unbind, t} = pgLocale;
    const picker = id("bulk-files");
    const queue = id("bulk-selected");
    const confirmation = form.elements.namedItem("confirmed");
    const start = form.querySelector('button[type="submit"]');
    const reviewBox = id("bulk-review");
    const preview = id("bulk-review-rows");
    const mapping = id("bulk-column-map");
    const status = id("bulk-status");
    const prepare = id("bulk-prepare");
    const download = id("bulk-export");
    const keys = ["sender", "subject", "body"];
    const labels = {sender:"analyzer.sender", subject:"analyzer.subject", body:"analyzer.body"};
    let files = [];
    let rows = [];
    let spreadsheet;
    let items = [];
    let receipt;
    let controller;
    let reviewed = false;

    const mode = () => form.elements.namedItem("mode").value;
    const node = (tag, value = "") => {
        const element = document.createElement(tag);
        element.textContent = value;
        return element;
    };

    function step(index) {
        id("batch-steps").querySelectorAll("li").forEach((item, i) => {
            item.classList.toggle("is-current", i === index);
            item.classList.toggle("is-done", i < index);
            if (i === index) item.setAttribute("aria-current", "step");
            else item.removeAttribute("aria-current");
        });
    }

    function refresh() {
        const busy = Boolean(controller);
        picker.disabled = busy;
        form.querySelectorAll('input[name="mode"], #bulk-selected button, #bulk-review-rows input, #bulk-review-rows textarea, #bulk-column-map select')
            .forEach(element => { element.disabled = busy; });
        prepare.disabled = busy || !files.length;
        confirmation.disabled = busy || !reviewed;
        start.disabled = busy || !reviewed || !confirmation.checked;
        download.disabled = busy || !receipt;
        id("bulk-progress").hidden = !busy;
    }

    function resetReview() {
        rows = [];
        spreadsheet = undefined;
        reviewed = false;
        confirmation.checked = false;
        reviewBox.hidden = mapping.hidden = true;
        mapping.replaceChildren();
        preview.replaceChildren();
    }

    function showQueue() {
        queue.replaceChildren();
        files.forEach((file, index) => {
            const item = node("li");
            item.className = "cluster";
            const name = node("bdi", file.name);
            const size = node("span", new Intl.NumberFormat(document.documentElement.lang,
                {style:"unit",unit:"kilobyte",maximumFractionDigits:1}).format(file.size / 1024));
            const remove = node("button");
            remove.type = "button";
            remove.className = "btn btn-sm";
            bind(remove, "completion.remove");
            pgLocale.attribute(remove, "aria-label", "completion.remove_file", {name:file.name});
            remove.addEventListener("click", () => {
                files.splice(index, 1);
                resetReview();
                showQueue();
                const buttons = queue.querySelectorAll("button");
                (buttons[Math.min(index, buttons.length - 1)] || picker).focus();
            });
            item.append(name, size, remove);
            queue.append(item);
        });
        bind(id("bulk-total"), "completion.file_count", {
            count: files.length, size: (files.reduce((sum,file) => sum + file.size, 0) / 1048576).toFixed(2)
        });
        refresh();
    }

    function select(picked) {
        resetReview();
        step(0);
        const sheet = mode() === "sheet";
        const candidates = sheet ? picked : [...files, ...picked];
        const total = candidates.reduce((sum, file) => sum + file.size, 0);
        if (candidates.length > (sheet ? 1 : Number(form.dataset.max))) bind(status, "bulk.file_count");
        else if (candidates.some(file => !(sheet ? /\.(xlsx|csv)$/i : /\.(eml|msg|png|jpe?g)$/i).test(file.name))) {
            bind(status, "upload.file_type");
        } else if (total > Number(sheet ? form.dataset.sheetLimit : form.dataset.totalLimit) ||
                   candidates.some(file => file.size > Number(/\.(png|jpe?g)$/i.test(file.name) ?
                       form.dataset.imageLimit : form.dataset.fileLimit))) bind(status, "upload.too_large");
        else {
            files = candidates;
            unbind(status, "");
        }
        showQueue();
    }

    function rowLabel(index) {
        return mode() === "files" ? files[index]?.name ?? String(index + 1) : t("completion.row", {count:index + 1});
    }

    function valid(field) {
        return field.sender.trim().length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(field.sender.trim()) &&
            field.subject.length <= 500 && field.body.trim() && Array.from(field.body).length <= 50000;
    }

    function renderReview() {
        preview.replaceChildren();
        rows.forEach((entry,index) => {
            const card = node("details");
            card.className = "disclosure batch-preview";
            card.open = rows.length <= 3;
            const title = node("summary");
            title.append(node("bdi",rowLabel(index)));
            const badge = node("span");
            badge.className = "badge";
            title.append(badge);
            card.append(title);
            const viewState = () => bind(badge, entry.fields && !entry.blocked && valid(entry.fields) ?
                "completion.row_ready" : "bulk.row_invalid");
            viewState();
            if (entry.error_key || entry.blocked) {
                const note = node("p");
                bind(note, entry.error_key || "completion.formula_skipped");
                card.append(note);
            } else {
                if (entry.uncertain?.length || entry.truncated?.length) {
                    const notice = node("p");
                    bind(notice, "completion.extract_check");
                    card.append(notice);
                }
                for (const key of keys) {
                    const label = node("label");
                    const caption = node("span");
                    bind(caption,labels[key]);
                    const input = node(key === "body" ? "textarea" : "input");
                    input.className = "input";
                    input.dir = key === "sender" ? "ltr" : "auto";
                    input.value = entry.fields[key];
                    if (key === "body") input.rows = 3;
                    input.addEventListener("input", () => {
                        entry.fields[key] = input.value;
                        confirmation.checked = false;
                        viewState();
                        refresh();
                    });
                    label.append(caption,input);
                    card.append(label);
                }
            }
            preview.append(card);
        });
        reviewed = rows.length > 0;
        refresh();
    }

    function drawMapping() {
        mapping.hidden = false;
        const fields = {};
        const headers = {sender:"senderemail", subject:"subject", body:"emailcontent"};
        function update() {
            confirmation.checked = false;
            const values = keys.map(key => fields[key].value);
            if (fields.sender.value === "" || fields.body.value === "" ||
                new Set(values.filter(Boolean)).size !== values.filter(Boolean).length) {
                bind(status,"completion.map_required");
                preview.replaceChildren();
                reviewed = false;
                refresh();
                return;
            }
            unbind(status, "");
            rows = spreadsheet.records.map(row => ({
                method:"sheet", blocked:row.blocked,
                fields:Object.fromEntries(keys.map(key => [key, row.cells[Number(fields[key].value) - 1] ?? ""]))
            }));
            renderReview();
        }
        for (const key of keys) {
            const label = node("label");
            const caption = node("span");
            bind(caption,labels[key]);
            const select = node("select");
            select.className = "input";
            const empty = node("option");
            empty.value = "";
            bind(empty,key === "subject" ? "completion.no_column" : "completion.choose_column");
            select.append(empty);
            spreadsheet.columns.forEach((column,index) => {
                const option = node("option", (index + 1) + " · " + column);
                option.value = String(index + 1);
                if (column.trim().toLowerCase().replace(/\s/g,"") === headers[key]) option.selected = true;
                select.append(option);
            });
            select.addEventListener("change",update);
            fields[key] = select;
            label.append(caption,select);
            mapping.append(label);
        }
        update();
    }

    async function request(url, body, json = false, binary = false) {
        if (controller) return;
        const active = new AbortController();
        controller = active;
        const timeout = setTimeout(() => active.abort(),90000);
        refresh();
        try {
            const headers = {"X-CSRF-Token": form.dataset.csrf};
            if (json) headers["Content-Type"] = "application/json";
            const response = await fetch(url,{method:"POST",body:json ? JSON.stringify(body) : body,
                headers,signal:active.signal,cache:"no-store"});
            const data = binary && response.ok ? await response.blob() : await response.json();
            if (controller !== active) return;
            if (response.ok) return data;
            bind(status,response.status === 401 ? "bulk.sign_in" : data.error_key || "bulk.file_failed");
        } catch {
            if (controller === active) bind(status,"bulk.file_failed");
        } finally {
            clearTimeout(timeout);
            if (controller === active) {
                controller = undefined;
                refresh();
            }
        }
    }

    picker.addEventListener("change",() => { select([...picker.files]); picker.value = ""; });
    id("bulk-drop").addEventListener("dragover",event => event.preventDefault());
    id("bulk-drop").addEventListener("drop",event => {
        event.preventDefault();
        if (!controller) select([...event.dataTransfer.files]);
    });
    function syncPicker() {
        const sheet = mode() === "sheet";
        picker.multiple = !sheet;
        picker.accept = sheet ? ".xlsx,.csv" : ".eml,.msg,.png,.jpg,.jpeg";
        id("bulk-limits").hidden = sheet;
        id("bulk-sheet-limits").hidden = !sheet;
    }

    form.querySelectorAll('input[name="mode"]').forEach(input => input.addEventListener("change",() => {
        files = [];
        resetReview();
        syncPicker();
        unbind(status,"");
        showQueue();
        step(0);
    }));
    confirmation.addEventListener("change",refresh);
    prepare.addEventListener("click",async () => {
        resetReview();
        const data = new FormData();
        files.forEach(file => data.append("email_file",file));
        bind(status,"completion.preparing");
        const response = await request(form.dataset.prepare + "?mode=" + mode(),data);
        if (!response) return;
        unbind(status,"");
        reviewBox.hidden = false;
        step(1);
        if (mode() === "sheet") {
            spreadsheet = response;
            drawMapping();
        } else {
            rows = response.results;
            renderReview();
        }
        id("bulk-review-title").focus();
    });

    function renderResults() {
        const filter = id("bulk-filter").value;
        const matches = items.filter(({result}) => filter === "all" ||
            (filter === "failed" ? result.error_key : filter === result.classification_key));
        id("bulk-result-list").replaceChildren(...matches.map(({result,name}) => {
            const item = node("li");
            const heading = node("h3");
            heading.append(node("bdi",name));
            item.append(heading);
            const text = node("p");
            if (result.error_key) bind(text,result.error_key);
            else {
                bind(text,result.classification_key);
                item.append(text);
                for (const [key,value] of [
                    ["score.title",result.score + " / 100"],["result.sender",t(result.sender_syntax_valid ? "report.syntax_pass" : "report.syntax_failed")],
                    ["result.phrases",result.phrase_count],["result.url_count",result.url_count]
                ]) item.append(node("p",t(key) + " · " + value));
                return item;
            }
            item.append(text);
            return item;
        }));
        id("bulk-no-match").hidden = Boolean(matches.length);
    }

    form.addEventListener("submit",async event => {
        event.preventDefault();
        if (!reviewed || !confirmation.checked || controller) return;
        const outgoing = rows.map(({fields,method,receipt: token,error_key,blocked}) =>
            ({fields,method,receipt:token,skip:Boolean(error_key || blocked)}));
        const names = rows.map((_, index) => rowLabel(index));
        const selectedMode = mode();
        step(2);
        bind(status,"bulk.running");
        const response = await request(form.dataset.process,{confirmed:true,mode:selectedMode,items:outgoing,
            receipt:spreadsheet?.receipt},true);
        if (!response) { step(1); return; }
        items = response.results.map((result,index) => ({result,name:names[index]}));
        receipt = response.receipt;
        const successes = items.filter(item => !item.result.error_key).length;
        const totals = {count:items.length, success:successes, failed:items.length - successes};
        bind(id("bulk-result-count"),"completion.batch_totals",totals);
        bind(id("batch-summary"),"completion.batch_totals",totals);
        id("batch-latest").hidden = false;
        id("bulk-filter").value = "all";
        renderResults();
        resetReview();
        files = [];
        showQueue();
        id("bulk-results").hidden = false;
        id("bulk-results-heading").focus();
        bind(status,"bulk.completed");
        step(3);
    });
    id("bulk-filter").addEventListener("change",renderResults);
    document.addEventListener("pg-language-changed",renderResults);
    download.addEventListener("click",async () => {
        if (!receipt) return;
        const lang = id("bulk-export-language").value;
        const blob = await request(form.dataset.export + "?lang=" + lang,{receipt},true,true);
        if (!blob) return;
        const url = URL.createObjectURL(blob);
        const anchor = node("a");
        anchor.href = url;
        anchor.download = "phishguard-batch.xlsx";
        anchor.click();
        setTimeout(() => URL.revokeObjectURL(url),30000);
    });
    window.addEventListener("pagehide",() => {
        controller?.abort();
        controller = undefined;
        receipt = undefined;
        items = [];
        files = [];
        resetReview();
        picker.value = "";
        id("bulk-results").hidden = true;
        id("bulk-result-list").replaceChildren();
        id("batch-latest").hidden = true;
        bind(id("batch-summary"),"completion.no_batches");
        form.reset();
        syncPicker();
        unbind(status,"");
        step(0);
        showQueue();
    });
    syncPicker();
    showQueue();
})();
