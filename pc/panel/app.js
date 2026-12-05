const $ = (id) => document.getElementById(id);
const THEME_KEY = "lanlink-theme";
const themeQuery = window.matchMedia("(prefers-color-scheme: dark)");
const themeButtons = [...document.querySelectorAll("[data-theme-choice]")];

function applyTheme(mode, persist) {
  const resolved = mode === "system" ? (themeQuery.matches ? "dark" : "light") : mode;
  document.documentElement.dataset.theme = resolved;
  document.documentElement.dataset.themeMode = mode;
  for (const button of themeButtons) {
    const active = button.dataset.themeChoice === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if (persist) {
    try { localStorage.setItem(THEME_KEY, mode); } catch (_) { /* ignore */ }
  }
}

let themeMode = "system";
try {
  const saved = localStorage.getItem(THEME_KEY);
  if (saved === "light" || saved === "dark" || saved === "system") {
    themeMode = saved;
  }
} catch (_) { /* ignore */ }
applyTheme(themeMode, false);

for (const button of themeButtons) {
  button.addEventListener("click", () => {
    themeMode = button.dataset.themeChoice;
    applyTheme(themeMode, true);
  });
}

function onSystemThemeChange() {
  if (document.documentElement.dataset.themeMode === "system") {
    applyTheme("system", false);
  }
}
if (themeQuery.addEventListener) {
  themeQuery.addEventListener("change", onSystemThemeChange);
} else if (themeQuery.addListener) {
  themeQuery.addListener(onSystemThemeChange);
}

let lastQrKey = "";
let lastDeviceKey = "";
let state = null;
let busy = false;
let historyOpen = false;
let lastAdbKey = "";
let lastPortKey = "";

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
  tcp_closed: "TCP 不可达",
  pairing_port_or_unpaired: "疑似配对端口 / 未配对",
  unverified: "状态未确认",
  bad_target: "地址无效",
  failed: "失败",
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
    $("adbInfo").textContent = `${info.adb_version ? "adb " + info.adb_version + " · " : ""}每 4 秒自动检查 · 最近 ${time}`;
  } else {
    $("adbInfo").textContent = "正在检查 adb…";
  }
  $("adbInfo").title = info.adb_path || "";
}

function renderPortScan(info) {
  info = info || {};
  const status = info.status || "idle";
  const running = status === "running";
  const button = $("adbPortScanBtn");
  const stop = $("adbPortScanStop");
  const wrap = $("adbPortWrap");
  const bar = $("adbPortBar");
  const statusEl = $("adbPortStatus");
  const list = $("adbPortResults");

  button.disabled = running;
  stop.hidden = !running;
  wrap.hidden = !running && !(info.checked > 0);
  const total = Number(info.total) || 0;
  const checked = Number(info.checked) || 0;
  const openCount = Array.isArray(info.open_ports) ? info.open_ports.length : 0;
  if (total > 0) {
    bar.style.width = `${Math.min(100, Math.round(checked * 100 / total))}%`;
  }

  if (running) {
    statusEl.textContent = `正在扫描 ${info.host || ""}：${checked}/${total}，已发现 ${openCount} 个开放端口…`;
  } else if (status === "done" || status === "failed" || status === "stopped") {
    statusEl.textContent = info.message || status;
  } else {
    statusEl.textContent = "";
  }

  const key = JSON.stringify([
    status, info.host, info.checked, info.open_ports, info.results, info.message,
  ]);
  if (key !== lastPortKey) {
    lastPortKey = key;
    list.replaceChildren();
    const results = Array.isArray(info.results) ? info.results : [];
    for (const result of results) {
      const li = document.createElement("li");
      const row = document.createElement("div");
      row.className = "service-row";
      const content = document.createElement("div");
      content.className = "info";
      const name = document.createElement("div");
      name.className = "name";
      name.textContent = `端口 ${result.port}`;
      const meta = document.createElement("div");
      meta.className = "meta";
      const badge = document.createElement("span");
      badge.className = "badge " + (result.ok ? "ok" : "warn");
      badge.textContent = result.ok ? "已连接" : (ADB_STATE_LABELS[result.state] || result.state || "失败");
      meta.append(badge, document.createTextNode(result.message || ""));
      content.append(name, meta);
      const actions = document.createElement("div");
      actions.className = "actions";
      if (!result.ok) {
        const retry = document.createElement("button");
        retry.className = "ghost small";
        retry.textContent = "连接";
        retry.addEventListener("click", () => {
          const host = info.host || $("adbConnectHost").value.trim();
          if (host) connectAdb(host, result.port);
        });
        actions.append(retry);
      }
      row.append(content, actions);
      li.append(row);
      list.append(li);
    }
  }
}

