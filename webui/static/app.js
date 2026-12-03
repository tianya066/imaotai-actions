const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

const state = { data: null, stream: null, running: false };

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-IMAOTAI-UI": "1",
      ...(options.headers || {}),
    },
  });
  const text = await response.text();
  let payload = {};
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    payload = { detail: text };
  }
  if (!response.ok) {
    throw new Error(payload.detail || `HTTP ${response.status}`);
  }
  return payload;
}

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function toast(message, type = "ok") {
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.textContent = message;
  $("#toastWrap").appendChild(node);
  setTimeout(() => node.remove(), 3600);
}

function openModal(id) {
  $(`#${id}`).hidden = false;
}

function closeModal(id) {
  $(`#${id}`).hidden = true;
}

function tokenBadge(days) {
  if (days === null || days === undefined) return `<span class="chip">登录状态未知</span>`;
  if (days <= 0) return `<span class="chip bad">登录已过期</span>`;
  if (days <= 3) return `<span class="chip warn">登录剩余 ${days} 天</span>`;
  return `<span class="chip good">登录剩余 ${days} 天</span>`;
}

const SHOP_MODE_LABELS = {
  SMART: "智能选店",
  NEAREST: "最近门店",
  INVENTORY: "库存最多",
};

function shopModeLabel(mode) {
  return SHOP_MODE_LABELS[mode] || mode || "智能选店";
}

function outOfChina(lat, lng) {
  return lng < 72.004 || lng > 137.8347 || lat < 0.8293 || lat > 55.8271;
}

function transformLat(x, y) {
  let ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
  ret += ((20.0 * Math.sin(6.0 * x * Math.PI) + 20.0 * Math.sin(2.0 * x * Math.PI)) * 2.0) / 3.0;
  ret += ((20.0 * Math.sin(y * Math.PI) + 40.0 * Math.sin((y / 3.0) * Math.PI)) * 2.0) / 3.0;
  ret += ((160.0 * Math.sin((y / 12.0) * Math.PI) + 320 * Math.sin((y * Math.PI) / 30.0)) * 2.0) / 3.0;
  return ret;
}

function transformLng(x, y) {
  let ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
  ret += ((20.0 * Math.sin(6.0 * x * Math.PI) + 20.0 * Math.sin(2.0 * x * Math.PI)) * 2.0) / 3.0;
  ret += ((20.0 * Math.sin(x * Math.PI) + 40.0 * Math.sin((x / 3.0) * Math.PI)) * 2.0) / 3.0;
  ret += ((150.0 * Math.sin((x / 12.0) * Math.PI) + 300.0 * Math.sin((x / 30.0) * Math.PI)) * 2.0) / 3.0;
  return ret;
}

function wgs84ToGcj02(lat, lng) {
  if (outOfChina(lat, lng)) return [lat, lng];
  const a = 6378245.0;
  const ee = 0.00669342162296594323;
  let dLat = transformLat(lng - 105.0, lat - 35.0);
  let dLng = transformLng(lng - 105.0, lat - 35.0);
  const radLat = (lat / 180.0) * Math.PI;
  let magic = Math.sin(radLat);
  magic = 1 - ee * magic * magic;
  const sqrtMagic = Math.sqrt(magic);
  dLat = (dLat * 180.0) / (((a * (1 - ee)) / (magic * sqrtMagic)) * Math.PI);
  dLng = (dLng * 180.0) / ((a / sqrtMagic) * Math.cos(radLat) * Math.PI);
  return [lat + dLat, lng + dLng];
}

function gcj02ToWgs84(lat, lng) {
  const [gcjLat, gcjLng] = wgs84ToGcj02(lat, lng);
  return [lat * 2 - gcjLat, lng * 2 - gcjLng];
}

