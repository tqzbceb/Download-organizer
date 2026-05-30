/**
 * 下载分类助手 — Desktop download organizer extension companion.
 */

const API = "http://127.0.0.1:9876";

function detectBrowser() {
  const ua = navigator.userAgent;
  if (ua.includes("Edg/")) return "Edge";
  if (ua.includes("Brave")) return "Brave";
  if (ua.includes("Chrome/")) return "Chrome";
  return "Chrome";
}
const BROWSER = detectBrowser();
const BROWSER_ID = BROWSER.toLowerCase();

const DEFAULT_RULES = [
  { name: "视频", extension: "mp4,mkv,avi,webm,mov,flv,wmv", target: "Video" },
  { name: "音频", extension: "mp3,wav,flac,aac,ogg,wma,m4a", target: "Music" },
  { name: "图片", extension: "jpg,jpeg,png,gif,bmp,webp,svg,ico", target: "Images" },
  { name: "文档", extension: "pdf,doc,docx,xls,xlsx,ppt,pptx,txt,csv", target: "Documents" },
  { name: "压缩包", extension: "zip,rar,7z,tar,gz,bz2", target: "Archives" },
  { name: "程序", extension: "exe,msi,appimage,dmg,deb,rpm", target: "Programs" },
];

let rules = [], rulesReady = false;
let notifiedIds = new Set();

// ── Init ──

(async function init() {
  const data = await chrome.storage.local.get("notifiedIds");
  notifiedIds = new Set(data.notifiedIds || []);

  if (notifiedIds.size === 0) {
    const recent = await chrome.downloads.search({
      state: "complete", limit: 200,
      startedAfter: new Date(Date.now() - 30 * 60000).toISOString(),
    });
    for (const item of recent) notifiedIds.add(item.id);
    await _saveNotified();
  }

  await registerBrowser();
  await syncRules();
  if (!rules.length) rules = DEFAULT_RULES;
  rulesReady = true;
  setupAlarms();
})();

function setupAlarms() {
  chrome.alarms.create("syncRules", { periodInMinutes: 1 });
  chrome.alarms.create("pollDownloads", { periodInMinutes: 0.5 });
}

chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name === "syncRules") { await registerBrowser(); await syncRules(); }
  if (a.name === "pollDownloads") await pollRecent();
});

// ── Persist notifiedIds ──

async function _saveNotified() {
  const arr = Array.from(notifiedIds);
  if (arr.length > 500) arr.splice(0, arr.length - 500);
  await chrome.storage.local.set({ notifiedIds: arr });
}

// ── Rules ──

async function syncRules() {
  try {
    const res = await fetch(`${API}/api/rules`, { signal: AbortSignal.timeout(3000) });
    if (res.ok) {
      const d = await res.json();
      if (d.rules && d.rules.length) {
        rules = d.rules.filter(r => r.enabled);
        await chrome.storage.local.set({ rules: d.rules });
        return;
      }
    }
  } catch (e) {}
  const c = await chrome.storage.local.get("rules");
  if (c.rules && c.rules.length) rules = c.rules.filter(r => r.enabled);
}

async function registerBrowser() {
  try {
    await fetch(`${API}/api/register-browser`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ browser: BROWSER_ID }),
      signal: AbortSignal.timeout(3000),
    });
  } catch (e) {}
}

// ── Download routing (categorize as file downloads) ──

function getCategory(filename) {
  const ext = (filename || "").split(".").pop().toLowerCase();
  for (const r of rules) {
    if ((r.extension || "").toLowerCase().split(",").map(s => s.trim()).includes(ext))
      return r.target;
  }
  return null;
}

chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  if (!rulesReady) rules = DEFAULT_RULES;
  const cat = getCategory(item.filename);
  suggest(cat ? { filename: cat + "/" + item.filename } : {});
});

// ── Notification icon helpers ──

