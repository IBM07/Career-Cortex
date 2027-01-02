// The only part that talks to the Career Cortex app. It also remembers which tab belongs to which job.
const DEFAULT = "http://127.0.0.1:5000";
const LOCAL = /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?$/;
const MOST = 10;

const appUrl = async () => (await chrome.storage.local.get({ app: DEFAULT })).app;
const tabKey = (id) => `tab${id}`;
const getTab = async (id) => (await chrome.storage.session.get(tabKey(id)))[tabKey(id)] ?? null;
const setTab = (id, value) => chrome.storage.session.set({ [tabKey(id)]: value });

async function call(path, body, method) {
  let res;
  try {
    res = await fetch((await appUrl()) + path, body === undefined ? { method: method ?? "GET" } : { method: method ?? "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Career Cortex isn't running. Start it, then try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw new Error(data?.message ?? "Career Cortex couldn't answer.");
  return data;
}

/** Ashby and Lever keep the form on its own page, next to the description. */
function formUrl(url) {
  const at = new URL(url), deep = at.pathname.split("/").filter(Boolean).length === 2;
  if (deep && at.host === "jobs.ashbyhq.com") at.pathname = at.pathname.replace(/\/?$/, "/application");
  if (deep && /^jobs\.(?:eu\.)?lever\.co$/.test(at.host)) at.pathname = at.pathname.replace(/\/?$/, "/apply");
  return at.href;
}

async function openJobs(ids) {
  const tabs = [];
  for (const id of ids.slice(0, MOST)) {
    const job = await call(`/jobs/${id}`).catch(() => null);
    if (!/^https?:\/\//.test(job?.apply_url ?? "")) continue;
    // The page waits until the tab is known, so the form is recognised when it loads.
    const tab = await chrome.tabs.create({ url: "about:blank", active: tabs.length === 0 });
    await setTab(tab.id, { job: id, filled: false });
    await chrome.tabs.update(tab.id, { url: formUrl(job.apply_url) });
    tabs.push(tab.id);
  }
  if (tabs.length > 1) await chrome.tabGroups.update(await chrome.tabs.group({ tabIds: tabs }), { title: "Applications", color: "red" }).catch(() => {});
  return tabs.length;
}

// The app's own page asks whether the extension is here, and which jobs to open.
chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
  (async () => {
    if (!LOCAL.test(sender.origin ?? "")) return { error: "Not allowed" };
    await chrome.storage.local.set({ app: sender.origin });
    if (message?.type === "ping") return { version: chrome.runtime.getManifest().version };
    if (message?.type === "sites") return { sites: await allowedSites() };
    if (message?.type === "forget" && (await allowedSites()).includes(message.site)) return { removed: await chrome.permissions.remove({ origins: [message.site] }) };
    if (message?.type === "expect" && Number.isInteger(message.job) && sender.tab) return expect(message.job, sender.tab.id);
    if (message?.type === "open" && Array.isArray(message.jobs)) return { opened: await openJobs(message.jobs.filter(Number.isInteger)) };
    return { error: "Unknown request" };
  })().then(reply, (e) => reply({ error: e.message }));
  return true;
});

/** Sites the person allowed by pressing the button there. The ones in the manifest are always allowed. */
async function allowedSites() {
  const fixed = chrome.runtime.getManifest().host_permissions;
  return ((await chrome.permissions.getAll()).origins ?? []).filter((o) => !fixed.includes(o));
}

const ACTIONS = {
  hello: (_m, tab) => getTab(tab.id),
  answers: async (m, tab) => {
    const got = await call("/apply/answers", { job_id: (await getTab(tab.id))?.job ?? null, page: m.page, fields: m.fields, seen: m.seen });
    await setTab(tab.id, { job: got.job?.id ?? null, filled: true });
    return got;
  },
  more: (m) => call(`/apply/answers/${encodeURIComponent(m.ticket)}`),
  remember: async (m, tab) => call("/apply/remember", { job_id: (await getTab(tab.id))?.job ?? null, page: m.page, answers: m.answers, place: m.place }),
  report: (m) => call("/apply/report", { id: m.id, report: m.report }),
  resume: async (m, tab) => {
    const job = (await getTab(tab.id))?.job;
    for (const path of job && m.copy ? [`/jobs/${job}/resume.pdf`, "/resume.pdf"] : ["/resume.pdf"]) {
      const res = await fetch((await appUrl()) + path);
      if (!res.ok) continue;
      const name = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
      let text = "";
      for (const b of new Uint8Array(await res.arrayBuffer())) text += String.fromCharCode(b);
      return { data: btoa(text), name: name ? decodeURIComponent(name) : /filename="?([^";]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "Resume.pdf" };
    }
    throw new Error("There's no resume in Career Cortex yet.");
  },
  undo: (m) => call("/apply/undo", { token: m.token }),
  applied: async (m, tab) => {
    const known = { ...await getTab(tab.id), ...(Number.isInteger(m.job) && { job: m.job }) };
    // The form was opened some other way, so the person says which job it was.
    if (!known.job) return { jobs: (await call("/apply/which", { page: m.page })).jobs };
    await call(`/jobs/${known.job}/status`, { status: "applied" }, "PUT");
    await setTab(tab.id, { ...known, filled: false, applied: true });
    return {};
  },
};
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  const action = Object.hasOwn(ACTIONS, message?.type) && ACTIONS[message.type];
  if (!action || !sender.tab) return false;
  Promise.resolve(action(message, sender.tab)).then((data) => reply({ data }), (e) => reply({ error: e.message }));
  return true;
});