function parseCoordinate(text) {
  const match = text.match(/(-?\d{1,3}(?:\.\d+)?)\s*[,，]\s*(-?\d{1,3}(?:\.\d+)?)/);
  if (!match) return null;
  const first = Number(match[1]);
  const second = Number(match[2]);
  const lat = Math.abs(first) > 90 ? second : first;
  const lng = Math.abs(first) > 90 ? first : second;
  if (Math.abs(lat) > 90 || Math.abs(lng) > 180) return null;
  return { lat, lng };
}

function fillGeoFields(prefix, lat, lng, province, city) {
  document.getElementById(`${prefix}Lat`).value = Number(lat).toFixed(6);
  document.getElementById(`${prefix}Lng`).value = Number(lng).toFixed(6);
  if (province) document.getElementById(`${prefix}Province`).value = province;
  if (city) document.getElementById(`${prefix}City`).value = city;
}

function pickOnAmap(hint) {
  hint.textContent = "在高德拾取器点选门店位置，复制「经度,纬度」粘贴到左侧输入框，再点「解析地址」";
  window.open("https://lbs.amap.com/tools/picker", "_blank", "noopener");
}

async function geocodeAddress(prefix) {
  const isAdd = prefix === "add";
  const input = document.getElementById(isAdd ? "addrAdd" : "addrSet");
  const button = document.getElementById(isAdd ? "btnGeocodeAdd" : "btnGeocodeSettings");
  const hint = document.getElementById(isAdd ? "locateHintAdd" : "locateHintSettings");
  const text = input.value.trim();
  if (!text) {
    toast("请先输入地址或坐标", "err");
    return;
  }
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "解析中…";
  try {
    const coordinate = parseCoordinate(text);
    if (coordinate) {
      fillGeoFields(prefix, coordinate.lat, coordinate.lng);
      const [wLat, wLng] = gcj02ToWgs84(coordinate.lat, coordinate.lng);
      try {
        const geo = await api(`/api/geo/reverse?lat=${wLat}&lng=${wLng}`);
        if (geo.province) document.getElementById(`${prefix}Province`).value = geo.province;
        if (geo.city) document.getElementById(`${prefix}City`).value = geo.city;
        hint.textContent = `坐标已填入：${geo.province || ""} ${geo.city || ""}（GCJ-02，可微调）`;
      } catch {
        hint.textContent = "坐标已填入（GCJ-02），行政区解析失败，请手动选择";
      }
      toast("坐标已填入");
    } else {
      const geo = await api(`/api/geo/search?q=${encodeURIComponent(text)}`);
      fillGeoFields(prefix, geo.lat, geo.lng, geo.province, geo.city);
      hint.textContent = `已定位：${geo.label || text}（${geo.source === "amap" ? "高德" : "OpenStreetMap"}，GCJ-02）`;
      toast("地址解析成功");
    }
  } catch (error) {
    hint.textContent = `解析失败：${error.message}`;
    toast(`解析失败：${error.message}`, "err");
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

function getPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("当前浏览器不支持定位"));
      return;
    }
    navigator.geolocation.getCurrentPosition(resolve, reject, {
      enableHighAccuracy: true,
      timeout: 15000,
      maximumAge: 0,
    });
  });
}