const FILE_ICONS = {
  pdf: "file-text (3).png", doc: "file-text (3).png", docx: "file-text (3).png",
  xls: "file-text (3).png", xlsx: "file-text (3).png", ppt: "file-text (3).png",
  pptx: "file-text (3).png", txt: "file-text (3).png", csv: "file-text (3).png",
  epub: "book-text.png", mobi: "book-text.png", azw3: "book-text.png",
  jpg: "file-image (1).png", jpeg: "file-image (1).png", png: "file-image (1).png",
  gif: "file-image (1).png", bmp: "file-image (1).png", webp: "file-image (1).png",
  svg: "file-image (1).png", ico: "file-image (1).png",
  mp4: "file-video-camera.png", mkv: "file-video-camera.png", avi: "file-video-camera.png",
  webm: "file-video-camera.png", mov: "file-video-camera.png", flv: "file-video-camera.png",
  wmv: "file-video-camera.png",
  mp3: "file-music (1).png", wav: "file-music (1).png", flac: "file-music (1).png",
  aac: "file-music (1).png", ogg: "file-music (1).png", wma: "file-music (1).png",
  m4a: "file-music (1).png",
  zip: "file-archive.png", rar: "file-archive.png", "7z": "file-archive.png",
  tar: "file-archive.png", gz: "file-archive.png", bz2: "file-archive.png",
  py: "file-code.png", js: "file-code.png", html: "file-code.png", css: "file-code.png",
  json: "file-code.png", xml: "file-code.png", java: "file-code.png", c: "file-code.png",
  cpp: "file-code.png", h: "file-code.png", ts: "file-code.png", jsx: "file-code.png",
  tsx: "file-code.png", rs: "file-code.png", go: "file-code.png", php: "file-code.png",
  exe: "app-window.png", msi: "app-window.png", appimage: "app-window.png",
  deb: "app-window.png", rpm: "app-window.png",
};

function getFileIcon(filename) {
  const ext = (filename || "").split(".").pop().toLowerCase();
  const icon = FILE_ICONS[ext];
  return icon ? "icons/" + icon : "icons/icon128.png";
}

// ── Notification ──

const seenComplete = new Set();

chrome.downloads.onChanged.addListener((delta) => {
  if (!delta.state || delta.state.current !== "complete") return;
  if (seenComplete.has(delta.id)) return;
  seenComplete.add(delta.id);
  if (notifiedIds.has(delta.id)) return;

  notifiedIds.add(delta.id);
  _saveNotified();
  notifyDesktop(delta.id);
  doNotify(delta.id);
});

async function notifyDesktop(id) {
  try {
    const [item] = await chrome.downloads.search({ id });
    if (!item || item.state !== "complete") return;
    await fetch(`${API}/api/download-complete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: item.filename,
        browser: BROWSER_ID,
      }),
      signal: AbortSignal.timeout(3000),
    });
  } catch (e) {}
}

async function pollRecent() {
  const since = new Date(Date.now() - 5 * 60000).toISOString();
  try {
    const items = await chrome.downloads.search({
      state: "complete", endedAfter: since,
      orderBy: ["-endTime"], limit: 30,
    });
    for (const item of items) {
      seenComplete.add(item.id);
      if (notifiedIds.has(item.id)) continue;
      notifiedIds.add(item.id);
      await doNotify(item.id);
    }
  } catch (e) {}
  await _saveNotified();
}

async function doNotify(id) {
  try {
    const [item] = await chrome.downloads.search({ id });
    if (!item || item.state !== "complete") return;
    const name = item.filename.replace(/\\/g, "/").split("/").pop();
    const fileIcon = getFileIcon(name);
    const nid = "dlmgr:" + id;
    chrome.notifications.create(nid, {
      type: "basic",
      iconUrl: fileIcon,
      title: name,
      message: "下载完成",
      contextMessage: "通过 " + BROWSER,
      buttons: [
        { title: "打开文件", iconUrl: "icons/file-text (2).png" },
        { title: "打开文件夹", iconUrl: "icons/folder (1).png" },
      ],
    });
    setTimeout(() => chrome.notifications.clear(nid), 5000);
  } catch (e) {}
}

// ── Button clicks ──

chrome.notifications.onButtonClicked.addListener((nid, btnIdx) => {
  const id = parseInt(nid.replace("dlmgr:", ""));
  if (!id) return;
  chrome.notifications.clear(nid);
  if (btnIdx === 0) chrome.downloads.open(id);
  else chrome.downloads.show(id);
});

// ── Popup messages ──

chrome.runtime.onMessage.addListener((req, sender, sendResp) => {
  if (req.type === "checkConnection") {
    fetch(`${API}/api/health`, { signal: AbortSignal.timeout(2000) })
      .then(r => sendResp({ connected: r.ok }))
      .catch(() => sendResp({ connected: false }));
    return true;
  }
  if (req.type === "getRecentDownloads") {
    chrome.downloads.search({ orderBy: ["-endTime"], limit: 30, state: "complete" })
      .then(items => sendResp({ downloads: items.map(i => ({
        id: i.id, filename: i.filename, mime: i.mime,
        totalBytes: i.totalBytes, endTime: i.endTime, exists: i.exists,
      })) }));
    return true;
  }
  if (req.type === "syncRules") { syncRules().then(() => sendResp({ ok: true })); return true; }
  if (req.type === "getRules") { sendResp({ rules: rules.length ? rules : DEFAULT_RULES }); return false; }
  if (req.type === "getBrowser") { sendResp({ browser: BROWSER }); return false; }
});
