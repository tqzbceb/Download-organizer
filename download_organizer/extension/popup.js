/**
 * 下载分类助手 - Popup
 *
 * Tabbed UI with download history and rule management.
 * Communicates directly with the desktop app API.
 */

const API = "http://127.0.0.1:9876";

// ---- State ----

let editingIndex = -1;  // -1 = adding new rule

// ---- DOM refs ----

const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

const connectionDot = $("#connection-dot");
const connectionText = $("#connection-text");
const pendingBadge = $("#pending-badge");

// ---- Init ----

document.addEventListener("DOMContentLoaded", async () => {
  // Detect browser name
  try {
    const resp = await chrome.runtime.sendMessage({ type: "getBrowser" });
    if (resp && resp.browser) {
      $("#browser-name").textContent = resp.browser;
    }
  } catch {}

  await checkConnection();
  await loadDownloads();
  await loadRules();

  // Tab switching
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });

  // Rule form
  $("#add-rule-btn").addEventListener("click", showAddForm);
  $("#rule-form-cancel").addEventListener("click", hideRuleForm);
  $("#rule-form-save").addEventListener("click", saveRule);
});

// ---- Connection ----

async function checkConnection() {
  connectionDot.className = "checking";
  connectionText.textContent = "检查连接...";
  try {
    const res = await fetch(`${API}/api/health`, { signal: AbortSignal.timeout(2000) });
    if (res.ok) {
      connectionDot.className = "connected";
      connectionText.textContent = "桌面端已连接";
      return true;
    }
  } catch {}
  connectionDot.className = "disconnected";
  connectionText.textContent = "桌面端未运行 — 双击启动.cmd";
  return false;
}

// ---- Tabs ----

function switchTab(name) {
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  $$(".tab-content").forEach((c) => c.classList.toggle("active", c.id === `tab-${name}`));
  if (name === "settings") loadRules();
  if (name === "downloads") loadDownloads();
}

// ---- Downloads ----

async function loadDownloads() {
  try {
    // Get recent downloads from background script (chrome.downloads API)
    const resp = await chrome.runtime.sendMessage({ type: "getRecentDownloads" });
    const items = resp ? resp.downloads : [];
    if (!items || items.length === 0) { showNoDownloads(); return; }

    $("#empty-state").classList.add("hidden");
    const list = $("#download-list");
    list.innerHTML = "";
    items.slice(0, 30).forEach((item) => list.appendChild(createDownloadEl(item)));
  } catch {
    showNoDownloads();
  }
}

function showNoDownloads() {
  $("#download-list").innerHTML = "";
  $("#empty-state").classList.remove("hidden");
}

function createDownloadEl(item) {
  const div = document.createElement("div");
  div.className = "download-item";

  const basename = getBasename(item.filename);
  const mimeShort = (item.mime || "").split("/")[0] || "";

  div.innerHTML = `
    <div class="dl-filename" title="${esc(item.filename)}">${esc(basename)}</div>
    <div class="dl-meta">
      <span class="dl-tag">${esc(mimeShort)}</span>
      <span class="dl-size-time">${formatSize(item.totalBytes)} · ${formatTime2(item.endTime)}</span>
    </div>
    <div class="dl-actions">
      <button data-action="open">打开文件</button>
      <button data-action="folder">打开文件夹</button>
    </div>
  `;

  div.querySelector('[data-action="open"]').addEventListener("click", () => {
    // Try chrome.downloads.open first (user gesture available)
    chrome.downloads.open(item.id).catch(() => {});
  });

  div.querySelector('[data-action="folder"]').addEventListener("click", () => {
    // Use desktop API to show in folder
    fetch(`${API}/api/show-in-folder`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: item.filename }),
    }).catch(() => {});
  });

  return div;
}

// ---- Rules ----

async function loadRules() {
  // Try desktop API first
  try {
    const res = await fetch(`${API}/api/rules`, { signal: AbortSignal.timeout(2000) });
    if (res.ok) {
      const data = await res.json();
      renderRules(data.rules || []);
      // Also sync rules to background
      chrome.runtime.sendMessage({ type: "syncRules" });
      return;
    }
  } catch {}
  // Fall back to cached rules from background
  try {
    const resp = await chrome.runtime.sendMessage({ type: "getRules" });
    if (resp && resp.rules) {
      renderRules(resp.rules);
    }
  } catch {}
}