// A job site's Apply button often opens the company's form in a new tab.
// When a posting is opened from the app by hand, the app says which job it is. Either message can come first.
const expected = new Map(), created = new Map(); // By the tab of the app.
async function expect(job, from) {
  const tab = created.get(from);
  if (tab && Date.now() - tab.at < 4000) await setTab(tab.id, { job, filled: false });
  else expected.set(from, { job, at: Date.now() });
  created.delete(from);
  return { ok: true };
}
chrome.tabs.onCreated.addListener(async (tab) => {
  const known = expected.get(tab.openerTabId);
  expected.delete(tab.openerTabId);
  if (known && Date.now() - known.at < 4000) return void await setTab(tab.id, { job: known.job, filled: false });
  if (tab.openerTabId) created.set(tab.openerTabId, { id: tab.id, at: Date.now() });
  const from = tab.openerTabId && await getTab(tab.openerTabId);
  if (from?.job && !await getTab(tab.id)) await setTab(tab.id, { job: from.job, filled: false });
});
chrome.tabs.onRemoved.addListener((id) => {
  expected.delete(id);
  created.delete(id);
  void chrome.storage.session.remove(tabKey(id));
});
async function inject(tabId) {
  const files = ["form.js", "apply.js"];
  await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, files }).catch(() => chrome.scripting.executeScript({ target: { tabId }, files }).catch(() => {}));
}
chrome.tabs.onUpdated.addListener(async (id, change, tab) => {
  if (change.status !== "complete") return;
  const known = await getTab(id);
  if (!known?.job && !known?.filled) return;
  const site = siteOf(tab.url);
  // On a site that was allowed once, later pages need no click.
  if (site && await chrome.permissions.contains({ origins: [site] })) await inject(id);
  else if (known.job) chrome.action.setBadgeText({ tabId: id, text: "Fill" }).catch(() => {});
});

const siteOf = (url) => /^https:\/\/[^/:]+/.test(url ?? "") ? `${/^https:\/\/[^/:]+/.exec(url)[0]}/*` : null;
// On any other site, the form is read only after this button is pressed. Chrome then asks once whether to allow that site.
chrome.action.onClicked.addListener(async (tab) => {
  const site = siteOf(tab.url);
  if (site) await chrome.permissions.request({ origins: [site] }).catch(() => false); // This page works either way. Without it, the next page needs another press.
  await inject(tab.id);
  chrome.tabs.sendMessage(tab.id, { type: "start" }).catch(() => {});
});
