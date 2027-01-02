// Reads the fields of an application form and fills them in. It never presses a submit button or ticks a consent box.
(() => {
  if (globalThis.cortexForm) return;
  const clean = (t) => (t ?? "").replace(/[\s\u200b]+/g, " ").trim();
  const MARK = /\s*(?:[*✱]|\((?:required|optional)\))\s*$/i;

  /** Every element under `root`, including those inside open shadow roots. */
  function* all(root, selector) {
    for (const el of root.querySelectorAll("*")) {
      if (el.matches(selector)) yield el;
      if (el.shadowRoot && el.id !== "career-cortex") yield* all(el.shadowRoot, selector);
    }
  }
  const up = (el) => el.parentElement ?? el.getRootNode().host ?? null;
  const shown = (el) => !el.closest("[aria-hidden=true],[hidden]") && (el.getClientRects().length > 0 || document.hidden);
  const byId = (el, ids) => clean((ids ?? "").split(/\s+/).map((id) => id && el.getRootNode().getElementById?.(id)?.textContent).filter(Boolean).join(" "));

  const CONTROLS = "input:not([type=hidden]),select,textarea";
  const GENERIC = /^(?:select|choose|attach|upload|browse|enter manually|type here|start typing|select an option|choose (?:a )?file|upload (?:a )?file)[\s.…]*$/i;
  const TITLES = "legend,label,.application-label,h2,h3,h4,[class*=label i],[class*=question i],[class*=title i],[class*=heading i]";
  const title = (el) => clean((el.querySelector?.(".application-label") ?? el).textContent);

  /** The question that these controls answer, as {text, el}. Empty if that isn't clear: a label next to another field might belong to that one. */
  function labelOf(els) {
    const el = els[0], group = els.length > 1 || /radio|checkbox/.test(el.type);
    if (!group) {
      const own = [el.labels?.[0], ...(el.getAttribute("aria-labelledby") ?? "").split(/\s+/).map((id) => id && el.getRootNode().getElementById?.(id))].find((x) => x && title(x) && !GENERIC.test(title(x)));
      if (own) return { text: title(own), el: own };
      const said = clean(el.getAttribute("aria-label"));
      if (said && !GENERIC.test(said)) return { text: said };
    }
    const mine = new Set(els), options = new Set(els.flatMap((e) => [e.closest("label"), ...[...(e.labels ?? [])].filter((l) => l.htmlFor === e.id)]));
    const inside = (c) => mine.has(c) || els.some((e) => e.tagName === "BUTTON" && e.parentElement.contains(c));
    for (let box = el, depth = 0; box && depth < 10; box = up(box), depth++) {
      if (box !== el && box.querySelector) {
        if (box.matches("form,body,main")) break;
        if ([...box.querySelectorAll(CONTROLS)].some((c) => !inside(c) && !c.closest("[aria-hidden=true]") && !/captcha/i.test(c.name + c.id) && c.tabIndex >= 0)) break;
      }
      const name = byId(box, box.getAttribute("aria-labelledby"));
      if (name && box !== el && !GENERIC.test(name)) return { text: name };
      if (!els.every((e) => box.contains(e))) continue;
      for (const t of box.querySelectorAll(TITLES)) {
        if (options.has(t) || [...options].some((o) => o?.contains(t)) || t.contains(el) || t.querySelector(CONTROLS + ",button") || t.closest("button")) continue;
        if (!(t.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) || !title(t) || GENERIC.test(title(t))) continue;
        return { text: title(t), el: t };
      }
    }
    return { text: clean(el.getAttribute("description")) };
  }

  const optionText = (el) => clean([...(el.labels ?? [])].pop()?.textContent) || clean(el.getAttribute("aria-label")) || byId(el, el.getAttribute("aria-labelledby")) || clean(el.parentElement?.textContent) || clean(el.value);
  const isPicker = (el) => el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list" || el.getAttribute("aria-haspopup") === "listbox";

  /** [{key, label, type, options, required, value, hint, els}] in page order. Types: text, long, choice, many, picker, file, tick. */
  function read(root = document) {
    const fields = [], groups = new Map(), used = new Set();
    const add = (els, type, more = {}) => {
      const el = els[0], found = labelOf(els), label = more.label ?? found.text;
      const required = els.some((e) => e.required || e.getAttribute("aria-required") === "true") || /[*✱]\s*$/.test(label) || /\(required\)\s*$/i.test(label) || /(?:^|[_\s-])required/i.test(found.el?.className ?? "") || !!found.el?.querySelector?.("[class*=required i]");
      let text = label;
      while (MARK.test(text)) text = text.replace(MARK, "");
      const base = `${type}|${text}|${type === "file" ? el.id || el.name : ""}`;
      let key = base;
      for (let n = 2; used.has(key); n++) key = `${base}#${n}`;
      used.add(key);
      fields.push({ key, type, label: text.slice(0, 1500), required, options: [], value: "", hint: clean(`${el.name ?? ""} ${el.id ?? ""} ${el.autocomplete ?? ""} ${el.type ?? ""}`), els, ...more, label: text.slice(0, 1500) });
    };
    for (const el of all(root, "input,select,textarea,button,[role=combobox]:not(input)")) {
      const type = el.tagName === "INPUT" ? el.type : "";
      if (el.tagName === "BUTTON") {
        // A pair of Yes and No buttons, which Ashby uses in place of radio buttons.
        const pair = el.parentElement && [...el.parentElement.children].filter((b) => b.tagName === "BUTTON");
        if (pair?.length === 2 && pair[0] === el && /^yes$/i.test(clean(el.textContent)) && /^no$/i.test(clean(pair[1].textContent)))
          add(pair, "choice", { options: ["Yes", "No"], value: clean(pair.find((b) => b.getAttribute("aria-pressed") === "true" || /active|selected/i.test(b.className))?.textContent) });
        continue;
      }
      if (el.disabled || /^(?:hidden|password|submit|button|image|reset|search)$/.test(type) || /captcha/i.test(`${el.name} ${el.id} ${el.className}`) || el.closest("[class*=captcha i],[id*=captcha i],[role=search],[role=listbox]")) continue;
      if (type === "file") {
        add([el], "file", { value: [...el.files].map((f) => f.name).join(", ") });
        continue;
      }
      if (type === "checkbox" && [...(el.parentElement?.children ?? [])].filter((b) => b.tagName === "BUTTON").length === 2) continue; // Behind a Yes and No pair.
      if (type === "radio" || type === "checkbox") {
        const box = el.closest("fieldset,[role=radiogroup],[role=group],ul");
        const near = el.name && [...all(root, `input[type=${type}]`)].filter((x) => x.name === el.name && x.form === el.form);
        const id = type === "radio" && near ? el.name : box ?? (near && near.length > 1 ? el.name : el);
        if (!groups.has(id)) groups.set(id, []);
        groups.get(id).push(el);
        if (groups.get(id).length === 1) fields.push({ group: groups.get(id), type });
        continue;
      }
      if (!shown(el)) continue;
      if (el.tagName === "SELECT") {
        const options = [...el.options].filter((o) => o.value && !o.disabled).map((o) => clean(o.textContent));
        add([el], el.multiple ? "many" : "choice", { options, value: el.value ? clean(el.selectedOptions[0]?.textContent) : "" });
      } else if (isPicker(el)) {
        const box = el.closest("[class*=control i]") ?? el.parentElement;
        const chosen = [...(box?.querySelectorAll("[class*=single-value i],[class*=singleValue i],[class*=multi-value__label i]") ?? [])].map((x) => clean(x.textContent)).join(", ");
        add([el], "picker", { value: chosen || clean(el.value) });
      } else add([el], el.tagName === "TEXTAREA" ? "long" : "text", { value: el.value.trim() });
    }
    // Groups of round or square boxes are complete only now.
    return fields.map((f) => {
      if (!f.group) return f;
      const els = f.group, alone = f.type === "checkbox" && els.length === 1;
      const more = alone ? { label: clean(`${labelOf(els).text} ${optionText(els[0])}`) } : {};
      const at = fields.length;
      add(els, alone ? "tick" : f.type === "radio" ? "choice" : "many", { ...more, options: alone ? [] : els.map(optionText), value: els.filter((e) => e.checked).map(optionText).join(", ") });
      return fields.splice(at, 1)[0];
    }).filter((f) => f.label);
  }

  // A hidden tab slows timers down to one a second, but not messages.
  const wait = (ms) => new Promise((done) => {
    const end = performance.now() + ms, { port1, port2 } = new MessageChannel();
    port1.onmessage = () => (performance.now() < end ? setTimeout(() => port2.postMessage(0), document.hidden ? 0 : 15) : (port1.close(), done()));
    port2.postMessage(0);
  });
  const until = async (test, ms) => {
    for (const end = performance.now() + ms; ;) {
      const got = test();
      if (got || performance.now() > end) return got;
      await wait(30);
    }
  };
  const fire = (el, ...names) => names.forEach((n) => el.dispatchEvent(n.startsWith("mouse") || n === "click" ? new MouseEvent(n, { bubbles: true, cancelable: true, composed: true, button: 0 }) : new Event(n, { bubbles: true, composed: true })));
  function type(el, text) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, text); // Past the page's own copy of the value, so it notices.
    fire(el, "input", "change");
  }
  const key = (el, name) => el.dispatchEvent(new KeyboardEvent("keydown", { key: name, code: name, bubbles: true, composed: true }));

  const same = (a, b) => clean(a).toLowerCase() === clean(b).toLowerCase();
  /** The option elements of an open list. */
  const listOf = (el) => {
    const root = el.getRootNode(), id = el.getAttribute("aria-controls") || el.getAttribute("aria-owns");
    const list = (id && root.getElementById?.(id)) || el.closest("[class*=container i]")?.querySelector("[role=listbox],[class*=menu i]") || [...document.querySelectorAll("[role=listbox]")].filter((x) => x.getClientRects().length).pop();
    return list ? [...list.querySelectorAll("[role=option]")].filter((o) => clean(o.textContent) && o.getAttribute("aria-disabled") !== "true") : [];
  };
  async function open(el) {
    const box = el.closest("[class*=control i]") ?? el;
    el.focus({ preventScroll: true });
    if (el.getAttribute("aria-expanded") !== "true") fire(box, "mousedown", "mouseup", "click");
    return until(() => { const o = listOf(el); return o.length && o; }, 350);
  }
  async function shut(el) {
    key(el, "Escape");
    el.blur();
    await wait(20);
  }
  /** Reads what a dropdown offers. Long lists that load while typing give nothing. */
  async function options(field) {
    if (field.type !== "picker" || field.value) return;
    const list = await open(field.els[0]);
    field.options = (list || []).slice(0, 300).map((o) => clean(o.textContent));
    await shut(field.els[0]);
  }

  /** Puts a value in a field. Returns whether it stayed there. Fields that already have an answer are left alone. */
  async function fill(field, value) {
    const el = field.els[0];
    const now = read().find((f) => f.key === field.key);
    if (!el.isConnected || !now || now.value) return false;
    if (field.type === "text" || field.type === "long") {
      type(el, value);
      el.dispatchEvent(new FocusEvent("blur", { bubbles: false }));
      fire(el, "focusout");
      return el.value !== "";
    }
    if (field.type === "choice" && el.tagName === "SELECT") {
      const o = [...el.options].find((x) => same(x.textContent, value));
      if (!o) return false;
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(el, o.value);
      fire(el, "input", "change");
      return el.value === o.value;
    }
    if (field.type === "choice") {
      const i = field.options.findIndex((o) => same(o, value)), target = field.els[i];
      if (!target || target.type === "submit" && !/^(?:yes|no)$/i.test(clean(target.textContent))) return false;
      target.click();
      await wait(20);
      return target.tagName === "BUTTON" || target.checked;
    }
    if (field.type === "picker") {
      let list = (await open(el)) || [];
      let hit = list.find((o) => same(o.textContent, value));
      if (!hit && el.tagName === "INPUT") {
        // Places are looked up while typing, by city. The one in the right country is chosen.
        const [city, ...rest] = clean(value).toLowerCase().split(", ");
        type(el, clean(value).slice(0, city.length));
        const starts = (o) => { const t = clean(o.textContent).toLowerCase(); return t.startsWith(city) && rest.every((x) => t.includes(x)); };
        hit = await until(() => listOf(el).find((o) => same(o.textContent, value)) || listOf(el).find(starts), 2500);
        if (!hit) type(el, "");
      }
      if (!hit) return shut(el), false;
      fire(hit, "mouseover", "mousedown", "mouseup", "click");
      await wait(40);
      const after = read().find((f) => f.key === field.key);
      el.blur();
      return !!after?.value;
    }
    if (field.type === "many" && el.type === "checkbox") {
      const target = field.els[field.options.findIndex((o) => same(o, value))];
      target?.click();
      await wait(20);
      return !!target?.checked;
    }
    return false; // Single boxes ask for consent, so they are the person's.
  }
  function attach(field, file) {
    const el = field.els[0], data = new DataTransfer();
    if (!el.isConnected || el.files.length) return false;
    data.items.add(file);
    el.files = data.files;
    fire(el, "input", "change");
    return true;
  }

  globalThis.cortexForm = { read, options, fill, attach, wait, clean };
})();