async function autoLocate(prefix, button, hint) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "定位中…";
  hint.textContent = "正在请求浏览器定位权限…";
  try {
    const position = await getPosition();
    const [lat, lng] = wgs84ToGcj02(position.coords.latitude, position.coords.longitude);
    const accuracy = Math.round(position.coords.accuracy || 0);
    document.getElementById(`${prefix}Lat`).value = lat.toFixed(6);
    document.getElementById(`${prefix}Lng`).value = lng.toFixed(6);
    hint.textContent = "已获取坐标，正在解析省/市…";
    try {
      const geo = await api(`/api/geo/reverse?lat=${lat}&lng=${lng}`);
      if (geo.province) document.getElementById(`${prefix}Province`).value = geo.province;
      if (geo.city) document.getElementById(`${prefix}City`).value = geo.city;
      hint.textContent = `已填充：${geo.province || ""} ${geo.city || ""}（GCJ-02，精度约 ${accuracy} 米）`;
      if (accuracy > 1000) {
        hint.textContent += "，精度较低，建议改用「地址解析」或「高德拾取」";
      }
    } catch {
      hint.textContent = "坐标已填充，但省/市解析失败，请手动选择";
    }
    toast("已获取当前位置");
  } catch (error) {
    const message = error && error.code === 1
      ? "定位权限被拒绝，请在浏览器地址栏允许定位"
      : `定位失败：${error.message || "请检查系统定位服务"}`;
    hint.textContent = message;
    toast(message, "err");
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

function renderAccounts() {
  const accounts = state.data?.accounts || [];
  const list = $("#accountList");
  $("#accountSummary").textContent = accounts.length
    ? `${accounts.length} 个账号 · ${accounts.filter((a) => a.ready).length} 个可用`
    : "暂无账号";

  if (!accounts.length) {
    list.innerHTML = `<div class="empty">还没有账号<br>点击右上角「+ 添加账号」开始</div>`;
    return;
  }

  list.innerHTML = accounts
    .map((account) => {
      const products = (account.product_ids || []).length
        ? `商品 ${account.product_ids.length} 个`
        : "商品：当日全部";
      const meta = [account.province, account.city].filter(Boolean).join(" ") || "未设置地区";
      return `
        <article class="account-card ${account.ready ? "" : "offline"}">
          <div class="ac-head">
            <div class="ac-label">${esc(account.label)}</div>
            ${tokenBadge(account.token_days)}
          </div>
          <div class="ac-phone">${esc(account.mobile_masked)}</div>
          <div class="ac-meta">${esc(meta)}</div>
          <div class="ac-chips">
            <span class="chip">v${esc(account.mt_version)}</span>
            <span class="chip">${esc(products)}</span>
            <span class="chip">${esc(shopModeLabel(account.shop_mode))}</span>
            ${account.has_mt_r ? '<span class="chip">MT-R</span>' : ""}
          </div>
          <div class="ac-foot">
            <span class="hint" style="margin:0">用户ID ${esc(account.user_id || "-")}</span>
            <div class="ac-actions">
              <button data-act="edit" data-id="${esc(account.id)}">编辑</button>
              <button data-act="del" data-id="${esc(account.id)}" class="danger">删除</button>
            </div>
          </div>
        </article>`;
    })
    .join("");
}

function renderSettings(settings) {
  const schedule = state.data?.schedule || {};
  $("#schedReserve").textContent = schedule.reserve || "08:55";
  $("#schedQuery").textContent = schedule.query || "18:10";
  $("#setScheduleEnabled").checked = schedule.enabled !== false;
  $("#setScheduleReserve").value = schedule.reserve || "08:55";
  $("#setScheduleQuery").value = schedule.query || "18:10";
  const last = schedule.last || {};
  $("#scheduleState").textContent = schedule.running
    ? `已启用 · 上次预约 ${last.reserve || "无"} · 上次查询 ${last.query || "无"}`
    : "调度线程未运行";
  $("#setAutostart").checked = Boolean(schedule.autostart);
  $("#autostartRow").style.display = schedule.autostart_supported ? "" : "none";
  if (!settings) return;
  $("#setReserveTime").value = settings.reserve_time || "09:00";
  $("#setShopMode").value = settings.shop_mode || "SMART";
  $("#setProducts").value = settings.product_ids || "";
  $("#setProvince").value = settings.province || "";
  $("#setCity").value = settings.city || "";
  $("#setLat").value = settings.lat || "";
  $("#setLng").value = settings.lng || "";
  $("#setProxy").value = settings.proxy || "";
  $("#setRewards").checked = String(settings.enable_rewards) !== "false";
  $("#setTravel").checked = String(settings.enable_travel) !== "false";
  const notify = settings.notify || {};
  $("#setSckey").placeholder = notify.sckey ? "已配置（留空保持不变）" : "SCT...";
  $("#setPushplus").placeholder = notify.pushplus ? "已配置（留空保持不变）" : "";
  $("#setTgToken").placeholder = notify.telegram ? "已配置（留空保持不变）" : "";
  $("#setTgChat").placeholder = notify.telegram ? "已配置（留空保持不变）" : "";
  $("#setBark").placeholder = notify.bark ? "已配置（留空保持不变）" : "https://api.day.app/xxx";
  $("#setWebhook").placeholder = notify.webhook ? "已配置（留空保持不变）" : "";
  $("#setAmapKey").placeholder = settings.amap_key_set ? "已配置（留空保持不变）" : "粘贴高德 Web 服务 Key";
}

async function refresh() {
  try {
    state.data = await api("/api/state");
    $("#versionPill").textContent = `v${state.data.version} · App ${state.data.latest_version}`;
    renderAccounts();
    renderSettings(state.data.settings);
    if (state.data.active) {
      setRunning(true);
    }
  } catch (error) {
    toast(`加载失败：${error.message}`, "err");
  }
}

function setRunning(running) {
  state.running = running;
  const dot = $("#runDot");
  dot.classList.toggle("running", running);
  dot.querySelector("span").textContent = running ? "运行中" : "空闲";
  $$("#modeGrid button").forEach((button) => {
    button.disabled = running;
  });
}

function consoleLine(line) {
  let cls = "";
  if (/成功|✅|正常/.test(line)) cls = "c-ok";
  else if (/WARNING|失败|❌|错误|Traceback|Error/.test(line)) cls = "c-err";
  else if (/INFO|远程探测/.test(line)) cls = "c-info";
  else if (/等待|跳过|尚未/.test(line)) cls = "c-warn";
  return `<span class="${cls}">${esc(line)}</span>`;
}

function clearConsole() {
  $("#console").innerHTML = `<span class="c-muted">等待运行…</span>`;
  $("#consoleTitle").textContent = "控制台";
}

function appendConsole(lines) {
  const box = $("#console");
  if (box.querySelector(".c-muted")) box.innerHTML = "";
  for (const line of lines) {
    box.insertAdjacentHTML("beforeend", `${consoleLine(line)}\n`);
  }
  box.scrollTop = box.scrollHeight;
}

async function runMode(mode, dryRun = false) {
  if (state.running) return;
  clearConsole();
  try {
    const payload = await api("/api/run", {
      method: "POST",
      body: JSON.stringify({ mode, dry_run: dryRun }),
    });
    $("#consoleTitle").textContent = `控制台 · ${mode}${dryRun ? "（试跑）" : ""}`;
    setRunning(true);
    attachStream(payload.job_id);
  } catch (error) {
    setRunning(false);
    toast(error.message, "err");
  }
}

function attachStream(jobId) {
  if (state.stream) state.stream.close();
  const source = new EventSource(`/api/jobs/${jobId}/stream`);
  state.stream = source;
  source.onmessage = (event) => {
    const payload = JSON.parse(event.data);
    if (payload.line !== undefined) appendConsole([payload.line]);
    if (payload.done) {
      source.close();
      state.stream = null;
      setRunning(false);
      appendConsole([
        `—— 任务结束：${payload.status}（exit ${payload.returncode ?? "-"}） ——`,
      ]);
      refresh();
    }
  };
  source.onerror = () => {
    source.close();
    state.stream = null;
    setRunning(false);
  };
}

async function sendCode() {
  const mobile = $("#addMobile").value.trim();
  if (!/^\d{11}$/.test(mobile)) {
    toast("请输入 11 位手机号", "err");
    return;
  }
  const button = $("#btnSendCode");
  button.disabled = true;
  button.textContent = "发送中…";
  try {
    const payload = await api("/api/login/send-code", {
      method: "POST",
      body: JSON.stringify({ mobile }),
    });
    $("#addHint").textContent = `验证码已发送，设备 ID：${payload.device_id}`;
    toast("验证码已发送");
    let left = 60;
    const timer = setInterval(() => {
      left -= 1;
      button.textContent = left > 0 ? `${left}s 后重发` : "重新发送";
      if (left <= 0) {
        clearInterval(timer);
        button.disabled = false;
      }
    }, 1000);
  } catch (error) {
    button.disabled = false;
    button.textContent = "发送验证码";
    toast(`发送失败：${error.message}`, "err");
  }
}

async function verifyLogin() {
  const mobile = $("#addMobile").value.trim();
  const code = $("#addCode").value.trim();
  if (!/^\d{11}$/.test(mobile) || !/^\d{4,6}$/.test(code)) {
    toast("手机号或验证码格式不对", "err");
    return;
  }
  const button = $("#btnVerify");
  button.disabled = true;
  button.textContent = "登录中…";
  try {
    await api("/api/login/verify", {
      method: "POST",
      body: JSON.stringify({
        mobile,
        code,
        label: $("#addLabel").value.trim(),
        province: $("#addProvince").value.trim(),
        city: $("#addCity").value.trim(),
        lat: $("#addLat").value.trim(),
        lng: $("#addLng").value.trim(),
        shop_mode: $("#addShopMode").value,
      }),
    });
    toast("账号已保存");
    closeModal("modalAdd");
    $("#addCode").value = "";
    await refresh();
  } catch (error) {
    toast(`登录失败：${error.message}`, "err");
  } finally {
    button.disabled = false;
    button.textContent = "登录并保存";
  }
}

async function importJson() {
  const text = $("#jsonInput").value.trim();
  if (!text) {
    toast("请粘贴账号 JSON", "err");
    return;
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    toast("JSON 格式错误", "err");
    return;
  }
  const items = Array.isArray(parsed) ? parsed : [parsed];
  try {
    for (const item of items) {
      await api("/api/accounts", { method: "POST", body: JSON.stringify(item) });
    }
    toast(`已导入 ${items.length} 个账号`);
    closeModal("modalAdd");
    await refresh();
  } catch (error) {
    toast(`导入失败：${error.message}`, "err");
  }
}

async function saveSettings() {
  const payload = {
    reserve_time: $("#setReserveTime").value,
    shop_mode: $("#setShopMode").value,
    product_ids: $("#setProducts").value,
    province: $("#setProvince").value,
    city: $("#setCity").value,
    lat: $("#setLat").value,
    lng: $("#setLng").value,
    proxy: $("#setProxy").value,
    enable_rewards: $("#setRewards").checked ? "true" : "false",
    enable_travel: $("#setTravel").checked ? "true" : "false",
    schedule_enabled: $("#setScheduleEnabled").checked,
    schedule_reserve: $("#setScheduleReserve").value,
    schedule_query: $("#setScheduleQuery").value,
  };
  const secrets = {
    sckey: $("#setSckey").value,
    pushplus: $("#setPushplus").value,
    telegram_token: $("#setTgToken").value,
    telegram_chat: $("#setTgChat").value,
    bark: $("#setBark").value,
    webhook: $("#setWebhook").value,
    amap_key: $("#setAmapKey").value,
  };
  for (const [key, value] of Object.entries(secrets)) {
    if (value.trim()) payload[key] = value.trim();
  }
  try {
    await api("/api/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    await api("/api/schedule", {
      method: "POST",
      body: JSON.stringify({
        enabled: payload.schedule_enabled,
        reserve: payload.schedule_reserve,
        query: payload.schedule_query,
      }),
    });
    const wanted = $("#setAutostart").checked;
    const current = Boolean(state.data?.schedule?.autostart);
    if (wanted !== current) {
      await api("/api/autostart", {
        method: "POST",
        body: JSON.stringify({ enabled: wanted }),
      });
    }
    toast("设置已保存");
    closeModal("modalSettings");
    await refresh();
  } catch (error) {
    toast(`保存失败：${error.message}`, "err");
  }
}

