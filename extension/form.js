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
  /** What an upload box says about itself, which isn't what it is for. */
  const UPLOAD = /^total \d+ files? selected$|^(?:drop|drag|select|choose|click|upload|browse|attach|add|file)\b.*\b(?:files?|pdf|docx?|here|drop|browse|select|device|computer)\b|\.docx?\b|^(?:pdf|docx?)\b|^no file|max(?:imum)? .*mb/i;
  const FILE_NAME = /[\w)\]-]\s?\.{1,4}(?:pdf|docx?|rtf|odt)\b/i;
  const SEARCH = /^(?:search|suche|buscar|rechercher|pesquisar|cerca|zoeken)\b.{0,12}$/i;
  const GENERIC = /^(?:select|choose|attach|upload|browse|enter manually|type here|start typing|select an option|choose (?:a )?file|upload (?:a )?file)[\s.…]*$/i;
  const TITLES = "legend,label,.application-label,h2,h3,h4,[class*=label i],[class*=question i],[class*=title i],[class*=heading i]";
  const title = (el) => clean((el.querySelector?.(".application-label") ?? el).textContent);

  /** The question that these controls answer, as {text, el}. Empty if that isn't clear: a label next to another field might belong to that one. */
  function labelOf(els) {
    const file = els[0].type === "file", vague = (t) => GENERIC.test(t) || file && (UPLOAD.test(t) || FILE_NAME.test(t));
    const el = els[0], group = els.length > 1 || /radio|checkbox/.test(el.type);
    if (!group) {
      const own = [el.labels?.[0], ...(el.getAttribute("aria-labelledby") ?? "").split(/\s+/).map((id) => id && el.getRootNode().getElementById?.(id))].find((x) => x && title(x) && !vague(title(x)));
      if (own) return { text: title(own), el: own };
      const said = clean(el.getAttribute("aria-label"));
      if (said && !vague(said)) return { text: said };
    }
    const mine = new Set(els), options = new Set(els.flatMap((e) => [e.closest("label"), ...[...(e.labels ?? [])].filter((l) => l.htmlFor === e.id)]));
    const inside = (c) => mine.has(c) || els.some((e) => e.tagName === "BUTTON" && e.parentElement.contains(c));
    for (let box = el, depth = 0; box && depth < 10; box = up(box), depth++) {
      if (box !== el && box.querySelector) {
        if (box.matches("form,body,main")) break;
        if ([...box.querySelectorAll(CONTROLS)].some((c) => !inside(c) && !c.closest("[aria-hidden=true]") && !/captcha/i.test(c.name + c.id) && c.tabIndex >= 0)) break;
      }
      const name = byId(box, box.getAttribute("aria-labelledby"));
      if (name && box !== el && !vague(name)) return { text: name };
      if (!els.every((e) => box.contains(e))) continue;
      for (const t of box.querySelectorAll(TITLES)) {
        if (options.has(t) || [...options].some((o) => o?.contains(t)) || t.contains(el) || t.querySelector(CONTROLS + ",button") || t.closest("button")) continue;
        if (!(t.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) || !title(t) || vague(title(t))) continue;
        return { text: title(t), el: t };
      }
      const lead = file && box !== el && leadText(box, el, vague);
      if (lead) return { text: lead };
    }
    if (file && /resume|résumé|(?:^|[^a-z])cv(?:[^a-z]|$)|curriculum|lebenslauf/i.test(`${el.name} ${el.id}`)) return { text: "Resume" };
    return { text: clean(el.getAttribute("description")) || (file ? "" : greyText(el)) };
  }
  const DATE_PART = /^(?:month|year|day|mm|yyyy|dd)$/i;
  /** The example text in a field without a label, such as "Institution". A month or year also gets the name of the date it belongs to. */
  function greyText(el) {
    const first = el.tagName === "SELECT" && el.options[0];
    const text = clean(el.tagName === "SELECT" ? (first && (!first.value || first.disabled) ? first.textContent : "") : el.placeholder ?? "").replace(/^[-–—\s]+|[\s.…–—-]+$/g, "");
    if (!/\p{L}{2}/u.test(text) || text.length > 80 || /^(?:e\.?g\b|ex\b|example|for example|https?:|www\.)|@|^[dmyj\W]+$/i.test(text) && !DATE_PART.test(text) || GENERIC.test(text)) return "";
    if (!DATE_PART.test(text)) return text.replace(/^(?:select|choose|enter|add|type)\s+(?:your |an? |the )?/i, "");
    for (let box = el.parentElement, depth = 0; box && depth < 4; box = box.parentElement, depth++) {
      const parts = [...box.querySelectorAll(CONTROLS)];
      if (parts.length > 3) break;
      if (parts.length > 1 && parts.every((p) => p.tagName === "SELECT" || p === el)) {
        const name = labelOf(parts).text;
        if (name) return `${name.replace(/\s*[*✱]/g, "")} ${text}${/[*✱]/.test(name) ? " *" : ""}`;
      }
    }
    return text;
  }

  const ROW_TITLE = "h1,h2,h3,h4,h5,h6,legend,label,[class*=heading i],[class*=section-title i]";
  /** The headings above a field, nearest first, such as ["Position 1", "Work Experience"]. */
  function headingsOf(el) {
    const found = [];
    for (let box = el, depth = 0; box && depth < 14 && found.length < 4; box = up(box), depth++) {
      const parent = up(box);
      if (!parent?.children) break;
      for (let near = box.previousElementSibling, n = 0; near && n < 30; near = near.previousElementSibling, n++) {
        if (near.matches(CONTROLS) || near.querySelector(CONTROLS)) continue;
        const heads = [...(near.matches(ROW_TITLE) ? [near] : []), ...near.querySelectorAll(ROW_TITLE)].filter((h) => clean(h.textContent).length < 80 && clean(h.textContent));
        // A label belongs to the field after it, unless what follows is a whole group.
        const head = heads.reverse().find((h) => h.tagName !== "LABEL" || !h.htmlFor && box.querySelectorAll?.(CONTROLS).length > 1);
        if (head) { found.push(clean(head.textContent)); break; }
      }
      if (parent.tagName === "FIELDSET" && parent.querySelector(":scope > legend")) found.push(clean(parent.querySelector(":scope > legend").textContent));
      if (parent.tagName === "BODY" || parent.matches?.("[role=dialog],dialog")) break;
    }
    return [...new Set(found)].slice(0, 4);
  }
  /** What is written just below a field, such as "Press Enter to add a skill". */
  function helpOf(el) {
    const said = byId(el, el.getAttribute("aria-describedby"));
    if (said) return said.slice(0, 200);
    for (let box = el.parentElement, depth = 0; box && depth < 3; box = box.parentElement, depth++) {
      if (box.querySelectorAll(CONTROLS).length > 1) return "";
      const text = [...box.querySelectorAll("p,small,span,div")].filter((x) => !x.children.length && x.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_PRECEDING && !x.closest("button,label")).map((x) => clean(x.textContent)).filter(Boolean).join(" ");
      if (text) return text.slice(0, 200);
    }
    return "";
  }

  const CROSS = /^[×✕✖✗xX]$/;
  /** The tags that a box has already turned into, such as skills. Each has its own button to remove it. */
  function tagsNear(el) {
    for (let box = el.parentElement, depth = 0; box && depth < 5; box = box.parentElement, depth++) {
      if ([...box.querySelectorAll(CONTROLS)].some((c) => c !== el)) return [];
      const found = [...box.querySelectorAll("button,[role=button],[data-testid*=remove i]")].filter((b) => CROSS.test(clean(b.textContent)) || /^(?:remove|delete)\b/i.test(b.getAttribute("aria-label") ?? "") || !clean(b.textContent) && b.querySelector("svg"))
        .map((b) => clean([...b.parentElement.childNodes].filter((n) => n !== b).map((n) => n.textContent).join(" ")).replace(/\s*[×✕✖✗]$/, "") || clean(b.textContent).replace(/\s*[×✕✖✗]$/, "")).filter((t) => t && t.length < 60);
      if (found.length) return found;
    }
    return [];
  }
  /** The first words in `box` that come before `el`. Finds titles that are plain text. */
  function leadText(box, el, vague) {
    const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    let found = "";
    for (let n = walk.nextNode(); n && n.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING; n = walk.nextNode()) {
      const text = clean(n.data);
      if (found) return /^[*✱]/.test(text) ? `${found} *` : found;
      if (/\p{L}{2}/u.test(text) && text.length < 90 && !vague(text) && !n.parentElement.closest("script,style,button,option,[role=option]")) found = text;
    }
    return found;
  }

  // A phone field often has its country code in a separate control next to it.
  const isPhone = (el) => el.tagName === "INPUT" && (el.type === "tel" || /(?:^|[^a-z])(?:phone|tel|mobile)/i.test(`${el.name} ${el.id} ${el.autocomplete}`));
  const dialText = (c) => c.tagName === "SELECT" ? clean(c.selectedOptions[0]?.textContent) : clean(`${c.value ?? ""} ${c.tagName === "INPUT" ? (c.closest("[class*=control i]") ?? c.parentElement)?.textContent : c.textContent} ${c.title ?? ""} ${c.getAttribute("aria-label") ?? ""}`);
  const dialOf = (c) => /\+\s?(\d{1,4})(?!\d)/.exec(dialText(c))?.[1] ?? null;
  const isCode = (c) => c.tagName === "SELECT" ? [...c.options].filter((o) => /\+\s?\d|\(\d+\)/.test(o.textContent)).length > 5
    : dialOf(c) !== null && !/^\+?[\d\s().-]{7,}$/.test(c.value ?? "") || /country-?_?code|dial-?_?code|selected-(?:country|flag)|countrycode/i.test(`${c.id} ${c.name} ${typeof c.className === "string" ? c.className : ""}`);
  function codeOf(el) {
    for (let box = el.parentElement, depth = 0; box && depth < 6; box = box.parentElement, depth++) {
      const near = [...box.querySelectorAll("select,button,[role=combobox],[aria-haspopup],input:not([type=hidden])")].filter((c) => c !== el && !c.contains(el) && c.id !== "career-cortex");
      const hit = near.find(isCode);
      if (hit) return hit;
      if (near.some((c) => /^(?:INPUT|SELECT)$/.test(c.tagName) && c.getClientRects().length)) return null;
    }
    return null;
  }

  /** The pop-up that covers the page, if it holds the form. Otherwise the whole page. */
  function scope() {
    const open = [...all(document, "dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true]")].filter((d) => d.id !== "career-cortex" && d.getClientRects().length);
    return open.reverse().find((d) => [...all(d, CONTROLS)].filter((c) => !/^(?:checkbox|radio|search|submit|button)$/.test(c.type) && !SEARCH.test(labelOf([c]).text)).length > 0) ?? document;
  }

  const optionText = (el) => clean([...(el.labels ?? [])].pop()?.textContent) || clean(el.getAttribute("aria-label")) || byId(el, el.getAttribute("aria-labelledby")) || clean(el.parentElement?.textContent) || clean(el.value);
  const names = new WeakMap(), owners = new Map();
  const isPicker = (el) => el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list" || el.getAttribute("aria-haspopup") === "listbox";

  /** [{key, label, type, options, required, value, hint, els}] in page order. Types: text, long, choice, many, picker, file, tick. */
  function read(root = scope()) {
    const fields = [], groups = new Map(), used = new Set(), codes = new Set();
    for (const el of all(root, "input")) if (isPhone(el) && shown(el)) codes.add(codeOf(el));
    const add = (els, type, more = {}) => {
      const el = els[0], found = labelOf(els), label = more.label ?? found.text;
      const required = els.some((e) => e.required || e.getAttribute("aria-required") === "true") || /[*✱]\s*$/.test(label) || /\(required\)\s*$/i.test(label) || /(?:^|[_\s-])required/i.test(found.el?.className ?? "") || !!found.el?.querySelector?.("[class*=required i]");
      let text = label;
      while (MARK.test(text)) text = text.replace(MARK, "");
      // An upload box changes its own text once it holds a file, so it keeps the name it had.
      if (type === "file") text = text.replace(/^total \d+ files? selected\s*/i, "");
      if (type === "file") names.has(el) ? text = names.get(el) : text && names.set(el, text);
      const base = `${type}|${text}|`;
      let key = base;
      for (let n = 2; used.has(key) || type === "file" && owners.get(key)?.isConnected && owners.get(key) !== el; n++) key = `${base}#${n}`;
      used.add(key);
      owners.set(key, el);
      fields.push({ key, type, label: text.slice(0, 1500), required, options: [], value: "", hint: clean(`${el.name ?? ""} ${el.id ?? ""} ${el.autocomplete ?? ""} ${el.type ?? ""}`), els, ...more, label: text.slice(0, 1500) });
      const field = fields.at(-1);
      if (type !== "file") Object.assign(field, { heads: headingsOf(el), placeholder: clean(el.placeholder).slice(0, 100), help: helpOf(el) });
      if (/^(?:text|long)$/.test(type) && /\bcommas?\b|(?:press|hit) enter|enter to add/i.test(`${field.placeholder} ${field.help}`)) {
        const tags = tagsNear(el);
        Object.assign(field, { tags: true, value: [...tags, field.value].filter(Boolean).join(", ") });
      }
    };
    const days = new Set();
    for (const el of all(root, "input,select,textarea,button,[role=combobox]:not(input)")) {
      const type = el.tagName === "INPUT" ? el.type : "";
      if (codes.has(el)) continue; // Filled in together with the phone number.
      if (el.tagName === "BUTTON" && !isPicker(el)) {
        // A pair of Yes and No buttons, which Ashby uses in place of radio buttons.
        const pair = el.parentElement && [...el.parentElement.children].filter((b) => b.tagName === "BUTTON");
        if (pair?.length === 2 && pair[0] === el && /^yes$/i.test(clean(el.textContent)) && /^no$/i.test(clean(pair[1].textContent)))
          add(pair, "choice", { options: ["Yes", "No"], value: clean(pair.find((b) => b.getAttribute("aria-pressed") === "true" || /active|selected/i.test(b.className))?.textContent) });
        else if (DAY.test(clean(el.textContent)) && !days.has(el)) {
          // Days of the week as buttons that stay pressed.
          const week = weekOf(el);
          week.forEach((b) => days.add(b));
          if (week.length > 4) {
            for (const b of week) if (!plainLook.has(b)) plainLook.set(b, week.map((x) => x.className).sort((x, y) => week.filter((w) => w.className === y).length - week.filter((w) => w.className === x).length)[0]);
            add(week, "many", { label: labelOf(week).text || "Days available", options: week.map((b) => clean(b.textContent)), value: week.filter(pressed).map((b) => clean(b.textContent)).join(", ") });
          }
        }
        continue;
      }
      if (el.disabled || /^(?:hidden|password|submit|button|image|reset|search)$/.test(type) || /captcha/i.test(`${el.name} ${el.id} ${el.className}`) || el.closest("[class*=captcha i],[id*=captcha i],[role=search],[role=listbox]")) continue;
      if (type === "file") {
        add([el], "file", { value: [...el.files].map((f) => f.name).join(", ") || attachedNear(el) });
        continue;
      }
      if (type === "checkbox" && [...(el.parentElement?.children ?? [])].filter((b) => b.tagName === "BUTTON").length === 2) continue; // Behind a Yes and No pair.
      if (type === "radio" || type === "checkbox") {
        const box = el.closest("fieldset,[role=radiogroup],[role=group],ul");
        const near = el.name && [...all(root, `input[type=${type}]`)].filter((x) => x.name === el.name && x.form === el.form);
        const id = type === "radio" && near ? el.name : box ?? (near && near.length > 1 ? el.name : type === "checkbox" ? boxesWith(el) ?? el : el);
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
        const shownText = el.tagName === "INPUT" ? "" : clean(el.textContent);
        add([el], "picker", { value: chosen || clean(el.value) || (el.hasAttribute("data-placeholder") || GENERIC.test(shownText) || /^(?:select|choose|pick)\b/i.test(shownText) ? "" : shownText) });
      } else {
        const phone = isPhone(el), value = el.value.trim();
        add([el], el.tagName === "TEXTAREA" ? "long" : "text", { value: phone && /^\+?\s?\d{0,4}$/.test(value) ? "" : value, ...(phone && { phone }) });
      }
    }
    // Groups of round or square boxes are complete only now.
    return fields.map((f) => {
      if (!f.group) return f;
      const els = f.group, alone = f.type === "checkbox" && els.length === 1;
      const more = alone ? { label: [...new Set([labelOf(els).text, optionText(els[0])])].filter(Boolean).join(" ") } : {};
      const at = fields.length;
      add(els, alone ? "tick" : f.type === "radio" ? "choice" : "many", { ...more, options: alone ? [] : els.map(optionText), value: els.filter((e) => e.checked).map(optionText).join(", ") });
      return fields.splice(at, 1)[0];
    }).filter((f) => f.label && !(SEARCH.test(f.label) && (f.type === "text" || f.type === "picker")));
  }
  const DAY = /^(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?$/i;
  const plainLook = new WeakMap();
  const pressed = (b) => b.getAttribute("aria-pressed") === "true" || b.getAttribute("aria-checked") === "true" || !b.hasAttribute("aria-pressed") && plainLook.has(b) && b.className !== plainLook.get(b);
  function weekOf(el) {
    for (let box = el.parentElement, depth = 0; box && depth < 3; box = box.parentElement, depth++) {
      const week = [...box.querySelectorAll("button")].filter((b) => DAY.test(clean(b.textContent)));
      if (week.length > 4) return week;
    }
    return [el];
  }
  const AGREES = /\b(?:agree|accept|consent|acknowledg\w*|confirm|certify|understand|privacy|terms|policy|declare|authori[sz]e|subscribe|receive|save|remember|contact me)\b/i;
  /** The box that holds several square boxes under one question, or null. Agreements always stay on their own. */
  function boxesWith(el) {
    for (let box = el.parentElement, depth = 0; box && depth < 5; box = box.parentElement, depth++) {
      const inside = [...box.querySelectorAll(CONTROLS)];
      if (inside.some((c) => c.type !== "checkbox")) return null;
      if (inside.length < 2) continue;
      return inside.every((c) => { const t = optionText(c); return t && t.length < 60 && !AGREES.test(t); }) && labelOf(inside).text ? box : null;
    }
    return null;
  }
  /** The name of a file that an upload box shows, when the page took the file out of the box itself. */
  function attachedNear(el) {
    for (let box = el.parentElement, depth = 0; box && depth < 5; box = box.parentElement, depth++) {
      if ([...box.querySelectorAll(CONTROLS)].some((c) => c !== el)) return "";
      if (FILE_NAME.test(box.textContent)) return clean(box.textContent).slice(0, 80);
    }
    return "";
  }

  const KINDS = {
    name: /\b(?:first|last|full|given|family|legal|your|sur)?\s*name\b|nombre|apellido|prénom|\bnom\b|vorname|nachname|\bnome\b|cognome|\w*naam\b/i,
    email: /e-?mail|correo|courriel/i, phone: /phone|mobile|tel[eé]f|telem[óo]vel|celular|handy|cellulare/i,
    link: /linked ?in|git ?hub|portfolio/i, place: /\b(?:country|city|location|address|time ?zone|pa[íi]s|pays|land|paese|ciudad|ville|stadt|cidade|citt[àa]|stad)\b/i,
    letter: /cover letter/i, permit: /sponsor|authori[sz]ed to work|work permit|\bvisa\b/i, job: /notice period|salary|years of experience|start date/i,
  };
  /** What this page is: {form, login, account, kinds}. Locked fields count too, because they also show what a form is for. */
  function look(root = scope()) {
    const kinds = new Set(), controls = [...all(root, CONTROLS + ",button[role=combobox]")].filter((c) => !/^(?:submit|button|image|reset|search)$/.test(c.type) && !/captcha/i.test(`${c.name} ${c.id}`));
    for (const c of controls) {
      if (c.type !== "file" && !shown(c) || /^(?:checkbox|radio|password)$/.test(c.type)) continue;
      const label = labelOf([c]).text, text = `${label} ${c.autocomplete === "email" ? "email" : ""}`;
      if (c.type === "file") {
        if (/resume|résumé|\bcv\b|curr?[íi]cul|lebenslauf/i.test(`${label} ${c.name} ${c.id}`)) kinds.add("resume");
      } else if (!/user ?name|company|employer|school|search/i.test(label)) for (const [kind, test] of Object.entries(KINDS)) if (test.test(text)) kinds.add(kind);
    }
    const heads = [...(root === document ? document : root).querySelectorAll("h1,h2,h3,legend")].slice(0, 12).map((h) => clean(h.textContent)).join(" | ");
    const about = `${location.host.replace(/[.-]/g, " ")} ${location.pathname.replace(/[/_-]/g, " ")} ${document.title} ${heads}`;
    const password = controls.some((c) => c.type === "password" && shown(c));
    const first = controls.find((c) => shown(c))?.closest("form") ?? root.body ?? root;
    const alert = !kinds.has("resume") && /job alerts?|newsletter|subscribe|notify me|contact (?:us|sales)|get in touch/i.test(clean(first.textContent).slice(0, 600));
    const form = kinds.size >= 3 && !alert && (kinds.has("resume") || kinds.has("link") || /\b(?:apply\w*|application|careers?|jobs?|candidates?|position|vacanc\w*|talent|bewerb\w*|postul\w*|candidat\w*|solicitud|sollicit\w*)\b/i.test(about)) && !(password && !kinds.has("resume") && kinds.size < 4);
    return { form, login: password && kinds.size < 3, account: !form && /\b(?:onboarding|profile|sign ?up|register|create (?:an |your )?account)\b/i.test(about), kinds: [...kinds], popup: root !== document };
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
  const fire = (el, ...names) => names.forEach((n) => el.dispatchEvent(n.startsWith("pointer") ? new PointerEvent(n, { bubbles: true, cancelable: true, composed: true, button: 0, pointerId: 1, pointerType: "mouse", isPrimary: true }) : n.startsWith("mouse") || n === "click" ? new MouseEvent(n, { bubbles: true, cancelable: true, composed: true, button: 0 }) : new Event(n, { bubbles: true, composed: true })));
  function type(el, text) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, text); // Past the page's own copy of the value, so it notices.
    fire(el, "input", "change");
  }
  const key = (el, name) => el.dispatchEvent(new KeyboardEvent("keydown", { key: name, code: name, bubbles: true, composed: true }));

  const same = (a, b) => clean(a).toLowerCase() === clean(b).toLowerCase();
  /** The option elements of an open list. */
  const openLists = () => [...document.querySelectorAll("[role=listbox]")].filter((x) => x.getClientRects().length);
  let others = new Set(); // Lists of other fields that are still closing.
  const listOf = (el) => {
    const root = el.getRootNode(), id = el.getAttribute("aria-controls") || el.getAttribute("aria-owns");
    const list = (id && root.getElementById?.(id)) || el.closest("[class*=container i]")?.querySelector("[role=listbox],[class*=menu i]") || openLists().filter((x) => !others.has(x)).pop() || [...document.querySelectorAll("ul")].find((x) => x.getClientRects().length && x.querySelector("li[data-country-code]"));
    return list ? [...list.querySelectorAll("[role=option],li[data-country-code]")].filter((o) => clean(o.textContent) && o.getAttribute("aria-disabled") !== "true") : [];
  };
  async function open(el) {
    const box = el.closest("[class*=control i]") ?? el;
    others = new Set(el.getAttribute("aria-expanded") === "true" ? [] : openLists());
    el.focus({ preventScroll: true });
    const ready = () => { const o = listOf(el); return o.length && o; };
    if (el.getAttribute("aria-expanded") !== "true") {
      if (el.tagName === "INPUT") fire(box, "mousedown", "mouseup", "click");
      else {
        // Some open when pressed and some when released. Doing both could open and close it again.
        fire(box, "pointerdown", "mousedown");
        const early = await until(ready, 80);
        fire(box, "pointerup", "mouseup");
        if (early) return early;
        fire(box, "click");
      }
    }
    return until(() => { const o = listOf(el); return o.length && o; }, 350);
  }
  async function shut(el) {
    key(el, "Escape");
    el.blur();
    await wait(20);
    if (openLists().length) await until(() => !openLists().length, 250);
  }
  /** Reads what a dropdown offers. Long lists that load while typing give nothing. */
  async function options(field) {
    if (field.type !== "picker" || field.value) return;
    const list = await open(field.els[0]);
    field.options = (list || []).slice(0, 300).map((o) => clean(o.textContent));
    await shut(field.els[0]);
  }

  /** Puts a value in a field. Returns whether it stayed there. Fields that already have an answer are left alone. */
  async function fill(field, value, number, values) {
    if (field.phone && number) return fillPhone(field, number);
    if (field.tags && values) return fillTags(field, values);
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
      choose(hit);
      await wait(40);
      const after = read().find((f) => f.key === field.key);
      el.blur();
      return !!after?.value;
    }
    if (field.type === "many") {
      const wanted = values ?? [value], on = (x) => x.tagName === "BUTTON" ? pressed(x) : x.checked;
      let done = 0;
      for (const v of wanted) {
        const target = field.els[field.options.findIndex((o) => same(o, v))];
        if (!target || target.tagName === "BUTTON" && !DAY.test(clean(target.textContent))) continue;
        if (!on(target)) target.click();
        await wait(20);
        const after = target.isConnected ? target : read().find((f) => f.key === field.key)?.els[field.options.findIndex((o) => same(o, v))];
        done += !!after && on(after);
      }
      return done === wanted.length;
    }
    // Single boxes ask for consent, so they are the person's. Saying that a job is the present one isn't consent.
    if (field.type === "tick" && value === "now" && /^(?:i )?(?:am )?(?:currently|still|presently)\b.{0,20}\b(?:work\w*|employed|study\w*|role|here)\b|^(?:current|present) (?:job|position|role|employer)$|^(?:i )?(?:work|study) here (?:now|currently)$/i.test(optionText(el))) {
      el.click();
      await wait(20);
      return el.checked;
    }
    return false;
  }
  /** Turns each value into a tag, in the way this box wants it: after a comma, or after Enter. */
  async function fillTags(field, values) {
    const now = () => read().find((f) => f.key === field.key), start = now();
    if (!start || start.value) return false;
    const box = () => now()?.els[0];
    const enter = (el) => ["keydown", "keypress", "keyup"].forEach((n) => el.dispatchEvent(new KeyboardEvent(n, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true, composed: true })));
    const ways = [async (el, v) => type(el, `${v},`), async (el, v) => (type(el, v), await wait(20), enter(el)), async (el, v) => (type(el, v), key(el, ","))];
    let way = null, made = 0;
    for (const v of values) {
      for (const one of way ? [way] : ways) {
        const el = box();
        if (!el) return made > 0;
        el.focus({ preventScroll: true });
        await one(el, v);
        if (await until(() => box() && tagsNear(box()).some((t) => same(t, v)), 250)) { way = one; made++; break; }
        if (box()) type(box(), "");
      }
      if (!way) break;
    }
    if (!made && box()) type(box(), values.join(", ")); // It takes a plain list.
    box()?.blur();
    return !!now()?.value;
  }
  const choose = (option) => {
    fire(option, "pointermove", "mouseover", "pointerdown", "mousedown", "pointerup", "mouseup");
    if (option.isConnected) fire(option, "click");
  };

  const digits = (t) => (t ?? "").replace(/\D/g, "");
  /** Sets the country code next to a phone field. Returns whether the field now shows it. */
  async function setCode(el, number) {
    const c = codeOf(el);
    if (!c) return false;
    const right = () => { const now = codeOf(el); return !!now && dialOf(now) === number.code; };
    if (right()) return true;
    const codeIn = (o) => digits(/\+\s?([\d\s-]+)/.exec(clean(o.textContent))?.[1] ?? /\((\d+)\)/.exec(o.textContent)?.[1]);
    const best = (list) => { const hits = list.filter((o) => codeIn(o) === number.code); return hits.find((o) => clean(o.textContent).toLowerCase().includes((number.country ?? "?").toLowerCase())) ?? hits[0]; };
    if (c.tagName === "SELECT") {
      const o = best([...c.options]);
      if (!o) return false;
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set.call(c, o.value);
      fire(c, "input", "change");
      await wait(40);
      return c.value === o.value;
    }
    const before = c.value;
    let hit = best((await open(c)) || []);
    if (!hit) {
      // Long lists show only what is searched for.
      const box = c.tagName === "INPUT" ? c : [...document.querySelectorAll("input")].find((x) => x !== el && x.getClientRects().length && (SEARCH.test(clean(x.placeholder || x.getAttribute("aria-label"))) || x.type === "search"));
      if (box && number.country) {
        type(box, number.country);
        hit = await until(() => best(listOf(c)), 1200);
        if (!hit) type(box, before ?? "");
      }
    }
    if (hit) choose(hit);
    await wait(60);
    if (!right()) await shut(c);
    return right();
  }
  /** Whether country code and number together are the person's own. */
  function phoneRight(el, number) {
    const c = codeOf(el), d = digits(el.value), code = c && dialOf(c);
    if (!number.code) return !code && d === digits(number.full);
    if (code && code !== number.code) return false;
    return /^\s*\+/.test(el.value) ? d === digits(number.full) : code ? d === number.national || d === `0${number.national}` : d === digits(number.full);
  }
  /** Puts in a phone number so that country code and number together are the person's own. Otherwise the field stays empty. */
  async function fillPhone(field, number) {
    const el = field.els[0];
    const whole = !!el.closest(".iti,[class*=intl-tel]") || /^\+/.test(el.value.trim());
    const right = () => phoneRight(el, number);
    const put = async (text) => { type(el, text); await wait(60); return right(); };
    const code = codeOf(el);
    if (!number.code) return code ? false : (type(el, number.full), digits(el.value) === digits(number.full));
    if (!code || whole) {
      if (await put(number.full)) return leave(el);
      if (code && await setCode(el, number) && (await put(number.full) || await put(number.national))) return leave(el);
    } else if (await setCode(el, number)) {
      if (await put(number.national)) return leave(el);
    } else if (await put(number.full) && dialOf(codeOf(el)) === number.code) return leave(el);
    type(el, "");
    return false;
  }
  const ADDS = {
    work: /^\W*add\s+(?:an? |another |new |more |your )*(?:work |job |professional |employment )?(?:position|experience|job|employment|employer|role|work history)s?\W*$/i,
    education: /^\W*add\s+(?:an? |another |new |more |your )*(?:education|degree|school|qualification)s?\W*$/i,
  };
  /** The button that adds one more job or degree, or null. Anything that could send the form doesn't count. */
  const adder = (kind, root = scope()) => [...all(root, "button,[role=button]")].find((b) => shown(b) && !b.disabled && !(b.type === "submit" && b.form) && ADDS[kind].test(clean(b.textContent) || clean(b.getAttribute("aria-label")))) ?? null;
  function leave(el) {
    el.dispatchEvent(new FocusEvent("blur", { bubbles: false }));
    fire(el, "focusout");
    return true;
  }
  function attach(field, file) {
    const el = field.els[0], data = new DataTransfer();
    if (!el.isConnected || el.files.length || attachedNear(el)) return false;
    data.items.add(file);
    el.files = data.files;
    fire(el, "input", "change");
    return true;
  }

  globalThis.cortexForm = { read, look, scope, options, fill, type, attach, wait, clean, codeOf, isPhone, phoneRight, adder };
})();
