/* CDSCO PDF OCR – browser app. Everything runs in this tab: PDF.js renders the pages, the user's own model
 * server (LM Studio / Ollama) reads them, results are kept in this browser's IndexedDB.
 * Logic shared with the tests lives in core.js (window.Core).
 */
(() => {
  "use strict";
  const C = window.Core;
  const $ = (s, el = document) => el.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmtDate = iso => { if (!iso) return ""; const [y, m, d] = iso.split("-"); return `${+d} ${MONTHS[+m - 1]} ${y}`; };
  const fmtDur = s => s == null ? "" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const STATUS = { queued: ["Waiting", "run"], running: ["Reading", "run"], done: ["Done", "ok"], failed: ["Stopped", "bad"],
                   paused: ["Paused", "warn"], cancelled: ["Cancelled", "warn"] };
  const ICONS = {
    doc: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    plug: '<path d="M9 2v6M15 2v6M7 8h10v4a5 5 0 0 1-10 0zM12 17v5"/>',
    play: '<path d="M7 4.5v15l12-7.5z"/>',
    stack: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    read: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
    translate: '<path d="M4 5h8M8 3v2M6 5c0 4 3 7 6 8M10 5c0 4-3 7-6 8"/><path d="M13 21l4-9 4 9M14.5 18h5"/>',
    spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17l.7 1.8 1.8.7-1.8.7L19 22l-.7-1.8-1.8-.7 1.8-.7z"/>',
    db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    hash: '<path d="M5 9h14M5 15h14M10 3L8 21M16 3l-2 18"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
    pages: '<path d="M8 3h9a2 2 0 0 1 2 2v12"/><rect x="4" y="7" width="12" height="14" rx="2"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    list: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.5M4.5 12h.5M4.5 18h.5"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18.5 20a6.5 6.5 0 0 0-2.5-5"/>',
    box: '<path d="M21 8l-9-5-9 5 9 5z"/><path d="M3 8v8l9 5 9-5V8M12 13v8"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    task: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12l3 3 5-6"/>',
    scale: '<path d="M12 3v18M7 21h10M5 7h14M5 7l-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    text: '<path d="M4 6h16M4 10h16M4 14h10M4 18h7"/>',
    shield: '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    download: '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"/>',
  };
  const icon = (n, cls = "i") => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
  document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML = icon(el.dataset.icon) + el.innerHTML);

  const RENDER_DPI = 300, STRIP_WIDTH = 1600, MAX_STRIP_H = 1400, DISPLAY_WIDTH = 1150, RETRIES = 3;

  if (window.pdfjsLib) pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

  // ---------- storage ----------
  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private mode: keep in memory */ } },
  };
  let dbp = null;
  function db() {
    dbp ||= new Promise((resolve, reject) => {
      const req = indexedDB.open("cdsco-ocr", 1);
      req.onupgradeneeded = () => {
        const d = req.result;
        d.createObjectStore("jobs", { keyPath: "id" });
        d.createObjectStore("files", { keyPath: "id" });
        d.createObjectStore("pages", { keyPath: "key" }).createIndex("jobId", "jobId");
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbp;
  }
  async function tx(storeName, mode, fn) {
    const d = await db();
    return new Promise((resolve, reject) => {
      const t = d.transaction(storeName, mode);
      const result = fn(t.objectStore(storeName));
      t.oncomplete = () => resolve(result?.result ?? result);
      t.onerror = () => reject(t.error);
      t.onabort = () => reject(t.error || new Error("Storage is full or blocked in this browser."));
    });
  }
  const putJob = job => tx("jobs", "readwrite", s => s.put(job));
  const getJob = id => tx("jobs", "readonly", s => s.get(id));
  const allJobs = () => tx("jobs", "readonly", s => s.getAll());
  const putPage = p => tx("pages", "readwrite", s => s.put(p));
  const jobPages = async id => (await tx("pages", "readonly", s => s.index("jobId").getAll(id))).sort((a, b) => a.page - b.page);
  const getFile = id => tx("files", "readonly", s => s.get(id));
  async function deleteJob(id) {
    const pages = await jobPages(id);
    await tx("pages", "readwrite", s => pages.forEach(p => s.delete(p.key)));
    await tx("files", "readwrite", s => s.delete(id));
    await tx("jobs", "readwrite", s => s.delete(id));
  }

  // ---------- model server ----------
  let server = store.get("ocr.server"); // {url, api, base, model, models, context}
  function setPill(ok, text, title = "") {
    const pill = $("#connpill");
    pill.className = "status " + (ok === true ? "ok" : ok === false ? "bad" : "");
    pill.textContent = text; pill.title = title;
  }
  function showModels() {
    if (!server) return;
    $("#llmurl").value = server.url;
    $("#modelrow").hidden = false;
    $("#modelsel").innerHTML = server.models.map(m => `<option ${m === server.model ? "selected" : ""}>${esc(m)}</option>`).join("");
    $("#ctxnote").textContent = `${server.api === "openai" ? "LM Studio / OpenAI API" : "Ollama"} · context ${server.context.toLocaleString()} tokens`;
  }
  async function connect(url, quiet = false) {
    const m = $("#urlmsg");
    if (!quiet) { m.className = "msg"; m.textContent = "Connecting…"; }
    try {
      const info = await C.detectServer(url);
      if (!info.models.length) throw new Error("The server answers but has no model loaded.");
      const model = server?.model && info.models.includes(server.model) ? server.model
        : info.models.find(x => /vl|vision|qwen3|gemma|llava|pixtral/i.test(x)) || info.models[0];
      server = { url: info.base, api: info.api, base: info.base, model, models: info.models, context: info.context };
      store.set("ocr.server", server);
      showModels();
      setPill(true, `AI model connected · ${model}`);
      m.className = "msg ok"; m.textContent = `Connected to ${model}.`;
      if (!quiet) toggleSettings(false);
      return true;
    } catch (e) {
      setPill(false, "AI model not reachable", e.message);
      m.className = "msg err"; m.textContent = e.message;
      toggleSettings(true);
      return false;
    }
  }
  function toggleSettings(show) {
    const s = $("#settings");
    s.hidden = show === undefined ? !s.hidden : !show;
    $("#settingsbtn").setAttribute("aria-expanded", String(!s.hidden));
  }
  $("#settingsbtn").onclick = () => toggleSettings();
  $("#connectbtn").onclick = () => connect($("#llmurl").value);
  $("#llmurl").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); connect($("#llmurl").value); } });
  $("#modelsel").onchange = () => { server.model = $("#modelsel").value; store.set("ocr.server", server); setPill(true, `AI model connected · ${server.model}`); };

  // ---------- OCR engine ----------
  const work = { running: false, abort: null, cancelId: null };

  async function withRetries(label, fn, onNote) {
    for (let attempt = 1; ; attempt++) {
      try { return await fn(); }
      catch (e) {
        if (e.name === "AbortError" || e instanceof C.CutOff || attempt >= RETRIES) throw e;
        onNote(`${label}: problem (${e.message.slice(0, 80)}…), retrying in ${15 * attempt} s`);
        await sleep(15000 * attempt);
      }
    }
  }

  function canvasOf(w, h) { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; }
  const toBlob = (c, type, q) => new Promise(r => c.toBlob(r, type, q));

  async function readPage(job, pdf, n, note) {
    const page = await pdf.getPage(n);
    const vp = page.getViewport({ scale: RENDER_DPI / 72 });
    const full = canvasOf(Math.round(vp.width), Math.round(vp.height));
    const fctx = full.getContext("2d", { willReadFrequently: true });
    fctx.fillStyle = "#fff"; fctx.fillRect(0, 0, full.width, full.height);
    await page.render({ canvasContext: fctx, viewport: vp }).promise;
    const data = fctx.getImageData(0, 0, full.width, full.height).data;
    const ink = new Array(full.height).fill(0);
    for (let y = 0; y < full.height; y++) {
      let dark = 0, i = y * full.width * 4;
      for (let x = 0; x < full.width; x++, i += 4) if (0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2] < 128) dark++;
      ink[y] = dark;
    }
    const scale = STRIP_WIDTH / full.width;
    const cuts = C.stripCuts(ink, Math.floor(MAX_STRIP_H / scale));
    const texts = [];
    for (let i = 0; i < cuts.length; i++) {
      const [a, b] = cuts[i];
      const strip = canvasOf(STRIP_WIDTH, Math.max(1, Math.round((b - a) * scale)));
      strip.getContext("2d").drawImage(full, 0, a, full.width, b - a, 0, 0, strip.width, strip.height);
      const b64 = strip.toDataURL("image/png").split(",")[1];
      note(`Reading page ${n}${cuts.length > 1 ? ` (part ${i + 1} of ${cuts.length})` : ""}`);
      texts.push((await withRetries(`Page ${n}`, () => C.streamChat(server, C.OCR_PROMPT, { image: b64, signal: work.abort.signal }), note)).trim());
    }
    const small = canvasOf(DISPLAY_WIDTH, Math.round(full.height * DISPLAY_WIDTH / full.width));
    small.getContext("2d").drawImage(full, 0, 0, small.width, small.height);
    const image = await toBlob(small, "image/jpeg", 0.75);
    full.width = full.height = 0; // free memory before the next page
    page.cleanup();
    return { text: texts.join("\n") + "\n", image };
  }

  async function processJob(job) {
    const note = msg => { job.note = msg; putJob(job); if (state.jobId === job.id) refresh(); };
    job.status = "running"; job.error = ""; job.stage = "reading";
    await putJob(job);
    const file = await getFile(job.id);
    const pdf = await pdfjsLib.getDocument({ data: await file.blob.arrayBuffer() }).promise;
    for (const n of job.pages) {
      if (work.cancelId === job.id) { job.status = "cancelled"; job.current = null; job.note = ""; await putJob(job); return; }
      if (job.done.includes(n)) continue;
      job.current = n; note(`Reading page ${n}`);
      const t0 = performance.now();
      try {
        const { text, image } = await readPage(job, pdf, n, note);
        let translation = null;
        if (C.needsTranslation(text)) {
          note(`Translating page ${n} from Hindi`);
          translation = (await withRetries(`Translation of page ${n}`, () => C.streamChat(server, C.TRANSLATE_PROMPT(text), { signal: work.abort.signal }), note)).trim();
        }
        await putPage({ key: `${job.id}:${n}`, jobId: job.id, page: n, text, translation, hindiShare: C.hindiShare(text),
                        seconds: (performance.now() - t0) / 1000, image });
        job.done.push(n); job.seconds[n] = (performance.now() - t0) / 1000;
        await putJob(job);
      } catch (e) {
        if (e.name === "AbortError") { job.status = "cancelled"; job.current = null; job.note = ""; await putJob(job); return; }
        if (e.message === C.NETWORK_HELP || e instanceof C.CutOff || /model server/i.test(e.message)) {
          job.status = "failed"; job.current = null; job.note = "";
          job.error = `Stopped on page ${n}: ${e.message} Press Resume when the model is available again.`;
          await putJob(job); return;
        }
        job.failed[n] = e.message; await putJob(job); // a broken page should not stop the document
      }
    }
    job.current = null;
    const pages = await jobPages(job.id);
    if (pages.length && !job.summary) {
      job.stage = "summary"; note("Writing the summary");
      try {
        const t0 = performance.now();
        const english = pages.map(p => ({ page: p.page, text: p.translation || p.text }));
        const s = await C.summarise(english, (prompt, schema) =>
          withRetries("Summary", () => C.streamChat(server, prompt, { schema, signal: work.abort.signal }), note),
          C.chunkCharsFor(server.context), note);
        s._unverified = C.verify(s, pages.map(p => p.text + "\n" + (p.translation || "")).join("\n"));
        s._pages_covered = pages.map(p => p.page);
        s._pages_missing = job.pages.filter(n => !s._pages_covered.includes(n));
        s._seconds = (performance.now() - t0) / 1000;
        job.summary = s;
      } catch (e) {
        if (e.name === "AbortError") { job.status = "cancelled"; job.note = ""; await putJob(job); return; }
        job.status = "failed"; job.note = "";
        job.error = `All pages are read, but the summary could not be written: ${e.message} Press Resume to try again.`;
        await putJob(job); return;
      }
    }
    job.status = "done"; job.stage = "done"; job.note = "";
    await putJob(job);
  }

  async function runQueue() {
    if (work.running) return;
    work.running = true;
    let lock = null;
    try { lock = await navigator.wakeLock?.request("screen"); } catch (e) { /* optional */ }
    try {
      for (;;) {
        const next = (await allJobs()).filter(j => j.status === "queued").sort((a, b) => a.created.localeCompare(b.created))[0];
        if (!next) break;
        if (!server) { next.status = "failed"; next.error = "Connect a model server first (Model settings), then press Resume."; await putJob(next); continue; }
        work.abort = new AbortController(); work.cancelId = null;
        try { await processJob(next); }
        catch (e) { next.status = "failed"; next.error = e.message; next.current = null; await putJob(next); }
        if (state.jobId === next.id) refresh(true);
        loadHistory();
      }
    } finally { work.running = false; lock?.release?.().catch(() => {}); }
  }

  function parsePages(spec, count) {
    spec = (spec || "").trim();
    if (!spec) return Array.from({ length: count }, (_, i) => i + 1);
    const out = new Set();
    for (const part of spec.split(",").map(s => s.trim()).filter(Boolean)) {
      const m = part.match(/^(\d+)\s*-\s*(\d+)$|^(\d+)$/);
      if (!m) throw new Error(`Cannot read page range “${part}”. Use e.g. 1-3, 7`);
      const a = +(m[1] || m[3]), b = +(m[2] || m[3]);
      if (a < 1 || b > count || a > b) throw new Error(`Pages must be between 1 and ${count}.`);
      for (let i = a; i <= b; i++) out.add(i);
    }
    return [...out].sort((x, y) => x - y);
  }

  // ---------- upload ----------
  const drop = $("#drop"), fileInput = $("#pdf");
  fileInput.onchange = () => {
    const f = fileInput.files[0];
    drop.classList.toggle("has", !!f);
    $("#dropTitle").textContent = f ? f.name : "Drop a PDF here";
    $("#pdfname").textContent = f ? `${(f.size / 1048576).toFixed(1)} MB · click to choose another` : "or click to choose a file";
  };
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => { if (e.dataTransfer.files.length) { fileInput.files = e.dataTransfer.files; fileInput.onchange(); } });

  $("#upload").onsubmit = async e => {
    e.preventDefault();
    const m = $("#uploadmsg"), f = fileInput.files[0];
    const fail = msg => { m.className = "msg err"; m.textContent = msg; };
    if (!f) return fail("Choose a PDF file first.");
    if (!/\.pdf$/i.test(f.name) && f.type !== "application/pdf") return fail("Only PDF files can be used.");
    if (!server) { toggleSettings(true); return fail("Connect your model server first (Model settings above)."); }
    $("#startbtn").disabled = true; m.className = "msg"; m.textContent = "Opening the PDF…";
    try {
      let count;
      try { count = (await pdfjsLib.getDocument({ data: await f.arrayBuffer() }).promise).numPages; }
      catch (err) { throw new Error("This file could not be opened as a PDF."); }
      const pages = parsePages($("#pages").value, count);
      const id = crypto.randomUUID ? crypto.randomUUID() : String(Date.now());
      const job = { id, filename: f.name, created: new Date().toISOString(), pageCount: count, pages, done: [], failed: {},
                    seconds: {}, status: "queued", stage: "reading", note: "", error: "", current: null, model: server.model, summary: null };
      await tx("files", "readwrite", s => s.put({ id, blob: f }));
      await putJob(job);
      m.className = "msg ok"; m.textContent = `Started: ${pages.length} page${pages.length > 1 ? "s" : ""}.`;
      fileInput.value = ""; fileInput.onchange(); $("#pages").value = "";
      await loadHistory(); openJob(id);
      runQueue();
    } catch (err) { fail(err.name === "QuotaExceededError" ? "This browser has no storage space left. Delete old documents first." : err.message); }
    finally { $("#startbtn").disabled = false; }
  };

  // ---------- history ----------
  async function loadHistory() {
    const jobs = (await allJobs().catch(() => [])).sort((a, b) => b.created.localeCompare(a.created));
    $("#history").innerHTML = jobs.length ? jobs.map(j => {
      const [label, cls] = STATUS[j.status] || [j.status, ""];
      const pct = j.pages.length ? Math.round(100 * j.done.length / j.pages.length) : 0;
      return `<button class="hist" type="button" data-job="${j.id}" aria-current="${j.id === state.jobId}">
        <span class="di">${icon("doc")}</span>
        <span class="n" title="${esc(j.filename)}">${esc(j.filename)}</span>
        <span class="s"><span class="badge ${cls}">${label}</span><span>${j.done.length}/${j.pages.length} pages</span>
          <span>${esc(new Date(j.created).toLocaleDateString([], { day: "numeric", month: "short" }))}</span></span>
        <span class="mini ${cls}"><i style="width:${pct}%"></i></span></button>`;
    }).join("") : '<p class="none">No documents yet. Your uploads appear here.</p>';
  }

  // ---------- document view ----------
  const state = { jobId: null, job: null, pages: [], showText: false, lang: "en", scans: new Set(), urls: {}, confirmDelete: false, timer: null };

  async function openJob(id) {
    Object.values(state.urls).forEach(u => URL.revokeObjectURL(u));
    Object.assign(state, { jobId: id, showText: false, scans: new Set(), urls: {}, confirmDelete: false });
    store.set("ocr.lastJob", id);
    await refresh(true);
    loadHistory();
  }

  async function refresh(force = false) {
    clearTimeout(state.timer);
    if (!state.jobId) return;
    const job = await getJob(state.jobId);
    if (!job) { state.jobId = null; $("#doc").innerHTML = ""; return; }
    const changed = force || JSON.stringify([job.status, job.done.length, job.note, job.error, !!job.summary]) !==
      JSON.stringify([state.job?.status, state.job?.done.length, state.job?.note, state.job?.error, !!state.job?.summary]);
    state.job = job;
    if (changed) { state.pages = await jobPages(job.id); render(); }
    if (job.status === "running" || job.status === "queued") state.timer = setTimeout(() => refresh(), 2000);
  }

  const imgUrl = p => (state.urls[p.page] ||= URL.createObjectURL(p.image));
  const chipList = (items, cls = "") => items?.length ? `<div class="chips">${items.map(x => `<span class="chip ${cls}">${esc(x)}</span>`).join("")}</div>` : '<span class="none">None found</span>';
  const plainList = (items, empty = "Not stated") => items?.length ? `<ul class="plain">${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : `<span class="none">${empty}</span>`;
  const pageRefs = pages => (pages || []).filter(n => n > 0).map(n => `<button type="button" class="pref" data-goto="${n}" title="Open page ${n} in the full text">p.${n}</button>`).join("");

  function eta(job) {
    const secs = Object.values(job.seconds);
    const left = job.pages.length - job.done.length - Object.keys(job.failed).length;
    return secs.length && left > 0 ? secs.reduce((a, b) => a + b, 0) / secs.length * left : null;
  }

  function progressText(job) {
    const total = job.pages.length, done = job.done.length;
    if (job.status === "queued") return "Waiting to start";
    if (job.status === "running" && job.stage === "summary") return job.note || "Writing the summary";
    if (job.status === "running") { const e = eta(job); return `${job.note || "Starting"} · ${done} of ${total} pages done${e ? ` · about ${fmtDur(e)} left` : ""}`; }
    if (job.status === "done") return `Finished · ${done} of ${total} pages read`;
    const failed = Object.keys(job.failed).length;
    return `${done} of ${total} pages read${failed ? ` · ${failed} could not be read` : ""}`;
  }

  function steps(job, pages) {
    const total = job.pages.length, done = job.done.length, failed = Object.keys(job.failed).length;
    const readDone = done + failed >= total;
    const stopped = ["failed", "cancelled", "paused"].includes(job.status);
    const translating = /translat/i.test(job.note || "");
    const hindi = pages.filter(p => p.translation).length;
    const ai = job.summary;
    const s = [
      { ic: "read", t: "Read pages", cls: readDone ? "done" : stopped && job.stage !== "summary" ? "error" : job.status === "running" && !translating ? "active" : "",
        d: readDone ? `${done} of ${total} pages${failed ? `, ${failed} failed` : ""}` : job.current ? `Page ${job.current} · ${done} of ${total} done` : `${done} of ${total} done` },
      { ic: "translate", t: "Translate Hindi", cls: translating ? "active" : readDone || hindi ? "done" : "",
        d: translating ? job.note : hindi ? `${hindi} page${hindi > 1 ? "s" : ""} translated` : readDone ? "No Hindi pages" : "As Hindi pages appear" },
      { ic: "spark", t: "Summarise", cls: ai ? "done" : job.stage === "summary" ? (stopped ? "error" : "active") : "",
        d: ai ? `All ${ai._pages_covered?.length ?? ""} pages` : job.stage === "summary" ? (job.note || "Writing…") : "After the last page" },
    ];
    return `<ol class="steps steps3">${s.map(x => `<li class="step ${x.cls}"><span class="dot">${icon(x.cls === "done" ? "check" : x.cls === "error" ? "x" : x.ic)}</span>
      <b>${x.t}</b><span title="${esc(x.d)}">${esc(x.d)}</span></li>`).join("")}</ol>`;
  }

  function summaryCard(job, pages) {
    const ai = job.summary;
    if (!ai) {
      const total = job.pages.length;
      const stopped = ["failed", "cancelled", "paused"].includes(job.status);
      return `<section class="card"><p class="eyebrow">${icon("spark")}Regulation summary</p><div class="waiting"><span class="wi">${icon(stopped ? "alert" : "clock")}</span>
        <span>${stopped ? "The summary has not been written yet. Press <b>Resume</b> above to finish the document."
          : job.stage === "summary" ? esc(job.note || "Writing the summary…")
          : `The summary is written after all ${total} page${total > 1 ? "s are" : " is"} read, so it covers the whole document. ${job.done.length} of ${total} read so far.`}</span></div></section>`;
    }
    const unv = new Set(ai._unverified || []);
    const flag = v => unv.has(v) ? `<span class="unv" title="Not found in the OCR text: check the page">${esc(v)}</span>` : esc(v);
    const fact = (ic, label, value) => value ? `<div class="fact"><span class="fi">${icon(ic)}</span><span>${label}</span><b>${value}</b></div>` : "";
    const missing = ai._pages_missing?.length ? ` Pages ${ai._pages_missing.join(", ")} could not be read and are not included.` : "";
    const sec = (ic, title, body, full = false) => `<div class="sec ${full ? "full" : ""}"><h3>${icon(ic)}${title}</h3>${body}</div>`;
    return `<section class="card hero">
      <p class="eyebrow">${icon("spark")}Regulation summary</p>
      <h2 class="title">${esc(ai.title || job.filename)}</h2>
      <div class="chips">${ai.document_type ? `<span class="badge run">${esc(ai.document_type)}</span>` : ""}
        ${ai.issuing_authority ? `<span class="badge">${esc(ai.issuing_authority)}</span>` : ""}</div>
      <div class="facts">
        ${fact("calendar", "Issued", flag(ai.date_issued))}
        ${fact("flag", "In force from", flag(ai.effective_date))}
        ${fact("pages", "Pages", `${ai._pages_covered?.length ?? pages.length}`)}
        ${fact("hash", "References", String((ai.reference_numbers || []).length))}
      </div>
      ${ai.reference_numbers?.length ? `<div class="refrow"><span>References</span>${ai.reference_numbers.map(r => `<span class="chip mono">${flag(r)}</span>`).join("")}</div>` : ""}
      ${sec("info", "What it is about", `<p class="lead">${esc(ai.about) || '<span class="none">Not stated</span>'}</p>`, true)}
      <div class="secgrid">
        ${sec("list", "What it covers", ai.covers?.length ? `<ol class="covers">${ai.covers.map(c => `<li><span>${esc(c.point)}${pageRefs(c.pages)}</span></li>`).join("")}</ol>` : '<span class="none">Not stated</span>', true)}
        ${sec("users", "Who it applies to", ai.applies_to?.length ? chipList(ai.applies_to) : '<span class="none">Not stated</span>')}
        ${sec("box", "Products and devices", ai.products_or_devices?.length ? chipList(ai.products_or_devices) : '<span class="none">None named</span>')}
        ${sec("clock", "Key dates", ai.key_dates?.length ? `<div class="timeline">${ai.key_dates.map(d => `<div class="tl"><span class="when">${flag(d.date)}</span><span class="line"></span>
            <span class="what">${esc(d.what)}${pageRefs([d.page])}</span></div>`).join("")}</div>` : '<span class="none">No dates stated</span>')}
        ${sec("task", "What must be done", ai.actions_required?.length ? `<ul class="checks">${ai.actions_required.map(a => `<li>${icon("check")}<span>${esc(a)}</span></li>`).join("")}</ul>` : '<span class="none">No actions stated</span>')}
        ${sec("scale", "Legal basis", plainList(ai.legal_basis))}
        ${sec("phone", "Contacts", plainList(ai.contacts, "None given"))}
      </div>
      ${unv.size ? `<div class="banner warn">${icon("alert")}<span><b>Check these values:</b> ${[...unv].map(esc).join(", ")}. They were not found in the OCR text, so the model may have got them wrong.</span></div>`
        : `<div class="banner good">${icon("shield")}<span>Every date and reference number in this summary was found in the OCR text.</span></div>`}
      <p class="note">Written by ${esc(job.model)} from all ${ai._pages_covered?.length ?? ""} pages (${esc(ai._method || "")}; Hindi pages from their English translation).${missing}
        Check important details against the full text before relying on them.</p>
    </section>`;
  }

  function textSection(pages) {
    const anyTr = pages.some(p => p.translation);
    const lang = anyTr ? state.lang : "orig";
    return `<section class="card" id="fulltext">
      <div class="textbar"><p class="eyebrow">${icon("text")}Complete OCR text · ${pages.length} page${pages.length > 1 ? "s" : ""}</p>
        ${anyTr ? `<div class="seg" role="group" aria-label="Text language">
          <button type="button" data-lang="en" aria-pressed="${lang === "en"}">English</button>
          <button type="button" data-lang="orig" aria-pressed="${lang === "orig"}">Original</button></div>` : ""}</div>
      <div class="legend"><span><mark class="date">19 May 2010</mark> date</span><span><mark>33004/99</mark> number</span>
        ${anyTr ? "<span>Marks are shown on the original text.</span>" : ""}</div>
      ${pages.map(p => {
        const showTr = lang === "en" && p.translation;
        const body = showTr ? esc(p.translation) : C.segments(p.text).map(([t, k]) => k ? `<mark class="${k}">${esc(t)}</mark>` : esc(t)).join("");
        const scan = state.scans.has(p.page);
        return `<div class="pageblock" id="page-${p.page}"><div class="ph"><b>Page ${p.page}</b>
            ${p.translation ? `<span class="tag">${showTr ? "English translation" : "Hindi original"}</span>` : ""}
            <button type="button" class="linkbtn" data-scan="${p.page}">${scan ? "Hide scan" : "View scan"}</button></div>
          ${scan ? `<img src="${imgUrl(p)}" alt="Scan of page ${p.page}">` : ""}
          <pre class="ocrtext">${body}</pre></div>`;
      }).join("")}
    </section>`;
  }

  function fieldSummary(pages) {
    const f = pages.map(p => ({ page: p.page, ...C.fields(p.text) }));
    const first = k => (f.find(x => x[k] && x[k] !== "Document") || {})[k] || "";
    const union = k => [...new Set(f.flatMap(x => x[k]))];
    return { file_no: first("file_no"), notification_no: union("notification_no"), acts: union("acts"), pin_codes: union("pin_codes"),
             phones: union("phones"), emails: union("emails"), dates: f.flatMap(x => x.dates.map(d => ({ ...d, page: x.page }))) };
  }

  function render() {
    const job = state.job, pages = state.pages;
    const total = job.pages.length, done = job.done.length, failed = Object.keys(job.failed).length;
    const [label, cls] = STATUS[job.status] || [job.status, ""];
    const running = job.status === "running" || job.status === "queued";
    const pct = job.stage === "summary" || job.status === "done" ? 100 : total ? 100 * (done + failed) / total : 0;
    const s = pages.length ? fieldSummary(pages) : null;
    $("#doc").innerHTML = `
      <section class="card dochead">
        <div class="top"><div style="display:grid;gap:6px;min-width:0">
            <p class="eyebrow">${icon("doc")}Document</p><h2>${esc(job.filename)}</h2></div>
          <span class="badge ${cls}">${label}</span></div>
        ${steps(job, pages)}
        ${running ? `<div class="bar" aria-hidden="true"><i style="width:${pct}%"></i></div>` : ""}
        <div class="metaline"><span class="progress-text" role="status">${esc(progressText(job))}</span>
          <div class="actions">
            ${running ? `<button class="btn" type="button" id="cancelbtn">${icon("x")}Cancel</button>` : ""}
            ${["failed", "cancelled", "paused"].includes(job.status) ? `<button class="btn primary" type="button" id="resumebtn">${icon("refresh")}Resume</button>` : ""}
            ${pages.length ? `<button class="btn" type="button" id="dljson">${icon("download")}JSON</button><button class="btn" type="button" id="dltxt">${icon("download")}Text</button>` : ""}
            ${running ? "" : `<button class="btn" type="button" id="delbtn">${icon("x")}${state.confirmDelete ? "Confirm delete" : "Delete"}</button>`}
          </div></div>
        ${job.error ? `<div class="banner">${icon("alert")}<span>${esc(job.error)}</span></div>` : ""}
        <p class="note">${esc(job.model)} · ${job.pageCount}-page PDF${total < job.pageCount ? ` · ${total} pages selected` : ""}${running ? " · keep this tab open" : ""}</p>
      </section>
      ${summaryCard(job, pages)}
      ${pages.length ? `
      <button class="btn ${state.showText ? "" : "primary"} big toggle-text" type="button" id="texttoggle" aria-expanded="${state.showText}">
        ${icon("text")}${state.showText ? "Hide the complete OCR text" : `Show the complete OCR text (${pages.length} page${pages.length > 1 ? "s" : ""})`}</button>
      ${state.showText ? textSection(pages) : ""}
      <section class="card"><details class="refs"><summary>${icon("hash")}Dates and references found automatically (${s.dates.length} dates)</summary>
        <div style="display:grid;gap:14px;margin-top:14px">
        <dl class="kv"><dt>File no.</dt><dd class="mono">${s.file_no ? esc(s.file_no) : '<span class="none">not found</span>'}</dd>
          <dt>Notification no.</dt><dd>${chipList(s.notification_no, "mono")}</dd>
          <dt>Acts / Rules</dt><dd>${s.acts.length ? chipList(s.acts) : '<span class="none">none found</span>'}</dd>
          <dt>PIN codes</dt><dd>${chipList(s.pin_codes, "mono")}</dd><dt>Phones / e-mail</dt><dd>${chipList([...s.phones, ...s.emails], "mono")}</dd></dl>
        ${s.dates.length ? `<div class="tablewrap"><table class="dates"><thead><tr><th>Page</th><th>As printed</th><th>Date</th></tr></thead><tbody>
          ${s.dates.map(d => `<tr><td class="mono">${d.page}</td><td>${esc(d.text)}</td><td>${fmtDate(d.iso)}</td></tr>`).join("")}</tbody></table></div>` : ""}
        <p class="note">Found by fixed rules in the original text, independent of the summary.</p></div></details></section>` : ""}`;
  }

  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  const stem = n => n.replace(/\.pdf$/i, "");

  function goToPage(n) {
    if (!state.showText) { state.showText = true; render(); }
    document.getElementById(`page-${n}`)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  document.addEventListener("click", async e => {
    const t = e.target;
    const h = t.closest("[data-job]"); if (h) return openJob(h.dataset.job);
    const g = t.closest("[data-goto]"); if (g) return goToPage(+g.dataset.goto);
    if (t.closest("#texttoggle")) { state.showText = !state.showText; render(); if (state.showText) $("#fulltext")?.scrollIntoView(); return; }
    const l = t.closest("[data-lang]"); if (l) { state.lang = l.dataset.lang; render(); $("#fulltext")?.scrollIntoView(); return; }
    const sc = t.closest("[data-scan]");
    if (sc) { const n = +sc.dataset.scan; state.scans.has(n) ? state.scans.delete(n) : state.scans.add(n); render(); document.getElementById(`page-${n}`)?.scrollIntoView(); return; }
    const job = state.job;
    if (!job) return;
    if (t.id === "cancelbtn") {
      if (job.status === "queued") { job.status = "cancelled"; await putJob(job); }
      else { work.cancelId = job.id; work.abort?.abort(); }
      return refresh(true);
    }
    if (t.id === "resumebtn") {
      if (!server) { toggleSettings(true); return; }
      job.status = "queued"; job.error = ""; job.failed = {}; job.model = server.model;
      await putJob(job); refresh(true); loadHistory(); return runQueue();
    }
    if (t.id === "delbtn") {
      if (!state.confirmDelete) { state.confirmDelete = true; return render(); }
      await deleteJob(job.id); state.jobId = null; state.job = null;
      $("#doc").innerHTML = '<section class="card empty"><b>Document deleted</b></section>';
      return loadHistory();
    }
    if (t.id === "dljson") {
      const data = { file: job.filename, ocr_model: job.model, created: job.created, regulation_summary: job.summary,
        extracted_references: fieldSummary(state.pages),
        pages: state.pages.map(p => ({ page: p.page, text: p.text, english_translation: p.translation, fields: C.fields(p.text) })) };
      return download(stem(job.filename) + "_ocr.json", JSON.stringify(data, null, 2), "application/json");
    }
    if (t.id === "dltxt") {
      const txt = `# ${job.filename} – OCR by ${job.model}\n` + state.pages.map(p => `\n===== Page ${p.page} =====\n${p.text}` +
        (p.translation ? `\n----- Page ${p.page}: English translation -----\n${p.translation}\n` : "")).join("");
      return download(stem(job.filename) + "_ocr.txt", txt, "text/plain;charset=utf-8");
    }
  });

  window.addEventListener("beforeunload", e => { if (work.running) { e.preventDefault(); e.returnValue = ""; } });

  // ---------- start ----------
  (async () => {
    if (!window.pdfjsLib) { $("#uploadmsg").className = "msg err"; $("#uploadmsg").textContent = "The PDF reader could not be loaded. Check your internet connection and reload."; }
    for (const j of await allJobs().catch(() => [])) {
      if (j.status === "running" || j.status === "queued") {
        j.status = "paused"; j.current = null; j.note = "";
        j.error = "Paused because the page was closed or reloaded. Press Resume to continue; finished pages are kept.";
        await putJob(j);
      }
    }
    if (server) { showModels(); setPill(null, `AI model: ${server.model} (checking…)`); toggleSettings(false); connect(server.url, true); }
    else toggleSettings(true);
    await loadHistory();
    const last = store.get("ocr.lastJob");
    if (last && await getJob(last)) openJob(last);
  })();
})();
