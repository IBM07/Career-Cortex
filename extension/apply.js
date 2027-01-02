// Fills in the form on this page and shows a panel with what is done and what is left.
(() => {
  if (globalThis.cortexApply) return;
  globalThis.cortexApply = true;
  const { read, look, options, fill, attach, wait, clean, codeOf } = globalThis.cortexForm;
  const DONE = /thank(?:s| you)[^.!]{0,40}\b(?:for (?:applying|your application|submitting)|application)|application (?:has been |was |is )?(?:successfully )?(?:submitted|received|sent|complete)|we(?:'ve| have) received your application|successfully (?:submitted|applied)/i;
  const ask = async (type, more = {}) => {
    const got = await chrome.runtime.sendMessage({ type, ...more });
    if (got?.error) throw new Error(got.error);
    return got?.data;
  };
  const page = () => ({ url: location.href, title: document.title, text: clean(document.body.innerText).slice(0, 20000) });

  /** key: {field, state: "filled" | "check" | "left" | "waiting", value, why} */
  const items = new Map(), touched = new Set(), events = [];
  const id = [...crypto.getRandomValues(new Uint8Array(10))].map((b) => b.toString(16).padStart(2, "0")).join("");
  let filling = false, which = "", started = false, busy = false, job = null, info = "", error = "", applied = false, had = false, sent = false, tried = "", pressed = false, seen = null, places = [], offer = "", watching = 0;

  const now = () => new Map(read().map((f) => [f.key, f]));
  const number = (t) => t.replace(/\D/g, "");
  const sameValue = (field, a, b) => clean(a) === clean(b) || !!field.phone && number(b) !== "" && number(a).endsWith(number(b).slice(-8));
  /** Runs something that changes the page, so that it isn't taken for the person doing it. */
  async function quietly(action) {
    filling = true;
    try {
      return await action();
    } finally {
      await wait(10);
      filling = false;
    }
  }

  async function settle(key, answer) {
    const item = items.get(key);
    if (!item || item.state !== "waiting" && item.state !== "new") return;
    item.why = answer.why ?? "";
    item.state = "left";
    item.source = answer.source;
    if (answer.value === null || touched.has(key)) return;
    if (answer.source === "resume") {
      item.resume = true;
      return;
    }
    if (!await quietly(() => fill(item.field, answer.value, answer.phone))) {
      item.why = !answer.phone ? "It couldn't be filled in here" : answer.phone.code ? "The country code couldn't be set, so check both parts" : "Add the country code to your phone number in Your details, such as +971";
      return;
    }
    item.phone = answer.phone;
    item.wanted = answer.value;
    item.value = item.good = now().get(key)?.value ?? answer.value;
    item.state = ["draft", "picked"].includes(answer.source) ? "check" : "filled";
    if (item.state === "check") mark(item.field.els[0]);
  }
  function mark(el) {
    const box = el.getClientRects().length && el.tagName !== "INPUT" || el.type === "text" ? el : el.parentElement;
    box.style.outline = "2px dashed #c8102e";
    box.style.outlineOffset = "3px";
    el.addEventListener("input", (e) => e.isTrusted && (box.style.outline = ""));
  }
  async function attachResume() {
    const item = [...items.values()].find((x) => x.resume && !x.value);
    if (!item || [...items.values()].some((x) => x.resume && x.value)) return;
    try {
      const { data, name } = await ask("resume", { copy: madeForJob });
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      if (await quietly(() => attach(item.field, new File([bytes], name, { type: "application/pdf" })))) Object.assign(item, { state: "filled", value: name });
      else item.why = "Attach your resume here";
    } catch (e) {
      item.why = e.message;
    }
    watch();
  }
  let madeForJob = false;

  /** Sites often read a resume after it's attached and overwrite fields with what they make of it. This puts the answers back for a while. */
  function watch() {
    const running = watching > performance.now();
    watching = performance.now() + 30000;
    if (!running) void guard();
  }
  async function guard() {
    while (watching > performance.now()) {
      await wait(700);
      if (busy || applied) continue;
      const fields = now(), before = events.length;
      for (const [key, x] of items) {
        const f = fields.get(key);
        if (!f || !["text", "long"].includes(f.type) || !["filled", "check"].includes(x.state) || !x.wanted || touched.has(key) || sameValue(f, x.good, f.value)) continue;
        if ((x.restored ?? 0) >= 3) continue;
        x.restored = (x.restored ?? 0) + 1;
        events.push({ field: f.label, what: "The site replaced this answer", put_back: x.restored });
        await quietly(async () => {
          cortexForm.type(f.els[0], "");
          await fill({ ...f, value: "" }, x.wanted, x.phone);
        });
      }
      draw();
      if (events.length > before) void report();
    }
  }

  async function scan() {
    if (busy || !started || applied) return;
    const fields = read();
    if (!had) {
      seen = look();
      if (!seen.form && !(pressed && fields.some((f) => !["file", "tick"].includes(f.type)) && !seen.login)) return void draw();
    }
    await fillPlaces();
    const fresh = fields.filter((f) => !items.has(f.key));
    if (!fresh.length) return;
    busy = true;
    had = true;
    error = "";
    try {
      for (const f of fresh) {
        items.set(f.key, { field: f, state: f.value ? "filled" : "new", value: f.value, why: "", own: !!f.value, resume: f.type === "file" && !!f.value && /resume|résumé|\bcv\b/i.test(f.label) });
        if (!f.value) await quietly(() => options(f));
      }
      draw();
      const open = fresh.filter((f) => !f.value);
      const got = await ask("answers", { page: page(), fields: open.map(({ els, ...f }) => f) });
      job = got.job;
      info = got.no_ai ? "This company doesn't accept answers written by AI, so nothing was drafted." : "";
      which = got.resume?.made_for_job ? "Your resume for this job is attached." : "Your main resume is attached.";
      madeForJob = !!got.resume?.made_for_job;
      places = got.places ?? [];
      for (const key of got.pending) if (items.has(key)) items.get(key).state = "waiting";
      for (const [key, a] of Object.entries(got.answers)) await settle(key, a);
      await fillPlaces();
      draw();
      const reading = attachResume().then(draw);
      for (let more = got.ticket ? { finished: false, answers: {} } : null; more; ) {
        await wait(900);
        more = await ask("more", { ticket: got.ticket });
        for (const [key, a] of Object.entries(more.answers)) await settle(key, a);
        draw();
        if (more.finished) break;
      }
      await reading;
    } catch (e) {
      error = e.message;
      for (const [key, x] of items) if (x.state === "new") items.delete(key);
      tried = error;
    }
    for (const x of items.values()) if (x.state === "waiting" || x.state === "new") Object.assign(x, { state: "left", why: x.why || "Yours to answer" });
    busy = false;
    remember();
    draw();
    void report();
  }

  // Fields the person pointed at, because they couldn't be read.
  const RISKY = /submit|apply|send|next|continue|finish|agree|accept|consent|confirm|sign|log ?in|delete|remove|pay|buy/i;
  const holds = (el) => el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "INPUT" && !/^(?:password|file|checkbox|radio|submit|button|image|hidden)$/.test(el.type);
  const isChoice = (el) => (/^(?:radio|option)$/.test(el.getAttribute("role") ?? "") || el.hasAttribute("aria-pressed") || el.tagName === "INPUT" && el.type === "radio") && !RISKY.test(clean(el.textContent)) && el.type !== "submit";
  async function fillPlaces() {
    for (const p of places) {
      if (p.done) continue;
      let el = null;
      try { el = document.querySelector(p.selector); } catch { /* The page is built differently now. */ }
      if (!el) continue;
      p.done = true;
      p.el = el;
      p.state = "left";
      p.why = `You kept this: ${p.value}. Put it in yourself here`;
      await quietly(() => {
        if (el.tagName === "SELECT") {
          const o = [...el.options].find((x) => clean(x.textContent) === clean(p.value));
          if (!o) return;
          if (!el.value || el.selectedIndex === 0) { el.value = o.value; el.dispatchEvent(new Event("change", { bubbles: true })); }
          p.state = el.value === o.value ? "filled" : "left";
        } else if (holds(el)) {
          if (!clean(el.value ?? el.textContent)) el.isContentEditable ? (el.textContent = p.value, el.dispatchEvent(new InputEvent("input", { bubbles: true }))) : cortexForm.type(el, p.value);
          p.state = clean(el.value ?? el.textContent) ? "filled" : "left";
        } else if (isChoice(el)) {
          if (el.getAttribute("aria-checked") !== "true" && el.getAttribute("aria-pressed") !== "true" && !el.checked) el.click();
          p.state = "filled";
        }
      });
      if (p.state === "filled") p.why = "";
    }
  }
  /** An address for an element that should still work on the next visit. */
  function addressOf(el) {
    const parts = [];
    for (let e = el; e && e !== document.body && parts.length < 9; e = e.parentElement) {
      if (e.id && !/\d{3,}|[:«»]/.test(e.id)) { parts.unshift(`#${CSS.escape(e.id)}`); break; }
      const named = ["name", "data-testid", "data-test", "data-qa"].find((a) => e.getAttribute(a) && !/\d{3,}/.test(e.getAttribute(a)));
      const part = named ? `${e.localName}[${named}="${CSS.escape(e.getAttribute(named))}"]` : `${e.localName}:nth-of-type(${[...e.parentElement.children].filter((x) => x.localName === e.localName).indexOf(e) + 1})`;
      parts.unshift(part);
      if (named && document.querySelectorAll(parts.join(" > ")).length === 1) break;
    }
    return parts.join(" > ");
  }

  /** What the app needs to find out why a form went wrong. Never an answer: only whether there was one. */
  async function report(status) {
    const live = now(), bare = (el) => {
      const copy = (n, depth) => {
        if (n.nodeType !== 1 || depth > 7 || /^(?:script|style|svg|option)$/i.test(n.localName)) return "";
        const keep = [...n.attributes].filter((a) => /^(?:role|type|name|id|for|class|placeholder|autocomplete|accept|required|disabled|readonly|tabindex|data-testid|aria-(?:haspopup|expanded|controls|owns|labelledby|required|autocomplete|hidden|invalid|pressed))$/.test(a.name)).map((a) => ` ${a.name}="${a.value.slice(0, 60)}"`).join("");
        const text = /^(?:label|legend)$/.test(n.localName) ? [...n.childNodes].filter((c) => c.nodeType === 3).map((c) => clean(c.data)).join(" ").slice(0, 90) : [...n.childNodes].some((c) => c.nodeType === 3 && clean(c.data)) ? "…" : "";
        return `<${n.localName}${keep}>${text}${[...n.children].map((c) => copy(c, depth + 1)).join("")}</${n.localName}>`;
      };
      let box = el;
      for (let k = 0; k < 3 && box.parentElement && box.parentElement.querySelectorAll("input,select,textarea").length < 3; k++) box = box.parentElement;
      return copy(box, 0).slice(0, 1800);
    };
    const s = seen ?? look();
    await ask("report", { id, report: {
      host: location.host, path: location.pathname, version: chrome.runtime.getManifest().version, from_list: !!job, clicked: pressed,
      status: status ?? (applied ? "applied" : error ? `error: ${error}` : had ? "filled in" : s.login ? "asks to log in" : s.account ? "account page" : "no form found"),
      signs: s.kinds, popup: s.popup, no_ai: !!info, events: events.slice(-60),
      fields: [...items].map(([key, x]) => ({ label: x.field.label, type: x.field.type, required: x.field.required, hint: x.field.hint, options: x.field.options.slice(0, 12), option_count: x.field.options.length, state: x.state, source: x.source ?? (x.own ? "already there" : null), why: x.why, still_there: live.has(key), changed_by_person: touched.has(key), put_back: x.restored ?? 0,
        ...((x.state === "left" || x.restored || x.phone || x.field.type === "file") && x.field.els[0].isConnected && { html: bare(x.field.els[0]) }) })),
      unread: [...document.querySelectorAll("input:not([type=hidden]),select,textarea,[role=combobox],[contenteditable=true]")].filter((el) => el.getClientRects().length && ![...live.values()].some((f) => f.els.includes(el))).slice(0, 15).map(bare),
    } }).catch(() => {});
  }

  async function checkSent() {
    if (!sent || applied || busy || look().form || !DONE.test(document.body.innerText.slice(0, 3000))) return;
    try {
      await ask("applied");
      applied = true;
      had = true;
      error = "";
      void report();
    } catch (e) {
      error = e.message;
    }
    draw();
  }

  // The panel
  const host = document.createElement("div");
  host.id = "career-cortex";
  const root = host.attachShadow({ mode: "open" });
  // Pop-ups often close when something outside them is pressed. Using this panel shouldn't do that.
  for (const type of ["pointerdown", "mousedown", "pointerup", "mouseup", "touchstart", "click", "focusin", "keydown"]) host.addEventListener(type, (e) => e.stopPropagation());
  const framed = window.top !== window;
  root.innerHTML = `<style>
    :host { all: initial; }
    .p { position: fixed; z-index: 2147483647; right: 16px; bottom: 16px; width: min(340px, calc(100vw - 16px)); box-sizing: border-box; max-height: min(70vh, 620px); display: flex; flex-direction: column; background: #fbfcfd; color: #14181f; border: 1px solid #14181f; border-radius: 2px; font: 14px/1.45 "Segoe UI", system-ui, sans-serif; text-align: left; box-shadow: 0 12px 32px -12px rgb(0 0 0 / .4); }
    .framed .p { position: static; width: auto; max-height: none; margin: 0 0 16px; box-shadow: none; }
    header { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 8px 8px 14px; border-bottom: 1px solid #14181f; font-weight: 700; }
    header { cursor: grab; touch-action: none; user-select: none; } header span { flex: 1; } .moving header { cursor: grabbing; } .grip { border: 0; padding: 0 6px; min-width: 28px; cursor: inherit; color: #545b66; } .framed header { cursor: auto; } .framed .grip { display: none; }
    .in { overflow-y: auto; padding: 4px 14px 14px; } .shut .in { display: none; } .shut header { border: 0; }
    h2 { margin: 14px 0 4px; font-size: 14px; font-weight: 700; } p { margin: 8px 0 0; } .bad { color: #a30f25; font-weight: 600; } .dim { color: #545b66; }
    ul { list-style: none; margin: 0; padding: 0; } li { border-top: 1px solid #d5d9df; }
    button { font: inherit; color: inherit; cursor: pointer; background: none; border: 1px solid #7b828d; border-radius: 2px; padding: 6px 12px; min-height: 34px; font-weight: 600; }
    button.go { display: block; width: 100%; border: 0; padding: 7px 0; text-align: left; font-weight: 400; overflow-wrap: anywhere; } button.go b { display: block; font-weight: 600; } button.go:hover b { text-decoration: underline; }
    button:focus-visible, input:focus-visible { outline: 2px solid #c8102e; outline-offset: 2px; } .row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; } .offer { margin: 10px 0 4px; padding: 8px 10px 10px; border: 1px solid #14181f; } .offer p { margin: 0; } .offer .row { margin-top: 8px; } .stack { flex-direction: column; gap: 3px; } .text { font: inherit; width: 100%; box-sizing: border-box; padding: 6px 8px; border: 1px solid #7b828d; border-radius: 2px; background: #fff; color: inherit; } .red { background: #c8102e; border-color: #c8102e; color: #fff; }
    label { display: flex; gap: 8px; padding: 7px 0; overflow-wrap: anywhere; } label input[type=checkbox] { flex: none; width: 18px; height: 18px; margin: 1px 0 0; accent-color: #c8102e; }
  </style><div class="${framed ? "framed" : ""}"><section class="p" aria-label="Career Cortex"><header><button type="button" class="grip" aria-label="Move this panel. Drag it, or use the arrow keys." title="Drag to move">⠿</button><span></span><button type="button" class="fold" aria-expanded="true">Hide</button></header><div class="in" aria-live="polite"></div></section></div>`;
  const box = root.querySelector(".p"), body = root.querySelector(".in"), fold = root.querySelector(".fold");
  fold.onclick = () => {
    const shut = box.classList.toggle("shut");
    fold.textContent = shut ? "Show" : "Hide";
    fold.setAttribute("aria-expanded", String(!shut));
  };
  // The panel can be dragged by its top bar. It holds on to the nearest corner, so it stays in view when it grows or the window changes.
  let spot = { right: 16, bottom: 16 };
  function place() {
    if (framed) return;
    const w = Math.min(340, innerWidth - 16), x = "left" in spot ? "left" : "right", y = "top" in spot ? "top" : "bottom";
    const dx = Math.max(8, Math.min(spot[x], innerWidth - w - 8)), dy = Math.max(8, Math.min(spot[y], innerHeight - 60));
    Object.assign(box.style, { left: "auto", right: "auto", top: "auto", bottom: "auto", [x]: `${dx}px`, [y]: `${dy}px`, maxHeight: `${Math.min(innerHeight * 0.7, 620, innerHeight - dy - 8)}px` });
  }
  function moveTo(left, top) {
    const { width, height } = box.getBoundingClientRect(), right = innerWidth - left - width, bottom = innerHeight - top - height;
    spot = { ...(left < right ? { left } : { right }), ...(top < bottom ? { top } : { bottom }) };
    place();
  }
  const keepSpot = () => void chrome.storage.local.set({ spot }).catch(() => {});
  chrome.storage.local.get("spot").then((got) => { if (got.spot) spot = got.spot; place(); }, () => {});
  addEventListener("resize", place);
  const bar = root.querySelector("header"), grip = root.querySelector(".grip");
  bar.addEventListener("pointerdown", (e) => {
    if (framed || e.button || fold.contains(e.target)) return;
    const at = box.getBoundingClientRect(), dx = e.clientX - at.left, dy = e.clientY - at.top;
    bar.setPointerCapture(e.pointerId);
    box.classList.add("moving");
    const move = (m) => moveTo(m.clientX - dx, m.clientY - dy);
    const end = () => {
      bar.removeEventListener("pointermove", move);
      box.classList.remove("moving");
      keepSpot();
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", end, { once: true });
    bar.addEventListener("pointercancel", end, { once: true });
  });
  grip.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: [-40, 0], ArrowRight: [40, 0], ArrowUp: [0, -40], ArrowDown: [0, 40] }[e.key];
    if (!step) return;
    e.preventDefault();
    const at = box.getBoundingClientRect();
    moveTo(at.left + step[0], at.top + step[1]);
    keepSpot();
  });
  let choosing = false, pointing = null, note = "";
  const el = (tag, text, more = {}) => Object.assign(document.createElement(tag), { textContent: text ?? "", ...more });

  function list(title, rows) {
    if (!rows.length) return [];
    const ul = el("ul");
    for (const [, x] of rows) {
      const b = el("button", "", { type: "button", className: "go", onclick: () => jump(x.field) });
      b.append(el("b", x.field.label.slice(0, 110) + (x.field.required ? " *" : "")), el("span", x.state === "left" ? x.why : x.value.slice(0, 90) + (x.why ? ` (${x.why})` : ""), { className: "dim" }));
      const li = el("li");
      li.append(b);
      ul.append(li);
    }
    return [el("h2", `${title} (${rows.length})`), ul];
  }
  function jump(field) {
    const f = now().get(field.key) ?? field;
    if (!f.els[0].isConnected) return;
    const target = f.els[0].getClientRects().length ? f.els[0] : f.els[0].parentElement;
    target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    f.els[0].focus({ preventScroll: true });
  }
  function draw() {
    if (!started || framed && !had) return;
    const out = el("div");
    render(out);
    // Redrawing only when something changed keeps the keyboard focus and what is being typed here.
    if (out.innerHTML === body.innerHTML) return;
    const top = body.scrollTop;
    body.replaceChildren(...out.childNodes);
    body.scrollTop = top;
  }
  function render(out) {
    // A page can block everything outside its own pop-up, so the panel goes inside it.
    const holder = [...document.querySelectorAll("dialog:modal")].pop() ?? document.documentElement;
    if (framed ? !host.isConnected : host.parentNode !== holder) framed ? document.body.prepend(host) : holder.append(host);
    const fields = now();
    for (const [key, x] of items) {
      const live = fields.get(key);
      if (!live || busy) continue;
      // The panel shows what is in the field now, whoever put it there.
      if (x.state === "left" && live.value) Object.assign(x, { state: "filled", value: live.value, why: "", own: true });
      else if (["filled", "check"].includes(x.state) && live.value && !x.resume) x.value = live.value;
      else if (["filled", "check"].includes(x.state) && !live.value) Object.assign(x, { state: "left", why: "This is empty now" });
    }
    const all = [...items].filter(([, x]) => x.state !== "new"), of = (s) => all.filter(([, x]) => x.state === s);
    root.querySelector("header span").textContent = applied ? "Marked as applied" : busy ? "Filling in the form" : had ? "Check, then submit" : "Waiting for the form";
    if (error) out.append(el("p", error, { className: "bad" }));
    if (applied) return out.append(el("p", "It's in your applied list in Career Cortex."));
    if (error && !busy) {
      const row = el("div", "", { className: "row" });
      row.append(el("button", "Try again", { type: "button", onclick: () => { tried = ""; void scan(); } }));
      out.append(row);
    }
    if (pointing && !busy) return out.append(...pointer());
    if (choosing && !busy) {
      out.append(...chooser());
      if (choosing) return;
    }
    if ([...items.values()].some((x) => x.resume && x.state === "filled")) out.append(el("p", which));
    if (info) out.append(el("p", info));
    if (!had) return void out.append(el("p", seen?.login ? "This page asks you to log in. Do that first, and the form is filled in after it opens." : seen?.account ? "This looks like an account or profile page, not an application. It's yours to fill in or skip." : "Press Apply on this page to open the form. It's filled in when it opens."));
    if (offer && fields.get(offer)?.value && !busy) {
      const f = fields.get(offer), line = el("div", "", { className: "offer" }), row = el("div", "", { className: "row" });
      line.append(el("p", `Keep your answer to "${f.label.slice(0, 80)}" for next time?`), row);
      row.append(el("button", "Keep it", { type: "button", className: "red", onclick: () => keep([f]) }), el("button", "No", { type: "button", onclick: () => { offer = ""; draw(); } }));
      out.append(line);
    }
    if (of("waiting").length) out.append(el("p", `Ollama is working on ${of("waiting").length} more.`, { className: "dim" }));
    const left = of("left");
    const kept = places.filter((p) => p.done);
    for (const p of kept) if (p.state !== "filled") left.push([p.selector, placeRow(p)]);
    out.append(...list("Written or chosen by AI. Check these", of("check")), ...list("Left for you", [...left.filter(([, x]) => x.field.required), ...left.filter(([, x]) => !x.field.required)]), ...list("Filled in", [...of("filled"), ...kept.filter((p) => p.state === "filled").map((p) => [p.selector, placeRow(p)])]));
    if (!all.length || busy) return;
    {
      const row = el("div", "", { className: "row" });
      row.append(el("button", "Remember my answers", { type: "button", onclick: () => { choosing = true; offer = ""; note = ""; draw(); body.querySelector("input")?.focus(); } }), el("button", "Add a field", { type: "button", onclick: () => { pointing = {}; note = ""; draw(); } }));
      if (job) row.append(el("button", "Mark as applied", { type: "button", onclick: async () => { try { await ask("applied"); applied = true; void report(); } catch (e) { error = e.message; } draw(); } }));
      out.append(row);
    }
    if (note) out.append(el("p", note));
  }
  const placeRow = (p) => ({ field: { key: p.selector, label: p.label, els: [p.el] }, state: p.state, value: p.value, why: p.why });
  /** Whether an answer is the person's to keep. Consent, files and passwords never are, and contact details are in Your details already. */
  const canKeep = (f) => !!f?.value && !["file", "tick"].includes(f.type) && !/\bi (?:agree|accept|consent|acknowledge|confirm|have read)\b|privacy (?:policy|notice)|terms (?:of|and)|verification|one.?time|security code/i.test(f.label) && !f.phone && !/^(?:(?:first|last|full|legal|given|family|sur|preferred)\s?)*name$|^e-?mail/i.test(f.label) && !f.els.some((e) => e.type === "password");
  async function keep(list, place) {
    const answers = list.map(({ els, ...f }) => ({ ...f, options: items.get(f.key)?.field.options ?? f.options }));
    offer = "";
    try {
      const { kept, in_details: moved } = answers.length || place ? await ask("remember", { page: page(), answers, place }) : { kept: 0 };
      note = kept < answers.length ? `${kept} kept. The rest have no clear question, or depend on a company or country the app doesn't know.` : moved ? `${kept} kept, ${moved} of them in Your details.` : `${kept} kept. You can change them in Your details.`;
    } catch (e) {
      note = e.message;
    }
    choosing = false;
    draw();
  }
  /** Lets the person point at something on the page and keep what's in it. */
  function pointer() {
    const row = el("div", "", { className: "row" }), stop = el("button", "Cancel", { type: "button", onclick: () => { pointing = null; draw(); } });
    if (!pointing.el) return row.append(stop), [el("h2", "Add a field"), el("p", "Fill it in first. Then click it on the page."), row];
    const name = el("input", "", { type: "text", className: "text", maxLength: 200, value: pointing.label }), value = el("input", "", { type: "text", className: "text", maxLength: 1000, value: pointing.value });
    const wrap = (text, input) => { const l = el("label", "", { className: "stack" }); l.append(el("b", text), input); return l; };
    row.append(el("button", "Keep it", { type: "button", className: "red", onclick: () => {
      if (!clean(name.value) || !clean(value.value)) return;
      const place = { selector: addressOf(pointing.el), label: clean(name.value), value: clean(value.value) };
      pointing = null;
      void keep([], place);
    } }), stop);
    return [el("h2", "Add a field"), wrap("What it asks", name), wrap("Your answer", value), row];
  }
  document.addEventListener("click", (e) => {
    if (!pointing || pointing.el || !e.isTrusted || e.composedPath().includes(host)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const hit = e.composedPath()[0], at = hit.closest?.("input,select,textarea,button,[contenteditable=true],[role=combobox],[role=radio],[role=option],[aria-pressed],label") ?? hit;
    const target = at.tagName === "LABEL" ? at.control ?? at : at;
    if (/^(?:password|file)$/.test(target.type) || target.type === "checkbox" || RISKY.test(clean(target.tagName === "BUTTON" ? target.textContent : ""))) {
      note = "";
      pointing = null;
      error = "";
      draw();
      return void body.append(el("p", "That one can't be kept. Passwords, files, agreements and buttons stay yours."));
    }
    const known = read().find((f) => f.els.includes(target));
    pointing = { el: target, label: known?.label ?? clean(target.getAttribute("aria-label") || target.placeholder || ""), value: clean(target.tagName === "SELECT" ? target.selectedOptions[0]?.textContent : target.value ?? target.textContent).slice(0, 1000) };
    draw();
    body.querySelector("input")?.focus();
  }, true);
  /** Lets the person pick which answers to keep for the next form. */
  function chooser() {
    const own = [...now().values()].filter((f) => canKeep(f) && (!items.has(f.key) || items.get(f.key).state !== "filled" || items.get(f.key).own || touched.has(f.key)));
    if (!own.length) {
      choosing = false;
      return [el("p", "Answer the fields left for you first. Then you can keep those answers for the next form. If one is missing here, use Add a field.")];
    }
    const picks = own.map((f) => {
      const label = el("label"), input = el("input", "", { type: "checkbox" });
      const text = el("span");
      text.append(el("b", f.label.slice(0, 110)), document.createElement("br"), f.value.slice(0, 120));
      label.append(input, text);
      return { f, input, label };
    });
    const row = el("div", "", { className: "row" });
    row.append(el("button", "Keep these", { type: "button", className: "red", onclick: () => keep(picks.filter((p) => p.input.checked).map((p) => p.f)) }),
      el("button", "Tick all", { type: "button", onclick: () => picks.forEach((p) => { p.input.checked = true; }) }),
      el("button", "Cancel", { type: "button", onclick: () => { choosing = false; draw(); } }));
    return [el("h2", "Keep which answers?"), ...picks.map((p) => p.label), row];
  }

  // What the person changes themselves is never touched again, and can be kept for next time.
  let last = new Map();
  const remember = () => { last = new Map([...now()].map(([key, f]) => [key, f.value])); };
  const mine = (key) => {
    touched.add(key);
    if (canKeep(now().get(key))) offer = key;
  };
  const fromPage = (e) => !filling && e.isTrusted && started && !e.composedPath().includes(host);
  document.addEventListener("input", (e) => {
    if (!fromPage(e)) return;
    const el = e.composedPath()[0], hit = [...now()].find(([, f]) => f.els.includes(el) || f.phone && codeOf(f.els[0]) === el);
    if (hit) touched.add(hit[0]);
  }, true);
  const after = (e) => {
    if (e.type === "change" && e.composedPath()[0]?.type === "file" && started) watch();
    if (!fromPage(e) || busy) return;
    const el = e.composedPath()[0];
    setTimeout(() => {
      if (busy || filling || choosing || pointing) return;
      for (const [key, f] of now()) {
        const was = last.get(key) ?? "";
        // A click can change a choice anywhere on the page. Typed fields only count when it was that field.
        if (f.value !== was && (f.els.includes(el) || !["text", "long", "file"].includes(f.type))) mine(key);
        else if (f.phone && codeOf(f.els[0])?.contains(el)) touched.add(key);
      }
      remember();
      draw();
    }, 250);
  };
  document.addEventListener("change", after, true);
  document.addEventListener("click", after, true);
  document.addEventListener("drop", () => started && watch(), true);

  let timer = 0;
  const lookAgain = () => {
    timer ||= setTimeout(() => { timer = 0; if (!error || error !== tried) void scan(); void checkSent(); }, 500);
  };
  function start() {
    started = true;
    new MutationObserver((list) => list.some((m) => !host.contains(m.target)) && lookAgain()).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "open", "aria-hidden", "aria-modal", "class", "style", "disabled"] });
    document.addEventListener("submit", () => { sent = true; }, true);
    document.addEventListener("click", (e) => { if (e.isTrusted && /submit|apply|send/i.test(clean(e.target.closest?.("button,input[type=submit]")?.textContent || e.target.value))) sent = true; }, true);
    lookAgain();
  }
  chrome.runtime.onMessage.addListener((m) => {
    if (m?.type !== "start") return;
    tried = "";
    pressed = true;
    started ? lookAgain() : start();
    setTimeout(() => {
      if (framed && !had) return;
      draw();
      if (!had) void report();
    }, 900);
  });
  ask("hello").then((known) => {
    if (!known?.job && !known?.filled || known.applied) return;
    sent = known.filled; // This page came after a form that was filled in.
    start();
  }, () => {});
})();
