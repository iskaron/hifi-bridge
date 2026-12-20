// Progressive enhancement only: every action works without JavaScript (plain forms).
// - live status on pages with <body data-live>, polling /api/status every 2 s
// - pairing countdown, confirmation dialogs (data-confirm)
(function () {
  "use strict";
  var S = {};
  try { S = JSON.parse(document.getElementById("i18n").textContent); } catch (e) { S = {}; }
  function t(key, vars) {
    var s = S[key] || key;
    Object.keys(vars || {}).forEach(function (k) { s = s.split("{" + k + "}").join(vars[k]); });
    return s;
  }
  function text(id, value) { var el = document.getElementById(id); if (el && el.textContent !== value) el.textContent = value; }

  // an error message after a redirect receives focus, so screen readers read it and keyboard users start from there
  var err = document.querySelector(".flash[data-focus]");
  if (err) { try { err.focus(); } catch (e) { /* ignore */ } }

  document.addEventListener("submit", function (ev) {
    var f = ev.target, msg = f.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  // Paired phones: the rename field opens on demand. Without script the field simply stays visible and the toggle stays hidden.
  document.querySelectorAll(".rename-toggle").forEach(function (b) {
    var f = document.getElementById(b.getAttribute("aria-controls"));
    if (!f) return;
    function setOpen(open) { f.hidden = !open; b.setAttribute("aria-expanded", open ? "true" : "false"); }
    b.hidden = false; setOpen(false);
    b.addEventListener("click", function () {
      var open = f.hidden; setOpen(open);
      if (open) { var i = f.querySelector("input[name=label]"); if (i) i.focus(); }
    });
    f.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { setOpen(false); b.focus(); } });
  });

  // Some browsers download an attachment outside the page's trust decision and fail on the device's own CA ("check your internet
  // connection"). Fetch it with the page's authenticated connection and save the blob; if that fails, follow the plain link.
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("a[data-blob-download]") : null;
    if (!a || ev.defaultPrevented || !window.fetch || !window.URL || !window.URL.createObjectURL) return;
    ev.preventDefault();
    fetch(a.getAttribute("href"), { credentials: "same-origin", cache: "no-store", redirect: "error" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.blob();
    }).then(function (blob) {
      var url = URL.createObjectURL(blob), link = document.createElement("a");
      link.href = url; link.download = a.getAttribute("download") || "download";
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 30000);
    }).catch(function () { window.location.href = a.getAttribute("href"); });
  });

  // A target choice (Settings -> Playback target) that differs from what is saved says so until it is saved: choosing alone changes nothing.
  document.querySelectorAll("form[data-pending]").forEach(function (f) {
    var note = document.createElement("p"), initial = new FormData(f).getAll("target_player").concat(new FormData(f).getAll("renderer_id")).join("|");
    note.className = "pending-note"; note.setAttribute("role", "status"); note.hidden = true; note.textContent = f.getAttribute("data-pending");
    var btn = f.querySelector("button"); f.insertBefore(note, btn);
    f.addEventListener("change", function () {
      var now = new FormData(f).getAll("target_player").concat(new FormData(f).getAll("renderer_id")).join("|");
      note.hidden = now === initial;
    });
  });

  var countdown = document.querySelector(".countdown[data-remaining]");
  // the Bluetooth name guests select (review M6: the header shows the product name, not this one)
  var deviceName = countdown ? (countdown.getAttribute("data-name") || "") : "";
  if (countdown) {
    var left = parseInt(countdown.getAttribute("data-remaining"), 10) || 0;
    var tick = setInterval(function () {
      left -= 1;
      if (left <= 0) { clearInterval(tick); window.location.reload(); return; }
      countdown.textContent = t("live.pairing_open", { seconds: left, name: deviceName });
    }, 1000);
  }

  if (!document.body.hasAttribute("data-live")) return;
  var hero = document.querySelector(".hero"), banner = null, lastHeadline = hero && hero.getAttribute("data-headline");
  function setOffline(off) {
    if (off && !banner) { banner = document.createElement("div"); banner.className = "offline-banner"; banner.setAttribute("role", "status");
      banner.textContent = t("live.offline"); document.body.appendChild(banner); }
    if (!off && banner) { banner.remove(); banner = null; }
  }
  function poll() {
    fetch("/api/status", { credentials: "same-origin", cache: "no-store" }).then(function (r) {
      if (r.status === 401) { window.location.href = "/login"; return null; }
      return r.ok ? r.json() : null;
    }).then(function (st) {
      if (!st) return;
      setOffline(false);
      if (hero) {
        var h = st.headline;
        if (h !== lastHeadline) {                   // state class + texts
          hero.className = hero.className.replace(/state-\S+/, "state-" + h); hero.setAttribute("data-headline", h); lastHeadline = h;
        }
        text("live-headline", t("headline." + h)); text("live-detail", t("headline." + h + ".detail"));
        var dev = st.bluetooth.connected_device; text("live-device", dev ? dev.name : t("state.no_device"));
        text("live-now", st.now_playing || "–");
        // playback system and its target follow a switch without reloading (a renderer is named, never shown by its UUID)
        var pb = st.playback || {}, backend = pb.backend === "lyrion" || pb.backend === "dlna" ? pb.backend : "unknown";
        text("live-backend", t("backend." + backend));
        text("live-target", pb.target_label || t("state.not_configured"));
        var note = document.getElementById("live-target-note");       // "(saved name)" belongs to exactly the rendered system + name
        if (note) note.hidden = pb.backend !== note.getAttribute("data-backend") || (pb.target_label || "") !== note.getAttribute("data-label");
      }
      var confirm = document.getElementById("live-confirm");          // a number to compare appeared or went away
      if (confirm && confirm.getAttribute("data-request") !== (st.bluetooth.pairing_request || "")) window.location.reload();
      var pairingOpenOnPage = !!document.getElementById("live-pairing");
      if (pairingOpenOnPage !== st.bluetooth.pairing_open) window.location.reload();   // window opened/closed elsewhere (e.g. MQTT)
    }).catch(function () { setOffline(true); });
  }
  setInterval(poll, 2000);
})();
