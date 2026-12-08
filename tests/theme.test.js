const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const bootstrap = fs.readFileSync(path.join(__dirname, "../static/js/theme-init.js"), "utf8");

function appearance(cookie, matches) {
    const documentElement = { dataset: {} };
    vm.runInNewContext(bootstrap, {
        document: { cookie, documentElement },
        window: { matchMedia: () => ({ matches }) }
    });
    return { ...documentElement.dataset };
}

test("explicit light and dark render before styles and override the system", () => {
    assert.deepEqual(appearance("unrelated=true; pg_theme=light", false), { theme: "light", themePref: "light" });
    assert.deepEqual(appearance("pg_theme=dark;other=true", true), { theme: "dark", themePref: "dark" });
});

test("system follows device and invalid cookie values are ignored", () => {
    assert.deepEqual(appearance("pg_theme=system", false), { theme: "dark", themePref: "system" });
    assert.deepEqual(appearance("pg_theme=dark-extra", true), { theme: "light", themePref: "system" });
});