function renderAdbPairing(info) {
  info = info || {};
  const status = info.status || "idle";
  const wrap = $("adbQrWrap");
  const img = $("adbQr");
  const start = $("adbQrStart");
  const stop = $("adbQrStop");
  const statusEl = $("adbQrStatus");
  const active = status === "starting" || status === "waiting";

  if (active && info.has_qr) {
    wrap.hidden = false;
    if (img.dataset.key !== String(info.started_at || "")) {
      img.dataset.key = String(info.started_at || "");
      img.src = `/api/adb/qr.png?t=${Date.now()}`;
    }
    stop.hidden = false;
    start.textContent = "重新生成二维码";
  } else {
    wrap.hidden = true;
    stop.hidden = true;
    start.textContent = "生成配对二维码";
  }

  if (status === "starting") {
    statusEl.textContent = "正在生成二维码…";
  } else if (status === "waiting") {
    statusEl.textContent = "等待手机扫描二维码";
  } else if (status === "paired") {
    statusEl.textContent = "配对成功，正在刷新设备列表";
  } else if (status === "failed") {
    statusEl.textContent = "配对失败：" + (info.message || "未知错误");
  } else if (status === "stopped") {
    statusEl.textContent = "已取消";
  } else {
    statusEl.textContent = "生成后，在手机“无线调试 → 使用二维码配对设备”中扫描。";
  }
}

const ADB_SERVICE_KIND = { connect: "连接服务", pairing: "配对服务" };

function adbServiceConnected(service) {
  const devices = state?.wireless_debug?.devices || [];
  const target = `${service.host}:${service.port}`;
  return devices.some((device) =>
    device.state === "device" && (
      device.serial === target ||
      (service.serial && device.serial.includes(service.serial))
    )
  );
}

