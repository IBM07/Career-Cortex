// Fills in the form on this page and shows a panel with what is done and what is left.
(() => {
  if (globalThis.cortexApply) return;
  globalThis.cortexApply = true;
  const { read, options, fill, attach, wait, clean } = globalThis.cortexForm;
  const DONE = /thank(?:s| you)[^.!]{0,40}\b(?:for (?:applying|your application|submitting)|application)|application (?:has been |was |is )?(?:successfully )?(?:submitted|received|sent|complete)|we(?:'ve| have) received your application|successfully (?:submitted|applied)/i;
  const ask = async (type, more = {}) => {
    const got = await chrome.runtime.sendMessage({ type, ...more });
    if (got?.error) throw new Error(got.error);
    return got?.data;
  };
  const page = () => ({ url: location.href, title: document.title, text: clean(document.body.innerText).slice(0, 20000) });

  /** key: {field, state: "filled" | "check" | "left" | "waiting", value, why} */
  const items = new Map(), touched = new Set();
  let filling = false, which = "", started = false, busy = false, job = null, info = "", error = "", applied = false, had = false, sent = false, tried = "";

  const isForm = (fields) => fields.length >= 3 && fields.some((f) => /e-?mail/i.test(f.label + f.hint)) && fields.some((f) => f.type === "file" || /name/i.test(f.label));
  const now = () => new Map(read().map((f) => [f.key, f]));

  async function settle(key, answer) {
    const item = items.get(key);
    if (!item || item.state !== "waiting" && item.state !== "new") return;
    item.why = answer.why ?? "";
    item.state = "left";
    if (answer.value === null || touched.has(key)) return;
    if (answer.source === "resume") {
      item.resume = true;
      return;
    }
    filling = true; // Ticking a box by script looks the same as the person doing it.
    const filled = await fill(item.field, answer.value).finally(() => { filling = false; });
    if (!filled) {
      item.why = "It couldn't be filled in here";
      return;
    }
    item.value = now().get(key)?.value ?? answer.value;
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
    if (!item) return;
    try {
      const { data, name } = await ask("resume");
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      if (attach(item.field, new File([bytes], name, { type: "application/pdf" }))) Object.assign(item, { state: "filled", value: name });
      else item.why = "Attach your resume here";
    } catch (e) {
      item.why = e.message;
    }
    // Some sites read the resume and overwrite fields with what they make of it.
    await wait(4000);
    const after = now();
    for (const [key, x] of items) {
      const f = after.get(key);
      if (!f || !["text", "long"].includes(f.type) || !["filled", "check"].includes(x.state) || touched.has(key) || f.value === x.value) continue;
      Object.getOwnPropertyDescriptor((f.type === "long" ? HTMLTextAreaElement : HTMLInputElement).prototype, "value").set.call(f.els[0], "");
      await fill(f, x.value);
    }
  }

  async function scan() {
    if (busy || !started || applied) return;
    const fields = read();
    if (!had && !isForm(fields)) return;
    const fresh = fields.filter((f) => !items.has(f.key));
    if (!fresh.length) return;
    busy = true;
    had = true;
    error = "";
    try {
      for (const f of fresh) {
        items.set(f.key, { field: f, state: f.value ? "filled" : "new", value: f.value, why: "", own: !!f.value });
        if (!f.value) await options(f);
      }
      draw();
      const open = fresh.filter((f) => !f.value);
      const got = await ask("answers", { page: page(), fields: open.map(({ els, ...f }) => f) });
      job = got.job;
      info = got.no_ai ? "This company doesn't accept answers written by AI, so nothing was drafted." : "";
      which = got.resume?.made_for_job ? "Your resume for this job is attached." : "Your main resume is attached.";
      for (const key of got.pending) if (items.has(key)) items.get(key).state = "waiting";
      for (const [key, a] of Object.entries(got.answers)) await settle(key, a);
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
    draw();
  }

  async function checkSent() {
    if (!sent || applied || busy || isForm(read()) || !DONE.test(document.body.innerText.slice(0, 3000))) return;
    try {
      await ask("applied");
      applied = true;
      had = true;
      error = "";
    } catch (e) {
      error = e.message;
    }
    draw();
  }

  // The panel
  const host = document.createElement("div");
  host.id = "career-cortex";
  const root = host.attachShadow({ mode: "open" });
  const framed = window.top !== window;
  root.innerHTML = `<style>
    :host { all: initial; }
    .p { position: fixed; z-index: 2147483647; right: 16px; bottom: 16px; width: min(340px, calc(100vw - 32px)); max-height: min(70vh, 620px); display: flex; flex-direction: column; background: #fbfcfd; color: #14181f; border: 1px solid #14181f; border-radius: 2px; font: 14px/1.45 "Segoe UI", system-ui, sans-serif; text-align: left; box-shadow: 0 12px 32px -12px rgb(0 0 0 / .4); }
    .framed .p { position: static; width: auto; max-height: none; margin: 0 0 16px; box-shadow: none; }
    header { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 8px 8px 14px; border-bottom: 1px solid #14181f; font-weight: 700; }
    .in { overflow-y: auto; padding: 4px 14px 14px; } .shut .in { display: none; } .shut header { border: 0; }
    h2 { margin: 14px 0 4px; font-size: 14px; font-weight: 700; } p { margin: 8px 0 0; } .bad { color: #a30f25; font-weight: 600; } .dim { color: #545b66; }
    ul { list-style: none; margin: 0; padding: 0; } li { border-top: 1px solid #d5d9df; }
    button { font: inherit; color: inherit; cursor: pointer; background: none; border: 1px solid #7b828d; border-radius: 2px; padding: 6px 12px; min-height: 34px; font-weight: 600; }
    button.go { display: block; width: 100%; border: 0; padding: 7px 0; text-align: left; font-weight: 400; overflow-wrap: anywhere; } button.go b { display: block; font-weight: 600; } button.go:hover b { text-decoration: underline; }
    button:focus-visible, input:focus-visible { outline: 2px solid #c8102e; outline-offset: 2px; } .row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; } .red { background: #c8102e; border-color: #c8102e; color: #fff; }
    label { display: flex; gap: 8px; padding: 7px 0; overflow-wrap: anywhere; } label input { flex: none; width: 18px; height: 18px; margin: 1px 0 0; accent-color: #c8102e; }
  </style><div class="${framed ? "framed" : ""}"><section class="p" aria-label="Career Cortex"><header><span></span><button type="button" class="fold" aria-expanded="true">Hide</button></header><div class="in" aria-live="polite"></div></section></div>`;
  const box = root.querySelector(".p"), body = root.querySelector(".in"), fold = root.querySelector(".fold");
  fold.onclick = () => {
    const shut = box.classList.toggle("shut");
    fold.textContent = shut ? "Show" : "Hide";
    fold.setAttribute("aria-expanded", String(!shut));
  };
  let choosing = false, note = "";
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
    const f = now().get(field.key) ?? field, target = f.els[0].getClientRects().length ? f.els[0] : f.els[0].parentElement;
    target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    f.els[0].focus({ preventScroll: true });
  }
  function draw() {
    if (!started) return;
    if (!host.isConnected) framed ? document.body.prepend(host) : document.documentElement.append(host);
    const fields = now();
    for (const [key, x] of items) if (x.state === "left" && fields.get(key)?.value) Object.assign(x, { state: "filled", value: fields.get(key).value, why: "", own: true });
    const top = body.scrollTop, all = [...items].filter(([, x]) => x.state !== "new"), of = (s) => all.filter(([, x]) => x.state === s);
    root.querySelector("header span").textContent = applied ? "Marked as applied" : busy ? "Filling in the form" : "Check, then submit";
    body.replaceChildren();
    if (error) body.append(el("p", error, { className: "bad" }));
    if (applied) return body.append(el("p", "It's in your applied list in Career Cortex."));
    if (error && !busy) {
      const row = el("div", "", { className: "row" });
      row.append(el("button", "Try again", { type: "button", onclick: () => { tried = ""; void scan(); } }));
      body.append(row);
    }
    if (choosing && !busy) {
      body.append(...chooser());
      if (choosing) return;
    }
    if ([...items.values()].some((x) => x.resume && x.state === "filled")) body.append(el("p", which));
    if (info) body.append(el("p", info));
    if (!had) return body.append(el("p", "No application form was found on this page. If it opens after you press Apply, do that first."));
    if (of("waiting").length) body.append(el("p", `Ollama is working on ${of("waiting").length} more.`, { className: "dim" }));
    const left = of("left");
    body.append(...list("Written or chosen by AI. Check these", of("check")), ...list("Left for you", [...left.filter(([, x]) => x.field.required), ...left.filter(([, x]) => !x.field.required)]), ...list("Filled in", of("filled")));
    if (!all.length || busy) return void (body.scrollTop = top);
    {
      const row = el("div", "", { className: "row" });
      row.append(el("button", "Remember my answers", { type: "button", onclick: () => { choosing = true; note = ""; draw(); body.querySelector("input")?.focus(); } }));
      if (job) row.append(el("button", "Mark as applied", { type: "button", onclick: async () => { try { await ask("applied"); applied = true; } catch (e) { error = e.message; } draw(); } }));
      body.append(row);
    }
    if (note) body.append(el("p", note));
    body.scrollTop = top;
  }
  /** Lets the person pick which of their own answers to keep for the next form. */
  function chooser() {
    const fields = now(), own = [...items].filter(([key, x]) => x.state !== "filled" || x.own || touched.has(key)).map(([key]) => fields.get(key)).filter((f) => f?.value && !["file", "tick"].includes(f.type));
    if (!own.length) {
      choosing = false;
      return [el("p", "Answer the fields left for you first. Then you can keep those answers for the next form.")];
    }
    const picks = own.map((f) => {
      const label = el("label"), input = el("input", "", { type: "checkbox" });
      const text = el("span");
      text.append(el("b", f.label.slice(0, 110)), document.createElement("br"), f.value.slice(0, 120));
      label.append(input, text);
      return { f, input, label };
    });
    const row = el("div", "", { className: "row" });
    row.append(el("button", "Keep these", { type: "button", className: "red", onclick: async () => {
      const answers = picks.filter((p) => p.input.checked).map(({ f: { els, ...f } }) => ({ ...f, options: items.get(f.key)?.field.options ?? f.options }));
      try {
        const { kept } = answers.length ? await ask("remember", { page: page(), answers }) : { kept: 0 };
        note = kept === answers.length ? `${kept} kept. You can change them in Your details.` : `${kept} kept. The rest depend on a company or country the app doesn't know.`;
      } catch (e) {
        note = e.message;
      }
      choosing = false;
      draw();
    } }), el("button", "Cancel", { type: "button", onclick: () => { choosing = false; draw(); } }));
    return [el("h2", "Keep which answers?"), ...picks.map((p) => p.label), row];
  }

  document.addEventListener("input", (e) => {
    if (filling || !e.isTrusted || e.composedPath()[0]?.getRootNode() === root) return;
    const hit = [...items].find(([, x]) => x.field.els.includes(e.composedPath()[0]));
    if (hit) touched.add(hit[0]);
  }, true);
  document.addEventListener("click", (e) => {
    const hit = !filling && e.isTrusted && [...items].find(([, x]) => x.field.els.some((b) => b === e.composedPath()[0] || b.tagName === "BUTTON" && b.contains(e.target)));
    if (hit) touched.add(hit[0]);
  }, true);
  document.addEventListener("change", (e) => e.isTrusted && e.composedPath()[0]?.getRootNode() !== root && !choosing && setTimeout(draw, 60), true);

  let timer = 0;
  const look = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (!error || error !== tried) void scan(); void checkSent(); }, 500);
  };
  function start() {
    started = true;
    new MutationObserver((list) => list.some((m) => !host.contains(m.target)) && look()).observe(document.documentElement, { childList: true, subtree: true });
    document.addEventListener("submit", () => { sent = true; }, true);
    document.addEventListener("click", (e) => { if (e.isTrusted && /submit|apply|send/i.test(clean(e.target.closest?.("button,input[type=submit]")?.textContent || e.target.value))) sent = true; }, true);
    look();
  }
  chrome.runtime.onMessage.addListener((m) => {
    if (m?.type !== "start") return;
    tried = "";
    started ? look() : start();
    setTimeout(() => { if (had || !framed) draw(); }, 900);
  });
  ask("hello").then((known) => {
    if (!known?.job && !known?.filled || known.applied) return;
    sent = known.filled; // This page came after a form that was filled in.
    start();
  }, () => {});
})();