function renderRules(rules) {
  const tbody = $("#rule-tbody");
  const empty = $("#rule-empty");

  if (rules.length === 0) {
    tbody.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  tbody.innerHTML = rules.map((r, i) => `
    <tr>
      <td><input type="checkbox" ${r.enabled ? "checked" : ""} data-idx="${i}"></td>
      <td>${esc(r.name)}</td>
      <td>${esc(r.extension)}</td>
      <td>${esc(r.target)}</td>
      <td>
        <div class="rule-actions">
          <button data-action="up" data-idx="${i}" title="上移">↑</button>
          <button data-action="down" data-idx="${i}" title="下移">↓</button>
          <button data-action="edit" data-idx="${i}" title="编辑">✎</button>
          <button data-action="delete" data-idx="${i}" class="danger" title="删除">✕</button>
        </div>
      </td>
    </tr>
  `).join("");

  // Bind events
  tbody.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
    cb.addEventListener("change", () => toggleRule(parseInt(cb.dataset.idx), cb.checked));
  });
  tbody.querySelectorAll('[data-action="up"]').forEach((b) => {
    b.addEventListener("click", () => moveRule(parseInt(b.dataset.idx), "up"));
  });
  tbody.querySelectorAll('[data-action="down"]').forEach((b) => {
    b.addEventListener("click", () => moveRule(parseInt(b.dataset.idx), "down"));
  });
  tbody.querySelectorAll('[data-action="edit"]').forEach((b) => {
    b.addEventListener("click", () => editRule(parseInt(b.dataset.idx)));
  });
  tbody.querySelectorAll('[data-action="delete"]').forEach((b) => {
    b.addEventListener("click", () => deleteRule(parseInt(b.dataset.idx)));
  });
}

async function toggleRule(idx, enabled) {
  await apiCall("PUT", `/api/rules/${idx}`, { enabled });
}

async function moveRule(idx, direction) {
  await apiCall("POST", `/api/rules/${idx}/move`, { direction });
  await loadRules();
}

function editRule(idx) {
  const rows = $$("#rule-tbody tr");
  const name = rows[idx]?.querySelectorAll("td")[1]?.textContent || "";
  const ext = rows[idx]?.querySelectorAll("td")[2]?.textContent || "";
  const folder = rows[idx]?.querySelectorAll("td")[3]?.textContent || "";

  editingIndex = idx;
  showRuleForm("编辑规则", name, ext, folder);
}

async function deleteRule(idx) {
  if (!confirm("确定删除这条规则？")) return;
  await apiCall("DELETE", `/api/rules/${idx}`);
  await loadRules();
}

function showAddForm() {
  editingIndex = -1;
  showRuleForm("添加规则", "", "", "");
}

function showRuleForm(title, name, ext, folder) {
  $("#rule-name").value = name;
  $("#rule-ext").value = ext;
  $("#rule-folder").value = folder;
  $("#rule-form").classList.remove("hidden");
  $("#rule-name").focus();
}

function hideRuleForm() {
  $("#rule-form").classList.add("hidden");
  editingIndex = -1;
}

async function saveRule() {
  const name = $("#rule-name").value.trim();
  const ext = $("#rule-ext").value.trim();
  const folder = $("#rule-folder").value.trim();
  if (!name || !ext || !folder) { alert("请填写所有字段"); return; }

  if (editingIndex >= 0) {
    await apiCall("PUT", `/api/rules/${editingIndex}`, { name, extension: ext, target: folder });
  } else {
    await apiCall("POST", "/api/rules", { name, extension: ext, target: folder });
  }

  hideRuleForm();
  await loadRules();
}

// ---- API Helper ----

async function apiCall(method, path, body) {
  try {
    await fetch(`${API}${path}`, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(3000),
    });
  } catch (e) {
    console.error("API call failed:", e);
  }
}

// ---- Utils ----

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s || "";
  return d.innerHTML;
}

function getBasename(fullPath) {
  const parts = (fullPath || "").replace(/\\/g, "/").split("/");
  return parts[parts.length - 1] || fullPath || "";
}

function formatSize(bytes) {
  if (!bytes) return "";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let size = bytes;
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++; }
  return size.toFixed(i === 0 ? 0 : 1) + " " + units[i];
}

function formatTime2(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  } catch { return ""; }
}
