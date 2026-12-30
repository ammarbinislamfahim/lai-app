/**
 * Leaf Area & LAI Analyzer v1.6.0 — interface
 * Runs locally. Plain JavaScript, no outside dependencies.
 *
 * Every number shown comes from the server's full-resolution measurement. Outlines, the grid
 * and the length and width lines are drawn for checking only.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const root = document.documentElement;
  const app = $("app");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  const SAMPLES = [
    { file: "20_mulberry_leaves.jpg", name: "Five mulberry leaves", note: "Real scan" },
    { file: "21_insect_damage.jpg", name: "Leaf with insect damage", note: "Real scan, with holes" },
    { file: "22_autumn_leaves.jpg", name: "Four autumn leaves", note: "Red, orange, yellow, brown" },
    { file: "23_maple_with_holes.jpg", name: "Spotted maple leaf", note: "With holes" },
    { file: "24_red_leaf.jpg", name: "Red leaf", note: "Blue square" },
    { file: "25_oak_red_square.jpg", name: "Oak leaf", note: "Red square", color: "red" },
    { file: "26_tilted_photo.jpg", name: "Tilted photo", note: "Straightened for you" },
  ];
  const MIN_PX = 800;
  const WRONG_TYPE = "Wrong file type";
  const UNREADABLE = "Can't be opened";

  // ------------------------------------------------------------------ helpers
  const num = (v, d) => (v !== null && v !== undefined && Number.isFinite(Number(v)) ? Number(v) : d === undefined ? 0 : d);
  const fix = (v, n) => num(v).toFixed(n);
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function icon(id) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
    u.setAttribute("href", "#" + id);
    s.appendChild(u);
    return s;
  }
  const say = (t) => { if (!$("live")) return; $("live").textContent = ""; setTimeout(() => { if ($("live")) $("live").textContent = t; }, 40); };

  // ------------------------------------------------------------------ state
  let photos = [];          // { id, file, name, w, h, url, thumb, problem, noPreview, result }
  let nextId = 1;
  let active = null;        // the photo on the stage
  let selected = null;      // leaf_id
  let hovered = null;
  let response = null;      // last successful /api/analyze reply
  let measuredWith = null;  // what that reply was measured from, to spot stale numbers
  let manualScale = null;
  let saved = true;
  let busy = null;          // AbortController while measuring
  let sort = { key: "leaf_id", dir: 1 };

  // ------------------------------------------------------------------ server lifecycle
  const clientId = typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : "client-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
  let missed = 0;
  let quitting = false;
  function ping() {
    if (quitting) return;
    fetch("/api/ping?client_id=" + encodeURIComponent(clientId), { method: "POST", keepalive: true })
      .then(() => { missed = 0; $("offlineBox").hidden = true; })
      .catch(() => { missed += 1; if (missed >= 2) $("offlineBox").hidden = false; });
  }
  ping();
  setInterval(ping, 5000);
  function bye() {
    const url = "/api/bye?client_id=" + encodeURIComponent(clientId);
    if (navigator.sendBeacon) navigator.sendBeacon(url, "");
    else fetch(url, { method: "POST", keepalive: true }).catch(() => {});
  }
  window.addEventListener("pagehide", bye);
  window.addEventListener("beforeunload", bye);

  let version = $("appVersionBadge").textContent.replace(/^v/, "");
  fetch("/api/health").then((r) => r.json()).then((d) => {
    if (d && d.version) { version = d.version; $("appVersionBadge").textContent = "v" + version; }
  }).catch(() => {});

  function quit() {
    quitting = true;
    fetch("/api/quit", { method: "POST" }).then((r) => {
      if (!r.ok) throw new Error();
      const box = el("main", "stopped");
      box.appendChild(el("h1", "", "Analyzer stopped"));
      box.appendChild(el("p", "", "You can close this window."));
      document.body.replaceChildren(box);
      try { window.close(); } catch (e) { /* the browser may refuse */ }
    }).catch(() => { quitting = false; showError("Quit didn't work. Close this window and the app stops by itself."); });
  }
  $("btnQuitApp").addEventListener("click", () => { if (response && !saved && !$("exportBar").hidden) $("quitDialog").showModal(); else quit(); });
  $("btnQuitConfirm").addEventListener("click", () => { $("quitDialog").close(); quit(); });

  // ------------------------------------------------------------------ theme and dialogs
  function paintTheme() {
    const dark = root.getAttribute("data-theme") === "dark";
    $("metaThemeColor").setAttribute("content", dark ? "#0c1a13" : "#dff1dc");
    $("btnThemeToggle").setAttribute("aria-pressed", String(dark));
    $("btnThemeToggle").querySelector("use").setAttribute("href", dark ? "#i-sun" : "#i-moon");
  }
  paintTheme();
  $("btnThemeToggle").addEventListener("click", () => {
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("leafarea_theme", next); } catch (e) { /* private mode */ }
    paintTheme();
    draw();
  });
  $("btnOpenHelp").addEventListener("click", openGuide);
  function openGuide() { $("helpDialog").showModal(); $("helpDialog").scrollTop = 0; }
  $("btnCalibSheets").addEventListener("click", () => {
    $("helpDialog").showModal();
    $("printSection").focus();
    $("printSection").scrollIntoView({ block: "end" });
  });
  document.querySelectorAll("dialog").forEach((d) => {
    d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
  });

  function showError(msg, withLog) {
    const box = $("errorBox");
    box.textContent = msg + " ";
    if (withLog) {
      const a = el("a", "", "Application log");
      a.href = "/api/logs/latest"; a.target = "_blank"; a.rel = "noopener";
      box.appendChild(a);
    }
    box.hidden = false;
    box.scrollIntoView({ block: "nearest" });
  }
  const clearError = () => { $("errorBox").hidden = true; };

  // ------------------------------------------------------------------ settings
  const setup = $("setup");
  const sideInput = $("calibration_side_cm");
  const radio = (name) => setup.querySelector('input[name="' + name + '"]:checked').value;
  function setRadio(name, value) { setup.querySelector('input[name="' + name + '"][value="' + value + '"]').checked = true; }

  function settings() {
    const mode = radio("lai_mode");
    return {
      side: sideInput.value,
      color: radio("calibration_color"),
      mode: mode,
      ground: mode === "mode_1" ? $("ground_area_m2").value : "",
      plants: mode === "mode_2" ? $("num_plants").value : "",
      each: mode === "mode_2" ? $("area_per_plant_m2").value : "",
    };
  }
  const usable = () => photos.filter((p) => !p.problem);
  const signature = () => JSON.stringify([usable().map((p) => p.id), settings(), manualScale]);

  function settingsChanged() {
    const s = settings();
    setup.querySelectorAll(".sub").forEach((d) => { d.hidden = d.dataset.mode !== s.mode; });
    let lai = "leaf area only";
    if (s.mode === "mode_1") lai = s.ground ? "LAI on " + s.ground + " m²" : "LAI, ground area missing";
    if (s.mode === "mode_2") lai = s.plants && s.each ? "LAI on " + s.plants + " × " + s.each + " m²" : "LAI, plant area missing";
    $("settingsSummary").textContent = fix(num(parseFloat(s.side), 2), 2) + " cm " + s.color + " square, " + lai;
    paintRun();
  }
  setup.addEventListener("input", () => { laiError(null); settingsChanged(); });
  function openSettings(open) {
    $("btnToggleSettings").setAttribute("aria-expanded", String(open));
    $("setupFields").hidden = !open;
    $("setupChange").textContent = open ? "Hide" : "Change";
  }
  $("btnToggleSettings").addEventListener("click", () => openSettings($("setupFields").hidden));

  function laiError(msg, field) {
    ["calibration_side_cm", "ground_area_m2", "num_plants", "area_per_plant_m2"].forEach((id) => $(id).removeAttribute("aria-invalid"));
    $("laiError").hidden = !msg;
    if (!msg) return;
    $("laiError").textContent = msg;
    openSettings(true);
    field.setAttribute("aria-invalid", "true");
    field.focus();
  }
  function settingsValid() {
    const s = settings();
    const bad = (v) => !(parseFloat(v) > 0);
    if (bad(s.side)) { laiError("Enter the side length of your square in cm. The printed sheets use 2.00.", sideInput); return false; }
    if (s.mode === "mode_1" && bad(s.ground)) { laiError("Enter the ground area in m², or choose Leaf area only.", $("ground_area_m2")); return false; }
    if (s.mode === "mode_2" && bad(s.plants)) { laiError("Enter how many plants the leaves came from.", $("num_plants")); return false; }
    if (s.mode === "mode_2" && bad(s.each)) { laiError("Enter the ground area of one plant in m².", $("area_per_plant_m2")); return false; }
    return true;
  }

  // ------------------------------------------------------------------ photos
  const isTiff = (f) => /\.tiff?$/i.test(f.name) || f.type === "image/tiff";
  async function readPhoto(p) {
    if (!/\.(jpe?g|png|tiff?)$/i.test(p.name)) { p.problem = WRONG_TYPE; return; }
    try {
      const bmp = await createImageBitmap(p.file);
      p.w = bmp.width; p.h = bmp.height;
      const k = 96 / Math.max(p.w, p.h);
      const c = el("canvas");
      c.width = Math.max(1, Math.round(p.w * k)); c.height = Math.max(1, Math.round(p.h * k));
      const g = c.getContext("2d");
      g.imageSmoothingQuality = "high";
      g.drawImage(bmp, 0, 0, c.width, c.height);
      bmp.close();
      p.thumb = c;
      if (p.w < MIN_PX || p.h < MIN_PX) p.problem = "Too small: " + p.w + " × " + p.h + " px";
    } catch (e) {
      if (isTiff(p.file)) p.noPreview = true;       // browsers can't show TIFF, the server can
      else p.problem = UNREADABLE;
    }
  }

  async function addFiles(list) {
    const fresh = [];
    let doubles = 0;
    Array.from(list || []).forEach((f) => {
      if (photos.concat(fresh).some((p) => p.name === f.name && p.file.size === f.size)) { doubles += 1; return; }
      fresh.push({ id: nextId++, file: f, name: f.name, w: 0, h: 0, url: URL.createObjectURL(f), reading: true });
    });
    if (!fresh.length) { if (doubles) say("Already added."); return; }
    clearError();
    photos = photos.concat(fresh);
    app.dataset.stage = "photos";
    paintStrip(); paintRun();
    if (!active) show(fresh[0]);
    for (const p of fresh) {
      await readPhoto(p);
      p.reading = false;
      if (!photos.includes(p)) continue;
      paintStrip(); paintRun();
      if (active === p) show(p);
    }
    if (active && active.problem) { const ok = usable()[0]; if (ok) show(ok); }
    say(plural(fresh.length, "photo") + " added.");
  }

  function removePhoto(p) {
    const i = photos.indexOf(p);
    photos.splice(i, 1);
    URL.revokeObjectURL(p.url);
    if (!photos.length) { reset(); return; }
    if (active === p) show(photos[Math.min(i, photos.length - 1)]);
    paintStrip(); paintRun();
  }

  function reset() {
    if (busy) busy.abort();
    photos.forEach((p) => URL.revokeObjectURL(p.url));
    photos = []; active = null; response = null; measuredWith = null; manualScale = null; saved = true; selected = null;
    closeRuler();
    app.dataset.stage = "start";
    $("photo").hidden = true; $("photo").removeAttribute("src");
    $("noPreview").hidden = true;
    $("results").hidden = $("totalCard").hidden = $("exportBar").hidden = true;
    clearError(); laiError(null); openSettings(true);
    paintStrip(); paintRun(); draw();
    $("btnChoose").focus({ preventScroll: true });
  }
  $("btnClear").addEventListener("click", reset);

  function paintStrip() {
    const ul = $("stripList");
    const keepFocus = document.activeElement && document.activeElement.closest && document.activeElement.closest(".shot-pick") ? active && active.id : null;
    ul.replaceChildren(...photos.map((p) => {
      const li = el("li", "shot" + (p === active ? " on" : ""));
      const b = el("button", "shot-pick");
      b.type = "button";
      if (p === active) b.setAttribute("aria-current", "true");
      const t = el("span", "shot-thumb");
      if (p.thumb) t.appendChild(p.thumb); else t.textContent = p.noPreview ? "TIFF" : "";
      b.append(t, el("span", "shot-name", p.name));
      b.title = p.name;
      let state = ["Not measured yet", ""];
      if (p.reading) state = ["Opening", ""];
      else if (p.problem) state = [p.problem, "bad"];
      else if (p.result) state = p.result.needs_manual_scale ? ["No square found", "bad"] : [fix(p.result.total_area_cm2, 2) + " cm²", "ok"];
      b.appendChild(el("span", "shot-state " + state[1], state[0]));
      b.addEventListener("click", () => show(p));
      const x = el("button", "quiet icon shot-x");
      x.type = "button";
      x.setAttribute("aria-label", "Remove " + p.name);
      x.appendChild(icon("i-x"));
      x.addEventListener("click", () => removePhoto(p));
      li.append(b, x);
      return li;
    }));
    const on = ul.querySelector(".on");
    if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (keepFocus !== null && on) on.querySelector(".shot-pick").focus({ preventScroll: true });
  }

  /** The Analyze button, the settings block and the "numbers are out of date" note. */
  function paintRun() {
    const has = photos.length > 0;
    $("startSection").hidden = has;
    setup.hidden = !has;
    setup.classList.toggle("first", !response);
    const n = usable().length;
    const stale = Boolean(response) && measuredWith !== signature();
    const b = $("btnAnalyze");
    if (!busy) {
      b.textContent = response ? "Analyze again" : n > 1 ? "Analyze " + n + " photos" : "Analyze photo";
      b.removeAttribute("aria-disabled");
      b.hidden = Boolean(response) && !stale;
      $("btnStop").hidden = true;
    }
    const left = photos.length - n;
    let note = "";
    if (stale) note = "You changed the photos or settings. The numbers shown are from before.";
    else if (!response && left && !photos.some((p) => p.reading)) note = plural(left, "photo") + " can't be used and will be left out.";
    $("staleNote").textContent = note;
    $("staleNote").hidden = !note || Boolean(busy);
    $("panel").classList.toggle("old", stale);
  }

  const pick = () => { $("fileInput").value = ""; $("fileInput").click(); };
  $("btnChoose").addEventListener("click", pick);
  $("btnAddMore").addEventListener("click", pick);
  $("fileInput").addEventListener("change", () => addFiles($("fileInput").files));

  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  window.addEventListener("dragenter", (e) => { if (hasFiles(e)) { e.preventDefault(); dragDepth += 1; $("dropFrame").hidden = false; } });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("dragleave", (e) => { if (hasFiles(e)) { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) $("dropFrame").hidden = true; } });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0; $("dropFrame").hidden = true;
    if (!busy) addFiles(e.dataTransfer.files);
  });

  // ------------------------------------------------------------------ samples
  SAMPLES.forEach((s) => {
    const li = el("li");
    const b = el("button");
    b.type = "button";
    const im = el("img");
    im.src = "/static/samples/thumbs/" + s.file.replace(/\.\w+$/, ".jpg");
    im.alt = "";
    b.append(im, el("strong", "", s.name), el("small", "", s.note));
    b.addEventListener("click", () => runSample(s, null));
    li.appendChild(b);
    $("sampleList").appendChild(li);
  });
  $("btnExample").addEventListener("click", () => {
    runSample(SAMPLES[0], true);
  });

  /** The loose leaves on the welcome screen are the ones on the example sheet: send each to its own place. */
  const HOME = { 1: [56,81,680,825], 2: [904,269,553,707], 3: [540,673,673,1015], 4: [99,1253,578,835], 5: [1055,1418,534,717] };
  let flight = null;
  function takeOff(from) {
    const layer = $("floats"), to = fitView(), st = stage.getBoundingClientRect(), base = layer.getBoundingClientRect();
    layer.classList.add("flying");
    img.style.opacity = "0";
    const runs = from.map((f, i) => {
      const box = HOME[f.id], w = box[2] * to.k;
      const x = st.left - base.left + to.x + box[0] * to.k + w / 2, y = st.top - base.top + to.y + box[1] * to.k + box[3] * to.k / 2;
      const at = (cx, cy, scale, turn) => "translate(" + (cx - f.w / 2) + "px," + (cy - f.h / 2) + "px) rotate(" + turn + "deg) scale(" + scale + ")";
      Object.assign(f.node.style, { left: 0, top: 0, right: "auto", bottom: "auto", width: f.w + "px", rotate: "none" });
      return f.node.animate([{ transform: at(f.x - base.left, f.y - base.top, 1, f.turn) }, { transform: at(x, y, w / f.w, 0) }],
        { duration: 820, delay: i * 45, easing: "cubic-bezier(.5, 0, .15, 1)", fill: "both" }).finished;
    });
    return Promise.all(runs).catch(() => {}).then(() => {
      img.style.opacity = "";
      layer.classList.remove("flying");
      from.forEach((f) => { f.node.getAnimations().forEach((a) => a.cancel()); f.node.removeAttribute("style"); });
    });
  }
  const looseLeaves = () => Array.from($("floats").children).map((n) => {
    const q = n.getBoundingClientRect(), turn = parseFloat(getComputedStyle(n).rotate) || 0;
    return { node: n, id: n.dataset.leaf, x: q.left + q.width / 2, y: q.top + q.height / 2, w: n.offsetWidth, h: n.offsetHeight, turn: turn };
  }).filter((f) => f.w > 0);

  async function runSample(s, fly) {
    try {
      const r = await fetch("/static/samples/" + s.file);
      if (!r.ok) throw new Error();
      const blob = await r.blob();
      const from = fly && !reduced.matches && !document.hidden ? looseLeaves() : null;
      if (from) $("floats").classList.add("flying");   // stay in sight while the photo opens
      setRadio("calibration_color", s.color || "blue"); sideInput.value = "2.00"; settingsChanged();
      await addFiles([new File([blob], s.file, { type: blob.type })]);
      if (!active) return;
      if (from && !active.problem) flight = takeOff(from);
      await analyze(null);
    } catch (e) { $("floats").classList.remove("flying"); showError("The sample photo couldn't be opened."); }
  }

  // ------------------------------------------------------------------ stage
  const stage = $("stage");
  const img = $("photo");
  const ink = $("ink");
  const g = ink.getContext("2d");
  let view = { x: 0, y: 0, k: 1 };
  let dims = { w: 1, h: 1 };
  let scene = null;             // drawable data for the active photo
  let progress = 1;             // 0..1 while outlines are being traced
  let glideId = 0;
  let fitted = true;

  function fitView(box) {
    const W = stage.clientWidth, H = stage.clientHeight;
    const b = box || { x: 0, y: 0, w: dims.w, h: dims.h };
    const pad = box ? 60 : 20, foot = stage.clientWidth < 620 ? 128 : 82;
    const k = clamp(Math.min((W - 2 * pad) / b.w, (H - pad - foot) / b.h), 0.01, 12);
    return { k: k, x: (W - b.w * k) / 2 - b.x * k, y: pad + (H - pad - foot - b.h * k) / 2 - b.y * k };
  }
  function setView(v) { view = v; draw(); }
  function glide(to, ms) {
    const id = ++glideId;
    fitted = false;
    if (reduced.matches || document.hidden) { setView(to); return; }
    const W = stage.clientWidth / 2, H = stage.clientHeight / 2;
    const c0 = { x: (W - view.x) / view.k, y: (H - view.y) / view.k, l: Math.log(view.k) };
    const c1 = { x: (W - to.x) / to.k, y: (H - to.y) / to.k, l: Math.log(to.k) };
    const k0 = view.k, t0 = performance.now();
    (function step(now) {
      if (id !== glideId) return;
      const t = clamp((now - t0) / (ms || 380), 0, 1);
      const e = 1 - Math.pow(1 - t, 3);
      const k = Math.exp(c0.l + (c1.l - c0.l) * e);
      // Move the centre in step with the zoom, so the path looks straight
      const q = Math.abs(to.k / k0 - 1) < 1e-4 ? e : (1 / k - 1 / k0) / (1 / to.k - 1 / k0);
      setView({ k: k, x: W - (c0.x + (c1.x - c0.x) * q) * k, y: H - (c0.y + (c1.y - c0.y) * q) * k });
      if (t < 1) requestAnimationFrame(step); else setView(to);
    })(t0);
  }
  function zoomAt(cx, cy, f) {
    glideId += 1; fitted = false;
    const min = fitView().k * 0.5;
    const k = clamp(view.k * f, min, 24);
    setView({ k: k, x: cx - (cx - view.x) * (k / view.k), y: cy - (cy - view.y) * (k / view.k) });
  }
  function fit(animated) { if (animated) { glide(fitView()); } else { glideId += 1; setView(fitView()); } fitted = true; draw(); }

  const canShowOriginal = (p) => !p.noPreview && !(p.result && p.result.perspective_corrected);
  function source(p) {
    const r = p.result;
    if (r && r.perspective_corrected && r.rectified_preview_b64) return r.rectified_preview_b64;
    if (canShowOriginal(p)) return p.url;
    return r ? r.original_preview_b64 : null;
  }

  function show(p) {
    const changed = active !== p;
    active = p;
    if (changed) { selected = null; hovered = null; closeRuler(); }
    const r = p.result;
    dims = r ? { w: r.measured_width_px || r.width_px, h: r.measured_height_px || r.height_px } : { w: p.w || 1, h: p.h || 1 };
    const src = p.reading || p.problem === WRONG_TYPE || p.problem === UNREADABLE ? null : source(p);
    img.hidden = !src;
    if (src && img.getAttribute("src") !== src) img.src = src;
    img.alt = p.name;
    img.style.width = dims.w + "px"; img.style.height = dims.h + "px";
    const np = $("noPreview");
    np.hidden = Boolean(src) || p.reading;
    np.textContent = p.noPreview ? "TIFF photos can't be shown until they are measured. Press Analyze." : p.problem === WRONG_TYPE ? "This isn't a JPG, PNG or TIFF, so it will be left out." : "This file can't be opened as a photo, so it will be left out.";
    buildScene();
    glideId += 1; fitted = true; view = fitView();
    paintStrip(); paintResults(); draw();
  }

  // --- geometry for drawing
  function ringPath(ring) {
    const q = new Path2D();
    let len = 0;
    q.moveTo(ring[0] + 0.5, ring[1] + 0.5);
    for (let i = 2; i < ring.length; i += 2) {
      q.lineTo(ring[i] + 0.5, ring[i + 1] + 0.5);
      len += Math.hypot(ring[i] - ring[i - 2], ring[i + 1] - ring[i - 1]);
    }
    q.closePath();
    len += Math.hypot(ring[0] - ring[ring.length - 2], ring[1] - ring[ring.length - 1]);
    return { path: q, len: len };
  }
  /** Smallest rectangle around a leaf: the same rule the server uses for length and width. */
  function minRect(rings) {
    const pts = [];
    rings.forEach((r) => { for (let i = 0; i < r.length; i += 2) pts.push([r[i] + 0.5, r[i + 1] + 0.5]); });
    pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const half = (list) => {
      const h = [];
      list.forEach((q) => { while (h.length > 1 && cross(h[h.length - 2], h[h.length - 1], q) <= 0) h.pop(); h.push(q); });
      h.pop();
      return h;
    };
    const hull = half(pts).concat(half(pts.slice().reverse()));
    let best = null;
    hull.forEach((a, i) => {
      const b = hull[(i + 1) % hull.length];
      const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (!d) return;
      const u = [(b[0] - a[0]) / d, (b[1] - a[1]) / d], v = [-u[1], u[0]];
      let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
      hull.forEach((q) => {
        const s = q[0] * u[0] + q[1] * u[1], t = q[0] * v[0] + q[1] * v[1];
        u0 = Math.min(u0, s); u1 = Math.max(u1, s); v0 = Math.min(v0, t); v1 = Math.max(v1, t);
      });
      const area = (u1 - u0) * (v1 - v0);
      if (!best || area < best.area) best = { area: area, u: u, v: v, u0: u0, u1: u1, v0: v0, v1: v1 };
    });
    if (!best) return null;
    const at = (s, t) => [s * best.u[0] + t * best.v[0], s * best.u[1] + t * best.v[1]];
    const c = [at(best.u0, best.v0), at(best.u1, best.v0), at(best.u1, best.v1), at(best.u0, best.v1)];
    const uLong = best.u1 - best.u0 >= best.v1 - best.v0;
    return { corners: c, long: uLong ? [c[0], c[1]] : [c[1], c[2]], short: uLong ? [c[1], c[2]] : [c[0], c[1]] };
  }

  function buildScene() {
    const r = active && active.result;
    $("tags").replaceChildren();
    scene = null;
    if (!r || !r.px_per_cm) return;
    const q = r.calibration_corners_px;
    let origin = [0, 0], u = [1, 0];
    if (q && q.length === 4) {
      const d = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) || 1;
      origin = q[0];
      u = [(q[1][0] - q[0][0]) / d, (q[1][1] - q[0][1]) / d];
    }
    const tag = (cls, text) => { const t = el("span", "tag " + cls, text); $("tags").appendChild(t); return t; };
    scene = {
      px: r.px_per_cm, origin: origin, u: u, square: q && q.length === 4 ? q : null,
      squareTag: q && q.length === 4 ? tag("scale", fix(sideOf(r), 2) + " cm") : null,
      lengthTag: tag("dim", ""), widthTag: tag("dim", ""),
      leaves: (r.leaves || []).map((lf) => {
        const rings = (lf.outline_px || []).filter((x) => x.length >= 6);
        const all = new Path2D();
        const parts = rings.map((x) => { const y = ringPath(x); all.addPath(y.path); return y; });
        return { data: lf, rings: rings, parts: parts, all: all, tag: tag("", String(lf.leaf_id)), box: lf.bbox };
      }),
    };
    scene.leafArea = new Path2D();
    scene.leaves.forEach((lf) => scene.leafArea.addPath(lf.all));
  }
  const sideOf = () => (measuredWith ? parseFloat(JSON.parse(measuredWith)[1].side) : 2);

  const place = (node, ix, iy, ax, ay, dx, dy) => {
    const X = ix * view.k + view.x + (dx || 0), Y = iy * view.k + view.y + (dy || 0);
    node.style.transform = "translate(" + Math.round(X) + "px," + Math.round(Y) + "px) translate(" + -ax * 100 + "%," + -ay * 100 + "%)";
  };

  let queued = false;
  function draw() { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; paint(); }); } }
  function paint() {
    if (!stage.isConnected) return;             // the window has been closed down by Quit
    const W = stage.clientWidth, H = stage.clientHeight, ratio = dpr();
    if (ink.width !== Math.round(W * ratio) || ink.height !== Math.round(H * ratio)) { ink.width = Math.round(W * ratio); ink.height = Math.round(H * ratio); }
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, W, H);
    img.style.transform = "translate(" + view.x + "px," + view.y + "px) scale(" + view.k + ")";
    img.classList.toggle("pixels", view.k > 3);
    img.style.borderRadius = 10 / view.k + "px";
    $("zoomLevel").textContent = fitted ? "Fit" : Math.round(view.k * 100) + "%";
    const scan = $("scan");
    if (!scan.hidden) Object.assign(scan.style, { left: view.x + "px", top: view.y + "px", width: dims.w * view.k + "px", height: dims.h * view.k + "px" });
    paintScalebar();
    if (scene && active) {
      if ($("togOutlines").checked) raiseLeaves();
      if ($("togGrid").checked) paintGrid(W, H);
      paintLeaves();
    }
    paintRuler();
  }

  const dpr = () => window.devicePixelRatio || 1;

  /** Quieten the paper and give the measured leaves a shadow, so what counts stands off the page. */
  function raiseLeaves() {
    const k = view.k, edge = scene.leafArea;
    const outside = new Path2D(edge);
    outside.rect(0, 0, dims.w, dims.h);
    g.save();
    g.translate(view.x, view.y); g.scale(k, k);
    g.clip(outside, "evenodd");
    if (scene.square) { const keep = new Path2D(); keep.rect(0, 0, dims.w, dims.h); scene.square.forEach((p, i) => (i ? keep.lineTo(p[0], p[1]) : keep.moveTo(p[0], p[1]))); keep.closePath(); g.clip(keep, "evenodd"); }
    g.fillStyle = "rgba(255,255,255," + 0.62 * progress + ")";
    g.fillRect(0, 0, dims.w, dims.h);
    g.shadowColor = "rgba(8,56,33," + 0.42 * progress + ")";
    g.shadowBlur = 20 * dpr(); g.shadowOffsetY = 9 * dpr();
    g.fillStyle = "#0a3d24";
    g.fill(edge, "evenodd");
    g.restore();
  }

  function paintGrid(W, H) {
    const k = view.k, s = scene, v = [-s.u[1], s.u[0]];
    const x0 = -view.x / k, y0 = -view.y / k, x1 = (W - view.x) / k, y1 = (H - view.y) / k;
    let a0 = Infinity, a1 = -Infinity, b0 = Infinity, b1 = -Infinity;
    [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].forEach((c) => {
      const dx = c[0] - s.origin[0], dy = c[1] - s.origin[1];
      const a = (dx * s.u[0] + dy * s.u[1]) / s.px, b = (dx * v[0] + dy * v[1]) / s.px;
      a0 = Math.min(a0, a); a1 = Math.max(a1, a); b0 = Math.min(b0, b); b1 = Math.max(b1, b);
    });
    const at = (a, b) => [(s.origin[0] + (a * s.u[0] + b * v[0]) * s.px) * k + view.x, (s.origin[1] + (a * s.u[1] + b * v[1]) * s.px) * k + view.y];
    const cm = s.px * k, mm = cm >= 60, dark = root.getAttribute("data-theme") === "dark";
    const lines = (step, alpha, width, skip) => {
      g.globalAlpha = alpha * progress; g.lineWidth = width; g.beginPath();
      for (let i = Math.ceil(a0 / step); i * step <= a1; i++) { if (skip && i % skip === 0) continue; const p = at(i * step, b0), q = at(i * step, b1); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); }
      for (let i = Math.ceil(b0 / step); i * step <= b1; i++) { if (skip && i % skip === 0) continue; const p = at(a0, i * step), q = at(a1, i * step); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); }
      g.stroke();
    };
    const all = (f) => {
      if (mm) lines(0.1, f * (0.16 * clamp((cm - 60) / 60, 0, 1) + 0.04), 1, 10);
      if (cm >= 7) lines(1, f * 0.17, 1, 5);
      lines(5, f * 0.34, 1, 0);
    };
    const clipTo = (path) => { g.translate(view.x, view.y); g.scale(k, k); g.clip(path, "evenodd"); g.setTransform(dpr(), 0, 0, dpr(), 0, 0); };
    const apart = $("togOutlines").checked, sheet = new Path2D();
    sheet.rect(0, 0, dims.w, dims.h);
    g.save();                                   // on the bench around the photo
    if (dark) { const out = new Path2D(sheet); out.rect(x0, y0, x1 - x0, y1 - y0); clipTo(out); g.strokeStyle = "#7fd6a4"; all(0.8); g.restore(); g.save(); clipTo(sheet); }
    if (apart) { const off = new Path2D(s.leafArea); off.rect(x0 - 9, y0 - 9, x1 - x0 + 18, y1 - y0 + 18); clipTo(off); }
    g.strokeStyle = "#0b8f4d"; all(1);
    g.restore();
    if (apart) { g.save(); clipTo(s.leafArea); g.strokeStyle = "#fff"; all(1.3); g.restore(); }
    const label = mm ? "1 mm grid" : cm >= 7 ? "1 cm grid" : "5 cm grid";
    if ($("gridLabel").textContent !== label) $("gridLabel").textContent = label;
  }

  function paintLeaves() {
    const k = view.k, on = $("togOutlines").checked;
    g.save();
    g.translate(view.x, view.y); g.scale(k, k);
    g.lineJoin = "round";
    if (scene.square) {
      const q = scene.square;
      const c = [(q[0][0] + q[2][0]) / 2, (q[0][1] + q[2][1]) / 2], out = 1 + (10 / k) / Math.hypot(q[2][0] - q[0][0], q[2][1] - q[0][1]);
      g.beginPath();
      q.forEach((p, i) => { const X = c[0] + (p[0] - c[0]) * out, Y = c[1] + (p[1] - c[1]) * out; if (i) g.lineTo(X, Y); else g.moveTo(X, Y); });
      g.closePath();
      g.strokeStyle = "#2456ff"; g.lineWidth = 2 / k; g.stroke();
      const top = q.reduce((a, b) => (b[1] > a[1] ? b : a));
      place(scene.squareTag, c[0], top[1], 0.5, 0, 0, 10);
    }
    let sel = null;
    if (on && selected !== null) {              // the other leaves step back
      g.fillStyle = "rgba(255,255,255,.5)";
      scene.leaves.forEach((lf) => { if (lf.data.leaf_id !== selected && lf.data.leaf_id !== hovered) g.fill(lf.all, "evenodd"); });
    }
    scene.leaves.forEach((lf, i) => {
      const id = lf.data.leaf_id, isSel = id === selected, isHot = id === hovered;
      if (isSel) sel = lf;
      // One leaf after another while tracing
      const n = scene.leaves.length, span = 1 / (1 + (n - 1) * 0.35);
      const t = progress >= 1 ? 1 : clamp((progress - i * 0.35 * span) / span, 0, 1);
      if (on && t > 0) {
        if (isHot && !isSel) { g.fillStyle = "rgba(255,255,255,.22)"; g.fill(lf.all, "evenodd"); }
        lf.parts.forEach((p) => {
          g.setLineDash(t < 1 ? [p.len * t, p.len * 2] : []);
          g.strokeStyle = "rgba(255,255,255,.92)"; g.lineWidth = (isSel ? 6 : 4.4) / k; g.stroke(p.path);
          g.strokeStyle = "#ff5a36"; g.lineWidth = (isSel ? 3 : 2) / k; g.stroke(p.path);
        });
        g.setLineDash([]);
      }
      lf.tag.hidden = !on || t < 1;
      lf.tag.className = "tag" + (isSel || isHot ? " on" : "");
      const text = isSel || isHot ? "Leaf " + id + ", " + fix(lf.data.area_cm2, 2) + " cm²" : String(id);
      if (lf.tag.textContent !== text) lf.tag.textContent = text;
      place(lf.tag, lf.data.centroid_px[0], lf.data.centroid_px[1], 0.5, 0.5);
    });
    scene.lengthTag.hidden = scene.widthTag.hidden = !(sel && on);
    if (sel && on && sel.rings.length) {
      if (!sel.rect) sel.rect = minRect(sel.rings);
      const r = sel.rect;
      if (r) {
        g.strokeStyle = "#ff5a36"; g.lineWidth = 1.2 / k; g.setLineDash([5 / k, 4 / k]);
        g.beginPath(); r.corners.forEach((c, i) => (i ? g.lineTo(c[0], c[1]) : g.moveTo(c[0], c[1]))); g.closePath(); g.stroke();
        g.setLineDash([]);
        const cx = r.corners.reduce((a, c) => a + c[0], 0) / 4, cy = r.corners.reduce((a, c) => a + c[1], 0) / 4;
        const sq = scene.square, sx = sq && sq.reduce((a, c) => a + c[0], 0) / 4, sy = sq && Math.max(...sq.map((c) => c[1])) + 22 / k;
        const mid = (s) => {                    // use the opposite edge when this one is under the square's label
          const x = (s[0][0] + s[1][0]) / 2, y = (s[0][1] + s[1][1]) / 2;
          return sq && Math.abs(x - sx) * k < 78 && Math.abs(y - sy) * k < 32 ? [2 * cx - x, 2 * cy - y] : [x, y];
        };
        scene.lengthTag.textContent = fix(sel.data.length_cm, 2) + " cm";
        scene.widthTag.textContent = fix(sel.data.width_cm, 2) + " cm";
        place(scene.lengthTag, mid(r.long)[0], mid(r.long)[1], 0.5, 0.5);
        place(scene.widthTag, mid(r.short)[0], mid(r.short)[1], 0.5, 0.5);
      }
    }
    g.restore();
  }

  function paintScalebar() {
    const bar = $("scalebar"), px = active && active.result && active.result.px_per_cm;
    bar.classList.toggle("none", !px);
    $("togGrid").disabled = $("togOutlines").disabled = !px;
    if (!px) { $("scalebarText").textContent = "No scale yet"; return; }
    const cm = px * view.k;
    const len = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50].find((l) => l * cm >= (stage.clientWidth < 560 ? 40 : 56)) || 100;
    $("scalebarLine").style.width = len * cm + "px";
    $("scalebarText").textContent = len < 1 ? len * 10 + " mm" : len + " cm";
  }

  // --- pointer: drag pans, wheel or pinch zooms, a click picks a leaf
  const pointers = new Map();
  let moved = 0;
  const local = (e) => { const r = stage.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  function leafAt(x, y) {
    if (!scene || !$("togOutlines").checked) return null;
    const ix = (x - view.x) / view.k, iy = (y - view.y) / view.k;
    g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
    const hit = scene.leaves.find((lf) => g.isPointInPath(lf.all, ix, iy, "nonzero"));
    g.restore();
    return hit ? hit.data.leaf_id : null;
  }
  stage.addEventListener("pointerdown", (e) => {
    if (!photos.length || e.button > 0 || e.target.closest("button, .dock")) return;
    stage.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, local(e));
    moved = 0; glideId += 1;
  });
  stage.addEventListener("pointermove", (e) => {
    const p = local(e);
    if (!pointers.has(e.pointerId)) {
      if (e.pointerType === "mouse" && !busy) hover(leafAt(p[0], p[1]));
      return;
    }
    const was = pointers.get(e.pointerId);
    if (pointers.size === 2) {
      const other = Array.from(pointers.entries()).find((x) => x[0] !== e.pointerId)[1];
      const d0 = Math.hypot(was[0] - other[0], was[1] - other[1]), d1 = Math.hypot(p[0] - other[0], p[1] - other[1]);
      if (d0 > 0) zoomAt((p[0] + other[0]) / 2, (p[1] + other[1]) / 2, d1 / d0);
      moved = 99;
    } else {
      moved += Math.hypot(p[0] - was[0], p[1] - was[1]);
      if (moved > 4) { stage.classList.add("panning"); fitted = false; setView({ k: view.k, x: view.x + p[0] - was[0], y: view.y + p[1] - was[1] }); }
    }
    pointers.set(e.pointerId, p);
  });
  const lift = (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    stage.classList.remove("panning");
    if (e.type === "pointerup" && moved <= 4) { const p = local(e); select(leafAt(p[0], p[1]), false); }
  };
  stage.addEventListener("pointerup", lift);
  stage.addEventListener("pointercancel", lift);
  stage.addEventListener("pointerleave", () => hover(null));
  stage.addEventListener("wheel", (e) => {
    if (!photos.length) return;
    e.preventDefault();
    const p = local(e);
    zoomAt(p[0], p[1], Math.exp(-clamp(e.deltaY, -120, 120) * (e.ctrlKey ? 0.01 : 0.0022)));
  }, { passive: false });
  const middle = (f) => zoomAt(stage.clientWidth / 2, stage.clientHeight / 2, f);
  $("btnZoomIn").addEventListener("click", () => middle(1.4));
  $("btnZoomOut").addEventListener("click", () => middle(1 / 1.4));
  $("btnZoomFit").addEventListener("click", () => fit(true));
  $("togGrid").addEventListener("change", draw);
  $("togOutlines").addEventListener("change", draw);
  new ResizeObserver(() => { if (photos.length) { if (fitted) view = fitView(); draw(); } }).observe(stage);

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !photos.length || document.querySelector("dialog[open]")) return;
    if (e.target.matches("input[type=number]")) return;
    const pan = (x, y) => { glideId += 1; fitted = false; setView({ k: view.k, x: view.x + x, y: view.y + y }); };
    if (e.key === "+" || e.key === "=") middle(1.4);
    else if (e.key === "-") middle(1 / 1.4);
    else if (e.key === "0") fit(true);
    else if (e.key === "g" && scene) $("togGrid").click();
    else if (e.key === "o" && scene) $("togOutlines").click();
    else if (e.key === "Escape") { if (!$("rulerPanel").hidden) closeRuler(); else if (selected !== null) { select(null); fit(true); } }
    else if (e.target === stage && e.key.startsWith("Arrow")) { e.preventDefault(); pan({ ArrowLeft: 60, ArrowRight: -60 }[e.key] || 0, { ArrowUp: 60, ArrowDown: -60 }[e.key] || 0); }
  });

  function hover(id) {
    if (id === hovered) return;
    hovered = id;
    stage.classList.toggle("over-leaf", id !== null);
    document.querySelectorAll(".leaf-row").forEach((r) => r.classList.toggle("hot", Number(r.dataset.leaf) === id));
    draw();
  }
  function select(id, fromTable) {
    if (!scene) return;
    selected = id;
    paintTable();
    draw();
    const row = id !== null && document.querySelector('.leaf-row[data-leaf="' + id + '"]');
    if (row && !fromTable) row.scrollIntoView({ block: "nearest", behavior: reduced.matches ? "auto" : "smooth" });
    if (row && fromTable) row.querySelector("button").focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ measuring
  setup.addEventListener("submit", (e) => { e.preventDefault(); if (!busy) analyze(manualScale); });
  $("btnStop").addEventListener("click", () => { if (busy) busy.abort(); });

  async function analyze(scale) {
    clearError();
    if (busy || !settingsValid()) return false;
    const batch = usable();
    if (!batch.length) { showError("None of these photos can be measured. Add a JPG, PNG or TIFF of at least 800 × 800 px."); return false; }
    const s = settings();
    const form = new FormData();
    batch.forEach((p) => form.append("files", p.file, p.name));
    form.append("calibration_side_cm", s.side);
    form.append("calibration_color", s.color);
    form.append("lai_mode", s.mode);
    if (s.mode === "mode_1") form.append("ground_area_m2", s.ground);
    if (s.mode === "mode_2") { form.append("num_plants", s.plants); form.append("area_per_plant_m2", s.each); }
    if (scale) form.append("manual_px_per_cm", String(scale));

    const sig = JSON.stringify([batch.map((p) => p.id), s, scale || null]);
    busy = new AbortController();
    const b = $("btnAnalyze"), t0 = performance.now();
    b.hidden = false; b.setAttribute("aria-disabled", "true");
    $("btnStop").hidden = false; $("staleNote").hidden = true; $("scan").hidden = false;
    $("setupFields").inert = true;
    const label = "Analyzing " + (batch.length > 1 ? batch.length + " photos" : "photo");
    const tick = () => { const sec = Math.floor((performance.now() - t0) / 1000); b.textContent = label + (sec >= 3 ? ", " + sec + " s" : "…"); };
    tick();
    const timer = setInterval(tick, 500);
    draw(); say(label);
    let ok = false;
    try {
      const r = await fetch("/api/analyze", { method: "POST", body: form, signal: busy.signal });
      let reply = null;
      try { reply = await r.json(); } catch (e) { /* handled below */ }
      if (!r.ok || !reply || !reply.images) {
        const d = reply && typeof reply.detail === "string" ? reply.detail : "The photos couldn't be measured.";
        showError(d, true);
      } else {
        ok = true;
        response = reply; measuredWith = sig; manualScale = scale || null; saved = false;
        photos.forEach((p) => { p.result = null; });
        batch.forEach((p, i) => { p.result = reply.images[i]; });
      }
    } catch (e) {
      if (e.name !== "AbortError") showError("The analyzer didn't answer. Check that it is still running, then try again.", true);
      else say("Stopped.");
    } finally {
      clearInterval(timer);
      busy = null;
      $("scan").hidden = true; $("setupFields").inert = false;
    }
    if (!ok) { paintRun(); draw(); return false; }
    if (flight) { await flight; flight = null; }

    closeRuler(); openSettings(false);
    const first = batch.find((p) => p.result.needs_manual_scale) || (batch.includes(active) ? active : batch[0]);
    const keep = first === active && !first.result.perspective_corrected ? { v: view, f: fitted } : null;
    show(first);
    if (keep && !keep.f) view = keep.v;         // stay where the person was looking
    paintRun();
    $("panel").querySelector(".panel-scroll").scrollTop = 0;
    reveal();
    const sum = summary();
    if (first.result.needs_manual_scale) say("No square found in " + first.name + ".");
    else say("Measured " + plural(num(sum.total_leaf_count), "leaf", "leaves") + ", " + fix(sum.total_leaf_area_cm2, 2) + " square centimetres.");
    return true;
  }
  const summary = () => (response && response.batch_summary) || {};

  /** Trace the outlines while the total counts up to the same moment. */
  function reveal() {
    const total = num(summary().total_leaf_area_cm2);
    if (!fitted) glide(fitView(), 420);
    fitted = true;
    if (reduced.matches || document.hidden || !scene) { progress = 1; draw(); return; }
    const t0 = performance.now(), ms = 950, out = $("resTotalArea"), mine = response;
    progress = 0;
    (function step(now) {
      if (response !== mine) { progress = 1; return; }
      const t = clamp((now - t0) / ms, 0, 1);
      progress = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      out.textContent = (total * progress).toFixed(2);
      draw();
      if (t < 1) requestAnimationFrame(step); else { progress = 1; out.textContent = total.toFixed(2); }
    })(t0);
  }

  // ------------------------------------------------------------------ results
  const ADVICE = [
    [/possible touching/i, "Some leaves may be touching", "Check the outlines. Leaflets on one stalk set this off too. The total stays the same, only the values per leaf may be wrong."],
    [/cut off by image edge \((\d+)/i, "Leaf cut off by the edge", "Left out of the total. Take the photo again with a white margin all round."],
    [/extra calibration-sized square/i, "A second square was in the photo", "It was left out of the leaf area. Next time keep only one square in the frame."],
    [/file metadata/i, "Scale taken from the file, not from a square", "Good for flatbed scans. For camera photos, set the scale by hand."],
    [/entered manually/i, "Scale set by hand", "The result is only as good as the length you entered."],
    [/camera tilt/i, "Camera was tilted", "Hold it straight above the paper."],
    [/measurements disagree/i, "The square's edges and area disagree", "Check that the square lies flat and is evenly lit."],
    [/low image resolution/i, "Low resolution", "Move closer or use the camera's full size."],
    [/shiny patch/i, "Shiny spots counted as leaf", "White reflections inside a leaf were filled in. Check the outline, and use softer light next time."],
    [/lace-like leaf/i, "Lace-like leaf", "Measured by its outline. The gaps between its veins count as leaf area."],
    [/low contrast/i, "Leaves are hard to tell from the paper", "Use matte white paper and soft even light."],
    [/no leaves detected/i, "No leaves found", "Check that the leaves lie on plain white paper."],
    [/suspicious segmentation/i, "The outline covers most of the photo", "The background was probably read as leaf. Use plain white paper and even light."],
  ];

  function paintResults() {
    const has = Boolean(response);
    $("results").hidden = $("totalCard").hidden = !has;
    $("exportBar").hidden = !has;
    if (!has) return;
    // Without any scale there is no result to show or save, and 0.00 would look like one
    const none = response.images.every((i) => i.needs_manual_scale);
    $("totalCard").hidden = $("exportBar").hidden = none;
    const b = summary(), done = photos.filter((p) => p.result), multi = response.images.length > 1;
    const total = num(b.total_leaf_area_cm2), unc = num(b.total_uncertainty_cm2);
    $("totalLabel").textContent = multi ? "Total leaf area, " + response.images.length + " photos" : "Total leaf area";
    $("resTotalArea").textContent = total.toFixed(2);
    $("resTotalArea").parentNode.classList.toggle("long", total >= 1000);
    const count = num(b.total_leaf_count);
    $("resUncertainty").textContent = "± " + unc.toFixed(2) + " cm²" + (total > 0 ? " (" + ((unc / total) * 100).toFixed(2) + "%)" : "") + ", " + plural(count, "leaf", "leaves");

    const missing = done.filter((p) => p.result.needs_manual_scale), out = $("resLeftOut");
    out.hidden = !multi || !missing.length;
    if (!out.hidden) {
      out.replaceChildren(plural(missing.length, "photo") + " not included, no square found. ");
      const go = el("button", "", "Show"); go.type = "button"; go.addEventListener("click", () => show(missing[0]));
      out.appendChild(go);
    }

    const lai = $("laiBlock");
    if (b.lai !== null && b.lai !== undefined) {
      lai.replaceChildren(el("span", "lai-name", "LAI"), el("b", "", fix(b.lai, 3)),
        el("span", "", "± " + fix(b.lai_uncertainty, 3) + " on " + Number(fix(b.ground_area_m2, 4)) + " m² of ground"));
    } else {
      const add = el("button", "linkish", "Add the ground area to get LAI"); add.type = "button";
      add.addEventListener("click", () => {
        openSettings(true);
        if (radio("lai_mode") === "none") setRadio("lai_mode", "mode_1");
        settingsChanged();
        ($("ground_area_m2").closest(".sub").hidden ? $("num_plants") : $("ground_area_m2")).focus();
      });
      lai.replaceChildren(add);
    }
    const id = encodeURIComponent(response.session_id);
    $("btnExportCsv").href = "/api/export/" + id + "?format=csv";
    $("btnExportXlsx").href = "/api/export/" + id + "?format=xlsx";
    paintCheck(multi);
    paintCuts();
    paintTable();
  }

  function paintCheck(multi) {
    const box = $("checkBlock"), p = active, r = p && p.result;
    const parts = [];
    if (multi || !r) parts.push(el("h3", "", p.name));
    if (!r) {
      parts.push(el("p", "fine", p.problem ? p.problem + "." : "Not measured yet."));
      box.replaceChildren(...parts);
      return;
    }
    if (r.needs_manual_scale) {
      const n = el("div", "nosquare");
      const color = JSON.parse(measuredWith)[1].color, other = color === "blue" ? "red" : "blue";
      n.append(el("h4", "", "No " + color + " square found"), el("p", "", "Without a square there is no scale, so nothing was measured in this photo."));
      const tryOther = el("button", "secondary", "Look for a " + other + " square"); tryOther.type = "button";
      tryOther.addEventListener("click", () => { setRadio("calibration_color", other); settingsChanged(); analyze(manualScale); });
      const hand = el("button", "secondary", "Set the scale by hand"); hand.type = "button"; hand.id = "btnByHand";
      hand.addEventListener("click", openRuler);
      const guide = el("button", "linkish", "How to photograph"); guide.type = "button";
      guide.addEventListener("click", openGuide);
      n.append(tryOther, hand, guide);
      parts.push(n);
      box.replaceChildren(...parts);
      return;
    }
    const level = { HIGH: 3, MEDIUM: 2 }[r.confidence] || 1;
    const conf = el("div", "conf"), marks = el("span", "conf-marks");
    marks.setAttribute("aria-hidden", "true");
    for (let i = 1; i <= 3; i++) marks.appendChild(el("i", i <= level ? "f" : ""));
    const how = { calibration_square: "from the square", dpi_metadata: "from the file", manual: "set by hand" }[r.calibration_method] || "";
    conf.append(marks, el("strong", "", ["", "Low", "Medium", "High"][level] + " confidence"),
      el("p", "", "Scale " + how + ", " + fix(r.px_per_cm, 2) + " px/cm" + (r.perspective_corrected ? ". Camera tilt was corrected." : "")));
    parts.push(conf);
    if ((r.warnings || []).length) {
      const ul = el("ul", "warns");
      r.warnings.forEach((w) => {
        const a = ADVICE.find((x) => x[0].test(w)), li = el("li"), d = el("details"), h = el("summary");
        h.append(icon("i-warn"), el("span", "", a ? a[1] : w.charAt(0).toUpperCase() + w.slice(1)), icon("i-chev"));
        h.title = w;
        d.append(h, el("p", "", a ? a[2] : w));
        li.appendChild(d);
        ul.appendChild(li);
      });
      parts.push(ul);
    }
    if (r.calibration_method !== "calibration_square") {
      const again = el("button", "linkish", "Set the scale by hand"); again.type = "button"; again.id = "btnByHand";
      again.addEventListener("click", openRuler);
      parts.push(again);
    }
    box.replaceChildren(...parts);
  }

  /** Cut one leaf out of the photo along its measured outline. `span` is the photo width shown across the box. */
  function cutout(c, lf, size, span) {
    const ratio = dpr(), path = scene && scene.leaves.find((x) => x.data === lf);
    c.width = c.height = Math.round(size * ratio);
    c.style.width = c.style.height = size + "px";
    if (!path || !img.complete || !img.naturalWidth) return;
    const q = c.getContext("2d"), f = (c.width * 0.94) / span, b = lf.bbox;
    q.imageSmoothingQuality = "high";
    q.setTransform(f, 0, 0, f, c.width / 2 - (b[0] + b[2] / 2) * f, c.height / 2 - (b[1] + b[3] / 2) * f);
    q.clip(path.all, "evenodd");
    const nx = img.naturalWidth / dims.w, ny = img.naturalHeight / dims.h;
    q.drawImage(img, b[0] * nx, b[1] * ny, b[2] * nx, b[3] * ny, b[0], b[1], b[2], b[3]);
  }
  function paintCuts() {
    const leaves = (active && active.result && active.result.leaves) || [], c = $("heroLeaf");
    c.hidden = !leaves.length;
    if (!leaves.length) return;
    const big = leaves.reduce((a, b) => (b.area_px > a.area_px ? b : a));
    cutout(c, big, 250, Math.max(big.bbox[2], big.bbox[3]));
    // Slide it right until it clears the unit after the finished total
    const value = $("resTotalArea"), shown = value.textContent, card = $("totalCard").getBoundingClientRect();
    if (!response || !card.width) return paintTable();
    value.textContent = num(summary().total_leaf_area_cm2).toFixed(2);
    const free = card.right - value.parentNode.lastElementChild.getBoundingClientRect().right - 8;
    value.textContent = shown;
    const f = 235 / Math.max(big.bbox[2], big.bbox[3]) * (parseFloat(getComputedStyle(c).zoom) || 1);
    const half = 0.45 * f * (big.bbox[2] * 0.93 + big.bbox[3] * 0.37);        // half its width when turned by 22 degrees
    c.style.translate = Math.max(0, Math.round(half - free + 37)) + "px 0";
    paintTable();
  }
  img.addEventListener("load", paintCuts);

  function paintTable() {
    const r = active && active.result, leaves = (r && r.leaves) || [];
    $("leavesBlock").hidden = !leaves.length;
    if (!leaves.length) return;
    $("leafCaption").textContent = "Per-leaf measurements for " + active.name;
    document.querySelectorAll("#leafTable th").forEach((th) => {
      if (th.firstElementChild.dataset.sort === sort.key) th.setAttribute("aria-sort", sort.dir > 0 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
    // All silhouettes share one scale, so small leaves look small
    const biggest = Math.max(...leaves.map((l) => Math.max(l.bbox[2], l.bbox[3])));
    const rows = [];
    leaves.slice().sort((a, b) => (a[sort.key] - b[sort.key]) * sort.dir).forEach((lf) => {
      const on = lf.leaf_id === selected;
      const tr = el("tr", "leaf-row" + (on ? " on" : ""));
      tr.dataset.leaf = lf.leaf_id;
      const first = el("td"), b = el("button", "leaf-pick");
      b.type = "button"; b.setAttribute("aria-expanded", String(on));
      const s = el("canvas", "leaf-cut");
      s.setAttribute("aria-hidden", "true");
      cutout(s, lf, 46, biggest);
      const name = el("span", "", "Leaf " + lf.leaf_id);
      if (lf.is_possible_touching) name.appendChild(el("span", "flag", "Check"));
      b.append(s, name);
      first.appendChild(b);
      tr.append(first, el("td", "", fix(lf.area_cm2, 2)), el("td", "", fix(lf.length_cm, 2)), el("td", "", fix(lf.width_cm, 2)));
      tr.addEventListener("click", () => select(on ? null : lf.leaf_id, true));
      tr.addEventListener("pointerenter", () => hover(lf.leaf_id));
      tr.addEventListener("pointerleave", () => hover(null));
      rows.push(tr);
      if (on) {
        const more = el("tr", "leaf-more"), td = el("td"), dl = el("dl");
        td.colSpan = 4;
        [["Perimeter", fix(lf.perimeter_cm, 2) + " cm"],
          ["Aspect ratio", num(lf.width_cm) > 0 ? (lf.length_cm / lf.width_cm).toFixed(2) : "n/a"],
          ["Solidity", fix(lf.solidity, 3)],
          ["Pixels", Math.round(num(lf.area_px)).toLocaleString("en")],
          ["Centroid (x, y)", fix(lf.centroid_px[0], 1) + ", " + fix(lf.centroid_px[1], 1) + " px"],
          ["Outline", lf.is_possible_touching ? "Possible touching" : "Measured"],
        ].forEach((x) => dl.append(el("dt", "", x[0]), el("dd", "", x[1])));
        const near = el("button", "linkish", "Zoom to this leaf"); near.type = "button";
        near.addEventListener("click", () => glide(fitView({ x: lf.bbox[0], y: lf.bbox[1], w: lf.bbox[2], h: lf.bbox[3] })));
        td.append(dl, near);
        more.appendChild(td);
        rows.push(more);
      }
    });
    $("leafTableBody").replaceChildren(...rows);
  }
  document.querySelectorAll("#leafTable th button").forEach((b) => b.addEventListener("click", () => {
    const k = b.dataset.sort;
    sort = sort.key === k ? { key: k, dir: -sort.dir } : { key: k, dir: k === "leaf_id" ? 1 : -1 };
    paintTable();
  }));

  // ------------------------------------------------------------------ setting the scale on the photo itself
  let ends = null;              // two points in photo pixels
  const ends$ = [$("rulerA"), $("rulerB")];
  function openRuler() {
    ends = [[dims.w * 0.3, dims.h * 0.5], [dims.w * 0.7, dims.h * 0.5]];
    $("rulerPanel").hidden = false; $("checkBlock").hidden = true;
    ends$.forEach((b) => { b.hidden = false; });
    $("rulerError").hidden = true;
    fit(true); rulerChanged();
    $("rulerPanel").scrollIntoView({ block: "nearest" });
    $("rulerA").focus({ preventScroll: true });
  }
  function closeRuler() {
    if (!ends) return;
    ends = null;
    $("rulerPanel").hidden = true; $("checkBlock").hidden = false;
    ends$.forEach((b) => { b.hidden = true; });
    draw();
  }
  function rulerChanged() {
    const cm = parseFloat($("rulerLength").value);
    if (cm > 0) $("manual_px_per_cm").value = (Math.hypot(ends[0][0] - ends[1][0], ends[0][1] - ends[1][1]) / cm).toFixed(2);
    $("rulerError").hidden = true;
    draw();
  }
  function paintRuler() {
    if (!ends) return;
    const p = ends.map((e) => [e[0] * view.k + view.x, e[1] * view.k + view.y]);
    [["#fff", 6], ["#2456ff", 3]].forEach((s) => { g.strokeStyle = s[0]; g.lineWidth = s[1]; g.beginPath(); g.moveTo(p[0][0], p[0][1]); g.lineTo(p[1][0], p[1][1]); g.stroke(); });
    ends$.forEach((b, i) => { b.style.transform = "translate(" + p[i][0] + "px," + p[i][1] + "px)"; });
  }
  ends$.forEach((b, i) => {
    let grab = null;
    b.addEventListener("pointerdown", (e) => { const p = local(e); grab = [ends[i][0] * view.k + view.x - p[0], ends[i][1] * view.k + view.y - p[1]]; b.setPointerCapture(e.pointerId); });
    b.addEventListener("pointermove", (e) => {
      if (!grab) return;
      const p = local(e);
      ends[i] = [clamp((p[0] + grab[0] - view.x) / view.k, 0, dims.w), clamp((p[1] + grab[1] - view.y) / view.k, 0, dims.h)];
      rulerChanged();
    });
    ["pointerup", "pointercancel"].forEach((t) => b.addEventListener(t, () => { grab = null; }));
    b.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!d) return;
      e.preventDefault(); e.stopPropagation();
      const step = (e.shiftKey ? 20 : 1) / view.k;
      ends[i] = [clamp(ends[i][0] + d[0] * step, 0, dims.w), clamp(ends[i][1] + d[1] * step, 0, dims.h)];
      rulerChanged();
    });
  });
  $("rulerLength").addEventListener("input", rulerChanged);
  $("btnRulerCancel").addEventListener("click", () => { closeRuler(); const b = $("btnByHand"); if (b) b.focus(); });
  $("btnRerunManual").addEventListener("click", () => {
    const v = parseFloat($("manual_px_per_cm").value);
    if (!(v > 0)) { $("rulerError").textContent = "Enter the length in cm, or a scale in px/cm."; $("rulerError").hidden = false; $("rulerLength").focus(); return; }
    analyze(v);
  });

  // ------------------------------------------------------------------ taking the results away
  async function download(link, label) {
    const lbl = link.querySelector(".lbl"), was = lbl.textContent;
    try {
      const r = await fetch(link.href);
      if (!r.ok) throw new Error();
      const name = (/filename="([^"]+)"/.exec(r.headers.get("content-disposition") || "") || [])[1] || "leaf_area_results";
      const url = URL.createObjectURL(await r.blob());
      const a = el("a"); a.href = url; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      saved = true;
      lbl.textContent = "Downloaded"; say(name + " downloaded.");
    } catch (e) {
      showError("The " + label + " file couldn't be saved. Press Analyze again if the app was restarted.", true);
    }
    setTimeout(() => { lbl.textContent = was; }, 2200);
  }
  $("btnExportCsv").addEventListener("click", (e) => { e.preventDefault(); if (/^Downloaded/.test(e.currentTarget.textContent.trim())) return; download(e.currentTarget, "CSV"); });
  $("btnExportXlsx").addEventListener("click", (e) => { e.preventDefault(); if (/^Downloaded/.test(e.currentTarget.textContent.trim())) return; download(e.currentTarget, "Excel"); });

  $("btnCopySummary").addEventListener("click", () => {
    if (!response) return;
    const b = summary(), one = response.images.length === 1 ? response.images[0] : null, btn = $("btnCopySummary");
    const lines = [
      "LeafArea & LAI Analyzer v" + version,
      one ? "File: " + one.filename : "Files: " + response.images.map((i) => i.filename).join(", "),
      "Total Leaf Area: " + fix(b.total_leaf_area_cm2, 2) + " ± " + fix(b.total_uncertainty_cm2, 2) + " cm²",
      "Number of Leaves: " + num(b.total_leaf_count),
      "LAI: " + (b.lai !== null && b.lai !== undefined ? fix(b.lai, 3) : "N/A (Leaf area only)"),
      "Scale: " + response.images.map((i) => (i.px_per_cm ? fix(i.px_per_cm, 2) + " px/cm (" + i.calibration_method + ")" : "Uncalibrated")).join(", "),
      "Confidence: " + b.overall_confidence,
    ];
    navigator.clipboard.writeText(lines.join("\n")).then(
      () => { btn.querySelector("use").setAttribute("href", "#i-ok"); btn.title = "Copied"; say("Summary copied."); },
      () => { showError("The summary couldn't be copied. Your browser blocked the clipboard."); },
    ).finally(() => setTimeout(() => { btn.querySelector("use").setAttribute("href", "#i-copy"); btn.title = "Copy summary"; }, 1800));
  });

  settingsChanged();
})();
