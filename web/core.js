/* CDSCO PDF OCR – core logic shared by the browser app (app.js) and the Node tests (test/core.test.js).
 * Ports of the tested Python code: scripts/numtok.py (numbers, dates), scripts/build_viewer.py (fields),
 * app/llm_tasks.py (translation, summary, check) and scripts/run_llm.py (streamed requests, strips).
 * No DOM access here.
 */
(function (root) {
  "use strict";

  // ---------- digits, numbers, dates ----------
  const DEV_DIGITS = "०१२३४५६७८९";
  const normaliseDigits = s => s.replace(/[०-९]/g, d => String(DEV_DIGITS.indexOf(d)));
  const NUMBER = /\d+(?:[./,-]\d+)*/g;

  const MONTHS = {
    jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3, apr: 4, april: 4, may: 5, jun: 6, june: 6,
    jul: 7, july: 7, aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10, nov: 11,
    november: 11, dec: 12, december: 12,
    "जनवरी": 1, "फरवरी": 2, "फ़रवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितम्बर": 9, "सितंबर": 9, "अक्टूबर": 10, "अक्तूबर": 10, "नवम्बर": 11, "नवंबर": 11, "दिसम्बर": 12, "दिसंबर": 12,
  };
  const MONTH_RE = Object.keys(MONTHS).sort((a, b) => b.length - a.length).map(m => m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  const NUMERIC_DATE = /(?<!\d)(\d{1,2})\s?([./-])\s?(\d{1,2})\s?([./-])\s?(\d{4}|\d{2})(?!\d)/g;
  const DAY_MONTH_YEAR = new RegExp(`(?<!\\d)(\\d{1,2})(?:st|nd|rd|th)?\\s*(${MONTH_RE})\\.?,?\\s*(\\d{4})(?!\\d)`, "giu");
  const MONTH_DAY_YEAR = new RegExp(`(?<![\\p{L}])(${MONTH_RE})\\.?\\s*(\\d{1,2})(?:st|nd|rd|th)?,?\\s*(\\d{4})(?!\\d)`, "giu");

  function iso(d, m, y) {
    d = +d; m = +m; y = +y;
    if (y < 100) y += y < 50 ? 2000 : 1900;
    if (!(d >= 1 && d <= 31 && m >= 1 && m <= 12 && y >= 1900 && y <= 2099)) return null;
    return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }

  /** Date spans in digit-normalised text: [{start, end, iso}], non-overlapping, in order. */
  function dateSpans(norm) {
    const spans = [];
    for (const m of norm.matchAll(NUMERIC_DATE)) {
      if (m[2] !== m[4]) continue; // "4-01/2013" is a file number, not a date
      const v = iso(m[1], m[3], m[5]);
      if (v) spans.push({ start: m.index, end: m.index + m[0].length, iso: v });
    }
    for (const m of norm.matchAll(DAY_MONTH_YEAR)) {
      const v = iso(m[1], MONTHS[m[2].toLowerCase()], m[3]);
      if (v) spans.push({ start: m.index, end: m.index + m[0].length, iso: v });
    }
    for (const m of norm.matchAll(MONTH_DAY_YEAR)) {
      const v = iso(m[2], MONTHS[m[1].toLowerCase()], m[3]);
      if (v) spans.push({ start: m.index, end: m.index + m[0].length, iso: v });
    }
    spans.sort((a, b) => a.start - b.start);
    const kept = [];
    let lastEnd = -1;
    for (const s of spans) if (s.start >= lastEnd) { kept.push(s); lastEnd = s.end; }
    return kept;
  }

  /** Split raw text into [text, kind] pieces (kind "" | "date" | "num") for highlighting. */
  function segments(raw) {
    const norm = normaliseDigits(raw); // same length as raw
    const dates = dateSpans(norm);
    const marks = dates.map(d => [d.start, d.end, "date"]);
    const inDate = i => dates.some(d => d.start <= i && i < d.end);
    for (const m of norm.matchAll(NUMBER)) {
      if (inDate(m.index)) continue;
      const tok = m[0].replace(/[.,\-/]+$/, "");
      marks.push([m.index, m.index + tok.length, "num"]);
    }
    marks.sort((a, b) => a[0] - b[0]);
    const out = [];
    let pos = 0;
    for (const [a, b, kind] of marks) {
      if (a < pos) continue;
      if (a > pos) out.push([raw.slice(pos, a), ""]);
      out.push([raw.slice(a, b), kind]);
      pos = b;
    }
    out.push([raw.slice(pos), ""]);
    return out;
  }

  // ---------- fields found by fixed rules ----------
  const DOC_TYPES = [["Suspension order", /suspension\s+order/], ["Public notice", /public\s+notice/], ["Circular", /\bcircular\b/],
    ["Notification", /\bnotification\b|अधिसूचना/], ["Notice", /\bnotice\b/], ["Order", /\border\b/],
    ["Feedback form", /feedback\s+form/], ["Seminar brochure", /\bseminar\b/], ["Letter", /^\s*to,?\s*$|yours\s+faithfully/m]];
  const FILE_NO = /(?:F\.\s?No\.?|File\.?\s?No\.?|फा\.\s?सं\.)\s*[:.]?\s*([^\n\]]{4,60})|\bNo\.\s?(DCGI\/\S+)/gi;
  const NOTIF_NO = /(G\.\s?S\.\s?R\.\s?\d+\s?\((?:E|अ)\)|S\.\s?O\.\s?\d+\s?\((?:E|अ)\)|सा\.\s?का\.\s?नि\.\s?\d+\s?\((?:अ|E)\)|का\.\s?आ\.\s?\d+\s?\((?:अ|E)\))/g;
  const ACTS = /((?:[A-Z][A-Za-z&]+\s+)(?:(?:and|of|the|&|\(?[0-9A-Z][\w&]*\)?)\s+){0,6}(?:Act|Rules))\s*,?[ \t]*(\d{4})/g;
  const PIN = /(?<![\d./])(?<!\d-)[1-8]\d{5}(?![\d./])/g;
  const PHONE = /(?<!\d)(0\d{2,4}-\d{6,8}|[6-9]\d{9})(?!\d)/g;
  const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
  const DATE_LABEL = /\bdated?\s*:|^\s*dated?\s*$/gim;
  const PLACE_LABEL = /(new delhi,?\s*(?:the)?|नई दिल्ली,)\s*$/i;
  const uniq = a => [...new Set(a)];

  function fields(raw) {
    const norm = normaliseDigits(raw);
    const low = norm.toLowerCase();
    const dates = dateSpans(norm);
    const docType = (DOC_TYPES.find(([, rx]) => rx.test(low)) || ["Document"])[0];
    let fileNo = "";
    for (const m of norm.matchAll(FILE_NO)) { fileNo = (m[1] || m[2]).trim().replace(/^[ .,]+|[ .,]+$/g, ""); break; }
    const notif = uniq([...norm.matchAll(NOTIF_NO)].map(m => m[1].replace(/\s+/g, "")));
    const acts = uniq([...norm.matchAll(ACTS)].map(m => `${m[1].split(/\s+/).join(" ")}, ${m[2]}`));
    let issue = "";
    for (const m of norm.matchAll(DATE_LABEL)) {
      const end = m.index + m[0].length;
      const next = dates.find(d => d.start - end >= 0 && d.start - end <= 80);
      if (next) { issue = next.iso; break; }
    }
    if (!issue) issue = (dates.find(d => PLACE_LABEL.test(norm.slice(Math.max(0, d.start - 30), d.start))) || {}).iso || "";
    if (!issue && dates.length) issue = dates[0].iso;
    const inDates = i => dates.some(d => d.start <= i && i < d.end);
    return {
      doc_type: docType, file_no: fileNo, notification_no: notif, issue_date: issue, acts,
      dates: dates.map(d => ({ iso: d.iso, text: raw.slice(d.start, d.end) })),
      pin_codes: uniq([...norm.matchAll(PIN)].filter(m => !inDates(m.index)).map(m => m[0])),
      phones: uniq([...norm.matchAll(PHONE)].map(m => m[1])),
      emails: uniq(norm.match(EMAIL) || []),
    };
  }

  // ---------- Hindi ----------
  const DEVANAGARI = /[ऀ-ॿ]/g;
  const LETTER = /[A-Za-zऀ-ॿ]/g;
  function hindiShare(text) {
    const letters = (text.match(LETTER) || []).length;
    return letters ? (text.match(DEVANAGARI) || []).length / letters : 0;
  }
  const needsTranslation = text => hindiShare(text) >= 0.3;

  // ---------- prompts and schema (same wording as app/llm_tasks.py) ----------
  const OCR_PROMPT = "Transcribe all text in this image exactly as printed, line by line, in reading order. Keep Hindi in Devanagari and English in Latin script. Copy every digit exactly as printed; do not correct, translate, summarise or add anything. Output only the transcription.";

  const TRANSLATE_PROMPT = text => `Translate this OCR text from an Indian government document into English.
Translate the Hindi (Devanagari) passages; keep passages that are already in English as they are.
Keep all numbers, dates, reference numbers and names exactly as written. Keep the line structure.
Gazette reference prefixes have fixed English equivalents; use exactly these and never swap one for another:
सा.का.नि. = G.S.R.; का.आ. = S.O.; (अ) = (E); फा. सं. = F. No.; सं. = No.
Do not summarise, explain or add anything. Output only the translation.

TEXT:
${text}`;

  const SUMMARY_SCHEMA = {
    type: "object",
    properties: {
      title: { type: "string" }, document_type: { type: "string" }, issuing_authority: { type: "string" },
      reference_numbers: { type: "array", items: { type: "string" } },
      date_issued: { type: "string" }, effective_date: { type: "string" }, about: { type: "string" },
      covers: { type: "array", items: { type: "object", properties: { point: { type: "string" }, pages: { type: "array", items: { type: "integer" } } }, required: ["point", "pages"] } },
      applies_to: { type: "array", items: { type: "string" } },
      products_or_devices: { type: "array", items: { type: "string" } },
      key_dates: { type: "array", items: { type: "object", properties: { date: { type: "string" }, what: { type: "string" }, page: { type: "integer" } }, required: ["date", "what", "page"] } },
      legal_basis: { type: "array", items: { type: "string" } },
      actions_required: { type: "array", items: { type: "string" } },
      contacts: { type: "array", items: { type: "string" } },
    },
  };
  SUMMARY_SCHEMA.required = Object.keys(SUMMARY_SCHEMA.properties);

  const RULES = `Use only information stated in the text. If something is not stated, use an empty string or an empty list.
Copy dates, reference numbers (G.S.R., S.O., F. No., file numbers), product names and figures exactly as written.
Write in plain English. Give the page numbers (from the "=== Page N ===" markers) that support each point.`;

  const SUMMARY_PROMPT = (scope, text) => `You are reading a document from India's medical-device and drug regulator (CDSCO / Ministry of Health,
often published in the Gazette of India). Summarise what this regulation is, what it covers and its important details.
${RULES}
Fields: title (the document's own subject line or a short factual title); document_type (Notification, Circular,
Order, Notice, Guidance, ...); issuing_authority; reference_numbers; date_issued; effective_date (when it comes into
force, if stated); about (2-4 sentences: what it does and why); covers (the main provisions, one point each, most
important first); applies_to (who must act or is affected); products_or_devices; key_dates (deadlines and other dates
with what they mean); legal_basis (Acts, Rules, sections it relies on or amends); actions_required (what the
affected parties must do); contacts (offices, addresses, e-mails, phones given for queries).

${scope}

DOCUMENT TEXT:
${text}`;

  const MERGE_PROMPT = parts => `Below are summaries of consecutive parts of ONE document (in page order). Merge them into a single
summary of the whole document with the same fields. Keep every distinct provision, date and reference; remove
duplicates; keep the page numbers. ${RULES}

PART SUMMARIES (JSON):
${parts}`;

  // ---------- summary in parts ----------
  /** pages: [{page, text}] -> chunk strings with "=== Page N ===" markers, each <= maxChars. */
  function chunkPages(pages, maxChars) {
    const chunks = [];
    let cur = "";
    for (const { page, text } of pages) {
      let block = `=== Page ${page} ===\n${text.trim()}\n`;
      while (block.length > maxChars) {
        if (cur) { chunks.push(cur); cur = ""; }
        chunks.push(block.slice(0, maxChars));
        block = `=== Page ${page} (continued) ===\n` + block.slice(maxChars);
      }
      if (cur && cur.length + block.length > maxChars) { chunks.push(cur); cur = ""; }
      cur += block;
    }
    if (cur) chunks.push(cur);
    return chunks;
  }

  function cleanSummary(data) {
    const out = {};
    for (const [k, spec] of Object.entries(SUMMARY_SCHEMA.properties)) out[k] = data?.[k] ?? (spec.type === "array" ? [] : "");
    return out;
  }

  function parseJson(text) {
    const t = text.trim().replace(/^```(?:json)?\s*|\s*```$/g, "");
    return JSON.parse(t.slice(t.indexOf("{"), t.lastIndexOf("}") + 1));
  }

  /** Summarise a whole document. ask(prompt, schema) -> reply text. pages: [{page, text}] (English). */
  async function summarise(pages, ask, maxChars, progress = () => {}) {
    const chunks = chunkPages(pages, maxChars);
    const total = pages.length;
    const one = async (prompt) => cleanSummary(parseJson(await ask(prompt, SUMMARY_SCHEMA)));
    if (chunks.length === 1) {
      progress("Writing the summary");
      const s = await one(SUMMARY_PROMPT(`The text below is the complete document (${total} pages).`, chunks[0]));
      s._method = `one pass over all ${total} pages`;
      return s;
    }
    let parts = [];
    for (let i = 0; i < chunks.length; i++) {
      progress(`Summarising part ${i + 1} of ${chunks.length}`);
      parts.push(await one(SUMMARY_PROMPT(`The text below is part ${i + 1} of ${chunks.length} of a ${total}-page document; summarise this part only.`, chunks[i])));
    }
    while (parts.length > 1) {
      let groups = [], cur = [];
      for (const p of parts) {
        if (cur.length && JSON.stringify([...cur, p]).length > maxChars) { groups.push(cur); cur = []; }
        cur.push(p);
      }
      groups.push(cur);
      if (groups.length === parts.length) groups = parts.reduce((g, p, i) => (i % 2 ? g[g.length - 1].push(p) : g.push([p]), g), []);
      const merged = [];
      for (let gi = 0; gi < groups.length; gi++) {
        if (groups[gi].length === 1) { merged.push(groups[gi][0]); continue; }
        progress(`Merging part summaries (${gi + 1} of ${groups.length})`);
        merged.push(await one(MERGE_PROMPT(JSON.stringify(groups[gi]))));
      }
      parts = merged;
    }
    parts[0]._method = `${chunks.length} parts covering all ${total} pages, then merged`;
    return parts[0];
  }

  /** Summary values whose digits do not all appear in the OCR text (possible model mistakes). */
  function verify(summary, fullText) {
    const runs = new Set();
    for (const r of normaliseDigits(fullText).match(/\d+/g) || []) { runs.add(r); runs.add(r.replace(/^0+/, "")); }
    const found = v => (normaliseDigits(v).match(/\d+/g) || []).every(d => runs.has(d) || runs.has(d.replace(/^0+/, "")));
    const bad = [];
    for (const v of summary.reference_numbers || []) if (!found(v)) bad.push(v);
    for (const k of ["date_issued", "effective_date"]) if (summary[k] && !found(summary[k])) bad.push(summary[k]);
    for (const kd of summary.key_dates || []) if (kd.date && !found(kd.date)) bad.push(kd.date);
    return bad;
  }

  // ---------- page strips (same cut rule as scripts/run_llm.py) ----------
  /** ink: per-row count of dark pixels; returns [[startRow, endRow], ...] for strips <= maxRows tall. */
  function stripCuts(ink, maxRows) {
    const rows = [];
    ink.forEach((v, i) => { if (v > 0) rows.push(i); });
    if (!rows.length) return [[0, ink.length]];
    const top = Math.max(rows[0] - 20, 0), bottom = Math.min(rows[rows.length - 1] + 20, ink.length);
    const cuts = [];
    let start = top;
    while (bottom - start > maxRows) {
      const lo = start + Math.floor(maxRows * 0.6), hi = start + maxRows;
      let best = lo, bestSum = Infinity;
      for (let r = lo; r < hi; r++) {
        let s = 0;
        for (let k = r - 7; k <= r + 7; k++) if (k >= lo && k < hi) s += ink[k];
        if (s < bestSum) { bestSum = s; best = r; }
      }
      cuts.push([start, best]);
      start = best;
    }
    cuts.push([start, bottom]);
    return cuts;
  }

  // ---------- model servers ----------
  const HEADERS = { "Content-Type": "application/json", "ngrok-skip-browser-warning": "1" };

  function cleanBaseUrl(url) {
    url = (url || "").trim().replace(/\/+$/, "").replace(/\/(v1\/models|v1\/chat\/completions|v1|api\/tags|api\/chat)$/, "");
    if (!/^https?:\/\/[\w.-]+(:\d+)?$/.test(url)) throw new Error("Enter an address like https://name.ngrok-free.dev or https://name.trycloudflare.com");
    return url;
  }

  const NETWORK_HELP = "The browser could not reach the model server. Check that it is running and the address is current, " +
    "and that it allows requests from web pages: in LM Studio turn on Developer → Settings → Enable CORS; " +
    "for Ollama start it with OLLAMA_ORIGINS=* .";

  async function getJson(url, fetchFn) {
    let r;
    try { r = await fetchFn(url, { headers: { "ngrok-skip-browser-warning": "1" } }); }
    catch (e) { throw new Error(NETWORK_HELP); }
    if (!r.ok) throw new Error(`The server answered ${r.status} at ${url}`);
    return r.json();
  }

  /** Detect Ollama vs OpenAI-compatible (LM Studio), list models and guess a context size. */
  async function detectServer(url, fetchFn = fetch) {
    const base = cleanBaseUrl(url);
    try {
      const tags = await getJson(base + "/api/tags", fetchFn);
      if (tags && Array.isArray(tags.models)) {
        return { api: "ollama", base, models: tags.models.map(m => m.name), context: 16384 };
      }
    } catch (e) { if (e.message === NETWORK_HELP) throw e; }
    const list = await getJson(base + "/v1/models", fetchFn);
    const models = (list.data || []).map(m => m.id).filter(id => !/embed/i.test(id));
    let context = 8192;
    try { // LM Studio reports the loaded context length here
      const v0 = await getJson(base + "/api/v0/models", fetchFn);
      const loaded = (v0.data || []).filter(m => m.state === "loaded" && m.loaded_context_length);
      if (loaded.length) context = loaded[0].loaded_context_length;
    } catch (e) { /* not LM Studio: keep the safe default */ }
    return { api: "openai", base, models, context };
  }

  /** Characters of document text per summary request for a model context size (tokens). */
  const chunkCharsFor = context => Math.max(4000, Math.min(40000, Math.round((context - 3500) * 2.2)));

  async function* lines(body) {
    const reader = body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n")) >= 0) { yield buf.slice(0, i).trim(); buf = buf.slice(i + 1); }
    }
    if (buf.trim()) yield buf.trim();
  }

  class CutOff extends Error {}

  /** One streamed chat request (thinking off, temperature 0). image: base64 PNG or null. Returns text. */
  async function streamChat(server, prompt, { image = null, schema = null, signal, fetchFn = fetch } = {}) {
    const { api, base, model } = server;
    let url, body;
    if (api === "openai") {
      const content = [{ type: "text", text: prompt }];
      if (image) content.push({ type: "image_url", image_url: { url: "data:image/png;base64," + image } });
      body = { model, stream: true, temperature: 0, max_tokens: 3000, reasoning_effort: "none", messages: [{ role: "user", content }] };
      if (schema) body.response_format = { type: "json_schema", json_schema: { name: "result", strict: true, schema } };
      url = base + "/v1/chat/completions";
    } else {
      const msg = { role: "user", content: prompt };
      if (image) msg.images = [image];
      body = { model, stream: true, think: false, keep_alive: "60m", options: { temperature: 0, num_ctx: server.context || 16384 }, messages: [msg] };
      if (schema) body.format = schema;
      url = base + "/api/chat";
    }
    let r;
    try { r = await fetchFn(url, { method: "POST", headers: HEADERS, body: JSON.stringify(body), signal }); }
    catch (e) { if (e.name === "AbortError") throw e; throw new Error(NETWORK_HELP); }
    if (!r.ok) throw new Error(`The model server answered ${r.status}: ${(await r.text()).slice(0, 200)}`);
    const parts = [];
    let finished = false, reason = "";
    for await (const line of lines(r.body)) {
      if (!line) continue;
      if (api === "openai") {
        if (line === "data: [DONE]") { finished = true; continue; }
        if (!line.startsWith("data:")) continue;
        const c = JSON.parse(line.slice(5));
        if (c.error) throw new Error(`The model server reported an error: ${c.error.message || c.message || JSON.stringify(c.error)}. Reload the model in LM Studio and try again.`);
        for (const ch of c.choices || []) {
          parts.push(ch.delta?.content || "");
          if (ch.finish_reason) reason = ch.finish_reason;
        }
      } else {
        const c = JSON.parse(line);
        if (c.error) throw new Error(`The model server reported an error: ${c.error}`);
        parts.push(c.message?.content || "");
        if (c.done) { finished = true; reason = c.done_reason || ""; }
      }
    }
    if (!finished && !reason) throw new Error("The answer stopped before it was complete (connection dropped).");
    if (reason === "length") throw new CutOff("The model's answer was cut off: raise the model's context length (LM Studio: Context Length 16384 or more).");
    return parts.join("");
  }

  const Core = {
    normaliseDigits, dateSpans, segments, fields, hindiShare, needsTranslation, iso,
    OCR_PROMPT, TRANSLATE_PROMPT, SUMMARY_SCHEMA, chunkPages, summarise, verify, stripCuts,
    cleanBaseUrl, detectServer, chunkCharsFor, streamChat, CutOff, NETWORK_HELP,
  };
  root.Core = Core;
  if (typeof module !== "undefined" && module.exports) module.exports = Core;
})(typeof window !== "undefined" ? window : globalThis);