function renderAdbServices(services) {
  const list = $("adbServices");
  list.replaceChildren();
  for (const service of services) {
    const li = document.createElement("li");
    const row = document.createElement("div");
    row.className = "service-row";
    const info = document.createElement("div");
    info.className = "info";
    const name = document.createElement("div");
    name.className = "name";
    name.textContent = service.given_name || service.model || service.name;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${ADB_SERVICE_KIND[service.kind] || service.kind} · ${service.host}:${service.port}${service.cached ? " · 缓存" : ""}`;
    info.append(name, meta);
    const extra = [
      service.serial,
      service.model,
      service.api ? `API ${service.api}` : "",
    ].filter(Boolean).join(" · ");
    if (extra) {
      const serial = document.createElement("div");
      serial.className = "serial";
      serial.textContent = extra;
      info.append(serial);
    }
    const actions = document.createElement("div");
    actions.className = "actions";
    const button = document.createElement("button");
    button.className = "ghost small";
    if (service.kind === "connect") {
      const connected = adbServiceConnected(service);
      button.textContent = connected ? "已连接" : "连接";
      button.disabled = connected;
      if (!connected) {
        button.addEventListener("click", () => connectAdb(service.host, service.port));
      }
    } else {
      button.textContent = "填入";
      button.addEventListener("click", () => {
        $("adbPairHost").value = service.host;
        $("adbPairPort").value = String(service.port);
        $("adbPairStatus").textContent = "已填入配对端口，请输入手机上的 6 位配对码";
        $("adbPairCode").focus();
      });
    }
    actions.append(button);
    row.append(info, actions);
    li.append(row);
    list.append(li);
  }
  $("adbServicesEmpty").hidden = services.length > 0;
  if (!services.length) {
    $("adbServicesEmpty").textContent = "未发现无线调试服务";
  }
}

async function scanAdb() {
  const button = $("adbScanBtn");
  const empty = $("adbServicesEmpty");
  button.disabled = true;
  empty.hidden = false;
  empty.textContent = "正在扫描 mDNS…";
  $("adbServices").replaceChildren();
  try {
    const res = await postJson("/api/adb/scan");
    const services = Array.isArray(res.services) ? res.services : [];
    renderAdbServices(services);
    if (res.message && !services.length) {
      empty.hidden = false;
      empty.textContent = res.message;
    }
    const pairing = services.find((item) => item.kind === "pairing");
    if (pairing) {
      if (!$("adbPairHost").value) $("adbPairHost").value = pairing.host;
      if (!$("adbPairPort").value) $("adbPairPort").value = String(pairing.port);
    }
    const connect = services.find((item) => item.kind === "connect");
    if (connect) {
      if (!$("adbConnectHost").value) $("adbConnectHost").value = connect.host;
      if (!$("adbConnectPort").value) $("adbConnectPort").value = String(connect.port);
    }
  } catch (err) {
    empty.hidden = false;
    empty.textContent = "扫描失败：" + err.message;
  } finally {
    button.disabled = false;
  }
}

async function connectAdb(host, port) {
  const status = $("adbConnectStatus");
  status.textContent = `正在连接 ${host}:${port}…`;
  try {
    const res = await postJson("/api/adb/connect", { host, port });
    status.textContent = res.message || (res.ok ? "连接成功" : "连接失败");
    toast(res.ok ? "连接成功" : "连接失败");
    if (res.ok) loadState();
  } catch (err) {
    status.textContent = "连接失败：" + err.message;
    toast("连接失败：" + err.message);
  }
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
  renderAdbPairing(data.wireless_pairing || {});
  renderPortScan(data.wireless_portscan || {});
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

$("adbScanBtn").addEventListener("click", scanAdb);

$("adbQrStart").addEventListener("click", async () => {
  $("adbQrStatus").textContent = "正在生成二维码…";
  try {
    const res = await postJson("/api/adb/qr/start");
    if (res.status === "failed") toast(res.message || "生成二维码失败");
    else toast("二维码已生成");
    loadState();
  } catch (err) {
    $("adbQrStatus").textContent = "生成失败：" + err.message;
    toast("生成失败：" + err.message);
  }
});

$("adbQrStop").addEventListener("click", async () => {
  try {
    await postJson("/api/adb/qr/stop");
    toast("已取消二维码配对");
    loadState();
  } catch (err) {
    toast("取消失败：" + err.message);
  }
});

$("adbPairBtn").addEventListener("click", async () => {
  const host = $("adbPairHost").value.trim();
  const port = Number.parseInt($("adbPairPort").value, 10);
  const code = $("adbPairCode").value.trim();
  const status = $("adbPairStatus");
  if (!host || !Number.isInteger(port) || !/^\d{6}$/.test(code)) {
    status.textContent = "请填写手机 IP、配对端口和 6 位配对码";
    return;
  }
  status.textContent = "正在配对…";
  $("adbPairBtn").disabled = true;
  try {
    const res = await postJson("/api/adb/pair", { host, port, code });
    status.textContent = res.message || (res.ok ? "配对成功" : "配对失败");
    toast(res.ok ? "配对成功" : "配对失败");
    if (res.ok) {
      $("adbPairCode").value = "";
      loadState();
      scanAdb();
    }
  } catch (err) {
    status.textContent = "配对失败：" + err.message;
    toast("配对失败：" + err.message);
  } finally {
    $("adbPairBtn").disabled = false;
  }
});

$("adbConnectBtn").addEventListener("click", () => {
  const host = $("adbConnectHost").value.trim();
  const port = Number.parseInt($("adbConnectPort").value, 10);
  if (!host || !Number.isInteger(port)) {
    $("adbConnectStatus").textContent = "请填写手机 IP 和连接端口";
    return;
  }
  connectAdb(host, port);
});

$("adbPortScanBtn").addEventListener("click", async () => {
  const host = $("adbConnectHost").value.trim();
  if (!host) {
    $("adbPortStatus").textContent = "请先填写手机 IP（或先点“扫描”自动填入）";
    return;
  }
  $("adbPortStatus").textContent = "正在启动端口扫描…";
  try {
    const res = await postJson("/api/adb/portscan/start", { host });
    if (res.status === "failed") toast(res.message || "端口扫描启动失败");
    else toast("开始扫描 30000–61000");
    loadState();
  } catch (err) {
    $("adbPortStatus").textContent = "启动失败：" + err.message;
    toast("端口扫描启动失败：" + err.message);
  }
});

$("adbPortScanStop").addEventListener("click", async () => {
  try {
    await postJson("/api/adb/portscan/stop");
    toast("已停止端口扫描");
    loadState();
  } catch (err) {
    toast("停止失败：" + err.message);
  }
});

async function repairAdb(mode) {
  const status = $("adbRepairStatus");
  status.textContent = mode === "reset" ? "正在重置 adb…" : "正在修复…";
  try {
    const res = await postJson("/api/adb/repair", { mode });
    status.textContent = res.message || (res.ok ? "完成" : "失败");
    toast(res.ok ? "无线调试修复完成" : "修复失败");
    loadState();
  } catch (err) {
    status.textContent = "修复失败：" + err.message;
    toast("修复失败：" + err.message);
  }
}

$("adbRepairReconnect").addEventListener("click", () => repairAdb("reconnect"));
$("adbRepairCache").addEventListener("click", () => repairAdb("cache"));
$("adbRepairReset").addEventListener("click", () => {
  if (!confirm("重置会清空端口缓存、断开无线连接并重启 adb server，可能影响 Android Studio 调试。继续？")) {
    return;
  }
  repairAdb("reset");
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