async function syncGithub() {
  const repo = $("#setRepo").value.trim();
  if (!repo.includes("/")) {
    toast("仓库格式应为 owner/repo", "err");
    return;
  }
  try {
    const payload = await api("/api/sync-github", {
      method: "POST",
      body: JSON.stringify({ repo }),
    });
    toast("已开始同步，请查看控制台");
    closeModal("modalSettings");
    clearConsole();
    $("#consoleTitle").textContent = "控制台 · 同步 GitHub";
    setRunning(true);
    attachStream(payload.job_id);
  } catch (error) {
    toast(`同步失败：${error.message}`, "err");
  }
}

function bind() {
  $("#btnRefresh").addEventListener("click", refresh);
  $("#btnAdd").addEventListener("click", () => openModal("modalAdd"));
  $("#btnSettings").addEventListener("click", () => {
    renderSettings(state.data?.settings);
    openModal("modalSettings");
  });
  $("#btnClear").addEventListener("click", clearConsole);

  $$("[data-close]").forEach((button) => {
    button.addEventListener("click", () => closeModal(button.dataset.close));
  });
  $$(".modal").forEach((modal) => {
    modal.addEventListener("click", (event) => {
      if (event.target === modal) modal.hidden = true;
    });
  });

  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".tab").forEach((item) => item.classList.toggle("active", item === tab));
      const sms = tab.dataset.tab === "sms";
      $("#paneSms").hidden = !sms;
      $("#paneJson").hidden = sms;
    });
  });

  $("#btnSendCode").addEventListener("click", sendCode);
  $("#btnLocateAdd").addEventListener("click", () =>
    autoLocate("add", $("#btnLocateAdd"), $("#locateHintAdd"))
  );
  $("#btnLocateSettings").addEventListener("click", () =>
    autoLocate("set", $("#btnLocateSettings"), $("#locateHintSettings"))
  );
  $("#btnPickAdd").addEventListener("click", () => pickOnAmap($("#locateHintAdd")));
  $("#btnPickSettings").addEventListener("click", () => pickOnAmap($("#locateHintSettings")));
  $("#btnGeocodeAdd").addEventListener("click", () => geocodeAddress("add"));
  $("#btnGeocodeSettings").addEventListener("click", () => geocodeAddress("set"));
  $("#btnVerify").addEventListener("click", verifyLogin);
  $("#btnImportJson").addEventListener("click", importJson);
  $("#btnSaveSettings").addEventListener("click", saveSettings);
  $("#btnSync").addEventListener("click", syncGithub);

  $("#modeGrid").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-mode]");
    if (!button) return;
    runMode(button.dataset.mode, button.dataset.dry === "1");
  });

  $("#accountList").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const account = (state.data?.accounts || []).find((item) => item.id === button.dataset.id);
    if (!account) return;
    if (button.dataset.act === "edit") {
      $$(".tab")[1].click();
      $("#jsonInput").value = JSON.stringify(
        {
          label: account.label,
          mobile: account.mobile,
          user_id: account.user_id,
          device_id: "",
          token: "",
          cookie: "",
          mt_version: account.mt_version,
          province: account.province,
          city: account.city,
          lat: account.lat,
          lng: account.lng,
          shop_id: account.shop_id,
          shop_mode: account.shop_mode,
          product_ids: account.product_ids,
        },
        null,
        2
      );
      toast("出于安全考虑，编辑时需重新填写 token/cookie/device_id", "err");
      openModal("modalAdd");
    } else if (button.dataset.act === "del") {
      if (!confirm(`确定删除 ${account.mobile_masked}？`)) return;
      try {
        await api(`/api/accounts/${encodeURIComponent(account.id)}`, { method: "DELETE" });
        toast("已删除");
        await refresh();
      } catch (error) {
        toast(`删除失败：${error.message}`, "err");
      }
    }
  });
}

function tickClock() {
  const now = new Date();
  $("#clock").textContent = now.toLocaleTimeString("zh-CN", { hour12: false });
}

bind();
tickClock();
setInterval(tickClock, 1000);
refresh();
setInterval(refresh, 30000);
