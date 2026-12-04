const $ = (id) => document.getElementById(id);
let lastQrKey = "";
let lastDeviceKey = "";
let state = null;
let busy = false;
let historyOpen = false;
let lastAdbKey = "";

const ADB_STATE_LABELS = {
  device: "已连接",
  offline: "离线",
  unauthorized: "未授权",
  authorizing: "等待授权",
  connecting: "连接中",
  recovery: "Recovery",
  sideload: "Sideload",
  bootloader: "Bootloader",
  host: "Host",
  unknown: "未知",
};

function adbStateClass(state) {
  if (state === "device") return "ok";
  if (state === "offline" || state === "unauthorized") return "bad";
  return "warn";
}

function toast(message, ms = 2200) {
  const el = $("toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { el.hidden = true; }, ms);
}

function formatSize(bytes) {
  if (!Number.isFinite(bytes)) return "";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes, i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
  return `${value.toFixed(value >= 10 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function formatTime(ts) {
  const d = new Date(ts * 1000);
  const now = new Date();
  const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return hm;
  return `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}

function renderDevices(devices) {
  const list = $("devices");
  const key = JSON.stringify(devices.map((d) => [d.id, d.name]));
  if (key !== lastDeviceKey) {
    lastDeviceKey = key;
    list.replaceChildren();
    for (const device of devices) {
      const li = document.createElement("li");
      const name = document.createElement("strong");
      name.textContent = device.name;
      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = `${device.platform} · 已连接 ${formatTime(device.connected_at)}`;
      li.append(name, meta);
      list.append(li);
    }
  }
  $("deviceCount").textContent = String(devices.length);
  $("devicesEmpty").hidden = devices.length > 0;

  const select = $("target");
  const current = select.value;
  const wanted = ["all", ...devices.map((d) => d.id)];
  const existing = [...select.options].map((o) => o.value);
  if (JSON.stringify(wanted) !== JSON.stringify(existing)) {
    select.replaceChildren();
    const all = document.createElement("option");
    all.value = "all";
    all.textContent = "全部已连接设备";
    select.append(all);
    for (const device of devices) {
      const option = document.createElement("option");
      option.value = device.id;
      option.textContent = device.name;
      select.append(option);
    }
    select.value = wanted.includes(current) ? current : "all";
  }
}

function renderHistory(history) {
  const list = $("history");
  list.replaceChildren();
  for (const item of history) {
    const li = document.createElement("li");
    li.className = "click";
    li.title = "点击复制到电脑剪贴板";
    const meta = document.createElement("div");
    meta.className = "meta";
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = item.origin || "未知";
    meta.append(badge, document.createTextNode(formatTime(item.ts)));
    const text = document.createElement("div");
    text.className = "text";
    text.textContent = item.text;
    li.append(meta, text);
    li.addEventListener("click", () => copyToPc(item.text));
    list.append(li);
  }
  $("historyEmpty").hidden = history.length > 0;
  $("toggleHistory").textContent = historyOpen
    ? "隐藏传输记录"
    : `显示传输记录 (${history.length})`;
}

async function copyToPc(text) {
  try {
    const res = await fetch("/api/clipboard", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!res.ok) throw new Error(await res.text());
    toast("已复制到电脑剪贴板");
  } catch (err) {
    toast("复制失败：" + err.message);
  }
}

function renderReceived(files) {
  const list = $("received");
  list.replaceChildren();
  for (const file of files) {
    const li = document.createElement("li");
    const name = document.createElement("div");
    name.textContent = file.name;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${formatSize(file.size)} · ${formatTime(file.mtime)}`;
    li.append(name, meta);
    list.append(li);
  }
  $("receivedEmpty").hidden = files.length > 0;
}

function renderWirelessDebug(info) {
  const devices = Array.isArray(info.devices) ? info.devices : [];
  const key = JSON.stringify([
    info.error || "",
    info.adb_available || false,
    devices.map((d) => [d.serial, d.state, d.model, d.product]),
  ]);
  if (key !== lastAdbKey) {
    lastAdbKey = key;
    const list = $("adbDevices");
    list.replaceChildren();
    for (const device of devices) {
      const li = document.createElement("li");
      const name = document.createElement("div");
      name.className = "name";
      name.textContent = (device.model || device.device || "无线调试设备")
        .replace(/_/g, " ");
      const meta = document.createElement("div");
      meta.className = "meta";
      const badge = document.createElement("span");
      badge.className = "badge " + adbStateClass(device.state);
      badge.textContent = ADB_STATE_LABELS[device.state] || device.state;
      meta.append(badge);
      const detail = [
        device.product,
        device.transport_id ? `transport ${device.transport_id}` : "",
      ].filter(Boolean).join(" · ");
      if (detail) meta.append(document.createTextNode(detail));
      const serial = document.createElement("div");
      serial.className = "serial";
      serial.textContent = device.serial;
      li.append(name, meta, serial);
      list.append(li);
    }
  }
  $("adbCount").textContent = String(devices.length);
  $("adbEmpty").hidden = devices.length > 0;
  $("adbEmpty").textContent = info.error
    || (info.updated_at ? "没有无线调试设备" : "正在检查 adb…");
  if (info.updated_at) {
    const at = new Date(info.updated_at * 1000);
    const time = at.toLocaleTimeString([], {
      hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    $("adbInfo").textContent = `每 4 秒自动检查 · 最近 ${time}`;
  } else {
    $("adbInfo").textContent = "正在检查 adb…";
  }
  $("adbInfo").title = info.adb_path || "";
}

function renderState(data) {
  state = data;
  $("version").textContent = "v" + data.version;
  const connected = data.devices.length;
  $("dot").classList.toggle("on", connected > 0);
  $("statusText").textContent = connected > 0
    ? `已连接 ${connected} 台设备`
    : "等待手机连接";

  if (data.lan_ip) {
    $("lanInfo").textContent = `${data.lan_ip} · ${data.lan_alias || "LAN"} · 端口 ${data.port}`;
  } else {
    $("lanInfo").textContent = "未找到局域网地址（连接 Wi-Fi 或热点后自动刷新）";
  }

  const qrKey = `${data.lan_ip}|${data.port}|${data.pair_code}`;
  const img = $("qr");
  const empty = $("qrEmpty");
  if (data.lan_ip && qrKey !== lastQrKey) {
    lastQrKey = qrKey;
    img.src = `/api/qr.png?t=${Date.now()}`;
    img.hidden = false;
    empty.hidden = true;
  } else if (!data.lan_ip) {
    img.hidden = true;
    empty.hidden = false;
  }

  $("pairUri").value = data.pairing_uri || "";
  $("pairCode").textContent = data.pair_code || "------";
  $("pauseToggle").checked = !!data.paused;
  $("autoStart").checked = !!data.auto_start;
  $("contextMenu").checked = !!data.context_menu;
  $("receiveDir").textContent = data.receive_dir || "";
  if (document.activeElement !== $("deviceName")) {
    $("deviceName").value = data.device_name || "";
  }
  $("firewallWarn").hidden = !!data.firewall_ok;

  renderDevices(data.devices);
  renderHistory(data.history);
  renderReceived(data.received);
  renderWirelessDebug(data.wireless_debug || {});
}

async function loadState() {
  try {
    const res = await fetch("/api/state", { cache: "no-store" });
    if (!res.ok) throw new Error(await res.text());
    renderState(await res.json());
  } catch (err) {
    $("dot").classList.remove("on");
    $("statusText").textContent = "面板连接失败";
  }
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.json();
}

$("copyUri").addEventListener("click", async () => {
  const value = $("pairUri").value;
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    const input = $("pairUri");
    input.select();
    document.execCommand("copy");
  }
  toast("配对链接已复制");
});

$("pauseToggle").addEventListener("change", async (event) => {
  try {
    await postJson("/api/settings", { paused: event.target.checked });
    toast(event.target.checked ? "已暂停电脑剪贴板同步" : "已恢复同步");
  } catch (err) { toast("设置失败：" + err.message); }
});

$("autoStart").addEventListener("change", async (event) => {
  try {
    await postJson("/api/settings", { auto_start: event.target.checked });
    toast(event.target.checked ? "已开启开机自启" : "已关闭开机自启");
  } catch (err) { toast("设置失败：" + err.message); }
});

$("saveDeviceName").addEventListener("click", async () => {
  const name = $("deviceName").value.trim();
  if (!name) {
    toast("电脑显示名不能为空");
    return;
  }
  try {
    await postJson("/api/device-name", { name });
    toast("已更新电脑显示名");
    loadState();
  } catch (err) {
    toast("保存失败：" + err.message);
  }
});

$("contextMenu").addEventListener("change", async (event) => {
  try {
    const res = await postJson("/api/context-menu", { enabled: event.target.checked });
    toast(res.installed ? "已添加资源管理器右键菜单" : "已移除资源管理器右键菜单");
    loadState();
  } catch (err) {
    event.target.checked = !event.target.checked;
    toast("设置失败：" + err.message);
  }
});

$("toggleHistory").addEventListener("click", () => {
  historyOpen = !historyOpen;
  $("history").hidden = !historyOpen;
  const count = state?.history?.length ?? 0;
  $("toggleHistory").textContent = historyOpen
    ? "隐藏传输记录"
    : `显示传输记录 (${count})`;
});

$("regenPairCode").addEventListener("click", async () => {
  if (!confirm("换一个配对码后，旧码立即失效；已连接的手机不受影响。继续？")) return;
  try {
    await postJson("/api/pair-code");
    toast("已生成新的配对码");
    loadState();
  } catch (err) { toast("操作失败：" + err.message); }
});

$("regenToken").addEventListener("click", async () => {
  if (!confirm("重新生成后，所有手机都需要重新扫码。继续？")) return;
  try {
    await postJson("/api/token/regenerate");
    lastQrKey = "";
    toast("已生成新的配对 token");
    loadState();
  } catch (err) { toast("操作失败：" + err.message); }
});

$("addFirewall").addEventListener("click", async () => {
  try {
    const res = await postJson("/api/firewall");
    toast(res.message || (res.ok ? "已添加" : "添加失败"));
    setTimeout(loadState, 1500);
  } catch (err) { toast("操作失败：" + err.message); }
});

$("openFolder").addEventListener("click", async () => {
  try { await postJson("/api/open-folder"); }
  catch (err) { toast("打开失败：" + err.message); }
});

$("refreshAdb").addEventListener("click", async () => {
  try {
    await postJson("/api/adb-refresh");
    toast("正在刷新无线调试设备");
    setTimeout(loadState, 1200);
  } catch (err) {
    toast("刷新失败：" + err.message);
  }
});

const drop = $("drop");
const fileInput = $("fileInput");
$("pickFile").addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  if (fileInput.files.length) sendFiles([...fileInput.files]);
  fileInput.value = "";
});

drop.addEventListener("dragover", (event) => {
  event.preventDefault();
  drop.classList.add("over");
});
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (event) => {
  event.preventDefault();
  drop.classList.remove("over");
  const files = [...event.dataTransfer.files];
  if (files.length) sendFiles(files);
});

async function sendFiles(files) {
  if (busy) { toast("正在发送，请稍候"); return; }
  busy = true;
  const target = $("target").value;
  const progress = $("sendProgress");
  const bar = $("sendBar");
  progress.hidden = false;
  const results = $("sendResult");
  results.replaceChildren();

  for (const file of files) {
    const li = document.createElement("li");
    const name = document.createElement("div");
    name.textContent = file.name;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${formatSize(file.size)} · 发送中…`;
    li.append(name, meta);
    results.prepend(li);

    try {
      await uploadOne(file, target, (ratio) => {
        bar.style.width = `${Math.round(ratio * 100)}%`;
        meta.textContent = `${formatSize(file.size)} · ${Math.round(ratio * 100)}%`;
      });
      meta.textContent = `${formatSize(file.size)} · 已发送`;
    } catch (err) {
      meta.textContent = `${formatSize(file.size)} · 失败：${err.message}`;
    }
  }
  bar.style.width = "100%";
  setTimeout(() => { progress.hidden = true; bar.style.width = "0"; }, 1200);
  busy = false;
}

function uploadOne(file, target, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/send");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new Error(xhr.responseText || xhr.statusText));
    };
    xhr.onerror = () => reject(new Error("网络错误"));
    const form = new FormData();
    form.append("file", file);
    form.append("device_id", target);
    xhr.send(form);
  });
}

loadState();
setInterval(loadState, 2000);