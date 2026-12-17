// Per-browser theme: Spectrum or Classic, light/dark, or an imported JSON theme. Loaded in <head> (before the first paint).
// A custom theme is DATA: only validated #rrggbb values and two enums ever reach the page, through CSSOM properties.
(function () {
  "use strict";
  var D = window.HB_THEMES, KEY = "hb-theme", MAX = 8192, root = document.documentElement;
  var bridgeMode = root.getAttribute("data-theme") || "auto";   // the bridge's setting: the default for this browser
  var dark = window.matchMedia("(prefers-color-scheme: dark)");
  var applied = [];

  function lum(c) {
    var v = [1, 3, 5].map(function (i) {
      var x = parseInt(c.substr(i, 2), 16) / 255;
      return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  }
  function contrast(a, b) { var x = lum(a) + 0.05, y = lum(b) + 0.05; return x > y ? x / y : y / x; }
  function colour(c) { return typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c); }
  function object(o, keys) {
    return o !== null && typeof o === "object" && !Array.isArray(o) && Object.keys(o).length === keys.length &&
      keys.every(function (k) { return Object.prototype.hasOwnProperty.call(o, k); });
  }

  // -> {theme} or {error: "size" | "format" | "value" | "contrast"}
  function parse(text) {
    var t;
    if (typeof text !== "string" || text.length > MAX) return { error: "size" };
    try { t = JSON.parse(text); } catch (e) { return { error: "format" }; }
    if (!object(t, ["format", "version", "name", "headings", "gradient", "light", "dark"]) ||
        t.format !== D.format || t.version !== D.version) return { error: "format" };
    if (typeof t.name !== "string" || !t.name.trim() || t.name.length > 40 || /[\x00-\x1f\x7f<>]/.test(t.name) ||
        (t.headings !== "sans" && t.headings !== "serif") ||
        !Array.isArray(t.gradient) || t.gradient.length !== 3 || !t.gradient.every(colour)) return { error: "value" };
    var modes = [t.light, t.dark];
    for (var i = 0; i < 2; i++) {
      var m = modes[i];
      if (!object(m, D.tokens) || !D.tokens.every(function (k) { return colour(m[k]); })) return { error: "value" };
      if (D.contrast.some(function (r) { return contrast(m[r[0]], m[r[1]]) < r[2]; })) return { error: "contrast" };
    }
    if (t.gradient.some(function (c) { return contrast(c, t.dark.bg) < 3; })) return { error: "contrast" };
    return { theme: t };
  }

  function load() {
    var p = { family: D["default"], mode: "bridge", custom: null };
    try {
      var s = JSON.parse(window.localStorage.getItem(KEY));
      if (s && typeof s === "object") {
        if (typeof s.custom === "string" && parse(s.custom).theme) p.custom = s.custom;
        if (s.family === "classic" || (s.family === "custom" && p.custom)) p.family = s.family;
        if (["system", "light", "dark"].indexOf(s.mode) >= 0) p.mode = s.mode;
      }
    } catch (e) { /* no storage or damaged entry: defaults */ }
    return p;
  }
  function save(p) { try { window.localStorage.setItem(KEY, JSON.stringify(p)); return true; } catch (e) { return false; } }

  function apply(p) {
    var mode = p.mode === "bridge" ? bridgeMode : p.mode === "system" ? "auto" : p.mode;
    root.setAttribute("data-theme", mode);
    applied.forEach(function (k) { root.style.removeProperty(k); });
    applied = [];
    root.setAttribute("data-family", p.family);
    var isDark = mode === "dark" || (mode !== "light" && dark.matches);
    if (p.family === "custom") {
      var t = parse(p.custom).theme;
      var set = function (k, v) { root.style.setProperty(k, v); applied.push(k); };
      D.tokens.forEach(function (k) { set("--" + k, t[isDark ? "dark" : "light"][k]); });
      t.gradient.forEach(function (c, i) { set("--grad" + (i + 1), c); });
      set("--tile", t.dark.bg);
      set("--heading", t.headings === "serif" ? "var(--serif)" : "var(--sans)");
    }
    var meta = document.querySelector('meta[name="theme-color"]'), bar = window.getComputedStyle(root).getPropertyValue("--tile").trim();
    if (meta && bar) meta.setAttribute("content", bar);
  }

  function exported(p) {
    if (p.family === "custom") return p.custom;
    var t = D.themes[p.family];
    return JSON.stringify({ format: D.format, version: D.version, name: t.name, headings: t.headings, gradient: t.gradient,
      light: t.light, dark: t.dark }, null, 2);
  }

  var prefs = load();
  apply(prefs);
  if (dark.addEventListener) dark.addEventListener("change", function () { apply(prefs); });
  window.hbTheme = { parse: parse };

  document.addEventListener("DOMContentLoaded", function () {
    var card = document.getElementById("browser-theme");
    if (!card) return;
    var family = document.getElementById("theme-family"), mode = document.getElementById("theme-mode"),
      file = document.getElementById("theme-file"), status = document.getElementById("theme-status");
    function say(key) { status.textContent = status.getAttribute("data-" + key); }
    function show() {
      family.value = prefs.family; mode.value = prefs.mode;
      family.querySelector('option[value="custom"]').disabled = !prefs.custom;
    }
    function change() { apply(prefs); show(); if (!save(prefs)) say("nostore"); }
    family.addEventListener("change", function () { prefs.family = family.value; status.textContent = ""; change(); });
    mode.addEventListener("change", function () { prefs.mode = mode.value; status.textContent = ""; change(); });
    file.addEventListener("change", function () {
      var f = file.files[0];
      if (!f) return;
      if (f.size > MAX) { say("size"); file.value = ""; return; }
      var reader = new FileReader();
      reader.onload = function () {
        var r = parse(reader.result);
        file.value = "";
        if (r.error) { say(r.error); return; }          // the current theme stays
        prefs.custom = reader.result; prefs.family = "custom";
        say("ok"); change();
      };
      reader.onerror = function () { say("format"); };
      reader.readAsText(f);
    });
    document.getElementById("theme-export").addEventListener("click", function () {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([exported(prefs)], { type: "application/json" }));
      a.download = "hifi-bridge-theme.json";
      document.body.appendChild(a); a.click(); a.remove();
      window.setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    });
    document.getElementById("theme-reset").addEventListener("click", function () {
      prefs = { family: D["default"], mode: "bridge", custom: null };
      say("reset"); change();
    });
    card.hidden = false;
    show();
  });
})();
