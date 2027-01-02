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

async function openJobs(ids) {
  const tabs = [];
  for (const id of ids.slice(0, MOST)) {
    const job = await call(`/jobs/${id}`).catch(() => null);
    if (!/^https?:\/\//.test(job?.apply_url ?? "")) continue;
    // The page waits until the tab is known, so the form is recognised when it loads.
    const tab = await chrome.tabs.create({ url: "about:blank", active: tabs.length === 0 });
    await setTab(tab.id, { job: id, filled: false });
    await chrome.tabs.update(tab.id, { url: job.apply_url });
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
    if (message?.type === "open" && Array.isArray(message.jobs)) return { opened: await openJobs(message.jobs.filter(Number.isInteger)) };
    return { error: "Unknown request" };
  })().then(reply, (e) => reply({ error: e.message }));
  return true;
});

const ACTIONS = {
  hello: (_m, tab) => getTab(tab.id),
  answers: async (m, tab) => {
    const got = await call("/apply/answers", { job_id: (await getTab(tab.id))?.job ?? null, page: m.page, fields: m.fields });
    await setTab(tab.id, { job: got.job?.id ?? null, filled: true });
    return got;
  },
  more: (m) => call(`/apply/answers/${encodeURIComponent(m.ticket)}`),
  remember: async (m, tab) => call("/apply/remember", { job_id: (await getTab(tab.id))?.job ?? null, page: m.page, answers: m.answers }),
  resume: async (_m, tab) => {
    const job = (await getTab(tab.id))?.job;
    for (const path of job ? [`/jobs/${job}/resume.pdf`, "/resume.pdf"] : ["/resume.pdf"]) {
      const res = await fetch((await appUrl()) + path);
      if (!res.ok) continue;
      const name = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
      let text = "";
      for (const b of new Uint8Array(await res.arrayBuffer())) text += String.fromCharCode(b);
      return { data: btoa(text), name: name ? decodeURIComponent(name) : /filename="?([^";]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "Resume.pdf" };
    }
    throw new Error("There's no resume in Career Cortex yet.");
  },
  applied: async (_m, tab) => {
    const known = await getTab(tab.id);
    if (!known?.job) throw new Error("This form isn't from your job list.");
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
chrome.tabs.onCreated.addListener(async (tab) => {
  const from = tab.openerTabId && await getTab(tab.openerTabId);
  if (from?.job && !await getTab(tab.id)) await setTab(tab.id, { job: from.job, filled: false });
});
chrome.tabs.onRemoved.addListener((id) => chrome.storage.session.remove(tabKey(id)));
chrome.tabs.onUpdated.addListener(async (id, change) => {
  if (change.status === "complete" && (await getTab(id))?.job) chrome.action.setBadgeText({ tabId: id, text: "Fill" }).catch(() => {});
});

// On any other page, the form is read only after this button is pressed.
chrome.action.onClicked.addListener(async (tab) => {
  const files = ["form.js", "apply.js"];
  await chrome.scripting.executeScript({ target: { tabId: tab.id, allFrames: true }, files }).catch(() => chrome.scripting.executeScript({ target: { tabId: tab.id }, files }).catch(() => {}));
  chrome.tabs.sendMessage(tab.id, { type: "start" }).catch(() => {});
});
