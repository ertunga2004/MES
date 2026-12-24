// Konveyör kiosku. Emir akışı ortak modülden gelir; bu dosya hat durumu, kutular, arıza ve vardiya sonudur.
import {ciz, el, istasyonKiosku, oku, renkAdlari} from "/static/kiosk-ortak.js";

const state = {
  moduleId: "",
  deviceId: "",
  snapshot: null,
  socket: null,
  busy: false,
  conveyorPending: false,
  drafts: {
    faultReasonText: "",
  },
};

const els = {
  operatorSelect: document.getElementById("operatorSelect"),
  connectionState: document.getElementById("connectionState"),
  lineStateText: document.getElementById("lineStateText"),
  conveyorToggleButton: document.getElementById("conveyorToggleButton"),
  conveyorStatus: document.getElementById("conveyorStatus"),
  maintenanceButton: document.getElementById("maintenanceButton"),
  queueState: document.getElementById("queueState"),
  queueWarning: document.getElementById("queueWarning"),
  boxCounts: document.getElementById("boxCounts"),
  boxList: document.getElementById("boxList"),
  lostButton: document.getElementById("lostButton"),
  metricOee: document.getElementById("metricOee"),
  metricAvailability: document.getElementById("metricAvailability"),
  metricPerformance: document.getElementById("metricPerformance"),
  metricQuality: document.getElementById("metricQuality"),
  maintenancePanel: document.getElementById("maintenancePanel"),
  maintenanceTitle: document.getElementById("maintenanceTitle"),
  maintenanceProgress: document.getElementById("maintenanceProgress"),
  maintenanceChecklist: document.getElementById("maintenanceChecklist"),
  maintenanceNote: document.getElementById("maintenanceNote"),
  systemStartButton: document.getElementById("systemStartButton"),
  secondaryShiftStopButton: document.getElementById("secondaryShiftStopButton"),
  faultStateText: document.getElementById("faultStateText"),
  helpButton: document.getElementById("helpButton"),
  faultClearButton: document.getElementById("faultClearButton"),
  helpStateText: document.getElementById("helpStateText"),
  faultSelect: document.getElementById("faultSelect"),
  faultReasonButton: document.getElementById("faultReasonButton"),
  faultReasonPreview: document.getElementById("faultReasonPreview"),
  faultStartButton: document.getElementById("faultStartButton"),
};

function deviceStorageKey(suffix) {
  return `mes_kiosk_${state.deviceId}_${suffix}`;
}

function checklistStorageKey(sessionId) {
  return `mes_kiosk_checklist_${sessionId}`;
}

function readStoredOperatorId() {
  return window.localStorage.getItem(deviceStorageKey("operator_id")) || "";
}

function writeStoredOperatorId(value) {
  window.localStorage.setItem(deviceStorageKey("operator_id"), value || "");
}

function readStoredStationId() {
  return window.localStorage.getItem(deviceStorageKey("station_id")) || "";
}

function writeStoredStationId(value) {
  window.localStorage.setItem(deviceStorageKey("station_id"), value || "");
}

function readStoredDeviceName() {
  return window.localStorage.getItem(deviceStorageKey("device_name")) || "";
}

function writeStoredDeviceName(value) {
  window.localStorage.setItem(deviceStorageKey("device_name"), value || "");
}

function setConnectionState(text) {
  els.connectionState.textContent = text;
}

function pct(value) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }
  return `${Number(value).toFixed(1)}%`;
}

function safeText(value, fallback = "-") {
  const text = String(value ?? "").trim();
  return text || fallback;
}

function cleanReasonText(value) {
  return String(value ?? "").trim();
}

function faultReasonText() {
  return cleanReasonText(state.drafts.faultReasonText);
}

function setFaultReasonText(value) {
  state.drafts.faultReasonText = cleanReasonText(value);
}

function promptReason(message, initialValue = "") {
  const result = window.prompt(message, initialValue);
  if (result === null) {
    return null;
  }
  return cleanReasonText(result);
}

function shortDateTime(value) {
  if (!value) {
    return "-";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "-";
  }
  return parsed.toLocaleString("tr-TR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function operationalLabel(status) {
  const map = {
    idle_ready: "Vardiya kapalı",
    opening_checklist: "Açılış kontrolü bekleniyor",
    shift_active_running: "Vardiya açık",
    manual_fault_active: "Arıza var",
    closing_checklist: "Vardiya sonu kontrolü bekleniyor",
  };
  return map[status] || "Veri bekleniyor";
}

function currentActorPayload() {
  const snapshot = state.snapshot || {};
  const device = snapshot.device || {};
  const selectedOperatorId = els.operatorSelect.value || readStoredOperatorId() || device.last_operator_id || "";
  const boundStationId = readStoredStationId() || device.bound_station_id || "";
  const deviceName = readStoredDeviceName() || device.device_name || state.deviceId;
  return {
    device_id: state.deviceId,
    device_name: deviceName,
    bound_station_id: boundStationId,
    operator_id: selectedOperatorId,
  };
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = typeof body === "object" && body !== null ? body.detail : body;
    const message = typeof detail === "string" ? detail : JSON.stringify(detail);
    const error = new Error(message);
    error.detail = detail;
    error.status = response.status;
    throw error;
  }
  return body;
}

async function resolveModuleId() {
  const url = new URL(window.location.href);
  const queryModuleId = (url.searchParams.get("module_id") || "").trim();
  if (queryModuleId) {
    return queryModuleId;
  }
  const modules = await fetchJson("/api/modules");
  if (!Array.isArray(modules) || modules.length === 0) {
    throw new Error("MODULE_NOT_FOUND");
  }
  return String(modules[0].module_id || "").trim();
}

async function loadBootstrap() {
  const bootstrap = await fetchJson(`/api/modules/${state.moduleId}/kiosk/bootstrap?device_id=${encodeURIComponent(state.deviceId)}`);
  state.snapshot = bootstrap;
  const device = bootstrap.device || {};
  if (!readStoredDeviceName()) {
    writeStoredDeviceName(device.device_name || state.deviceId);
  }
  if (!readStoredStationId() && device.bound_station_id) {
    writeStoredStationId(device.bound_station_id);
  }
  if (!readStoredOperatorId()) {
    const bootstrapOperatorId = (bootstrap.operator || {}).operator_id || device.last_operator_id || ((bootstrap.operators || [])[0] || {}).operator_id || "";
    if (bootstrapOperatorId) {
      writeStoredOperatorId(bootstrapOperatorId);
    }
  }
  render();
}

async function registerDevice() {
  await fetchJson(`/api/modules/${state.moduleId}/kiosk/register`, {
    method: "POST",
    body: JSON.stringify(currentActorPayload()),
  });
}

function getActiveChecklistSession() {
  const maintenance = (state.snapshot || {}).maintenance || {};
  const operationalState = (state.snapshot || {}).operational_state || "";
  if (operationalState === "opening_checklist") {
    return maintenance.opening_session || null;
  }
  if (operationalState === "closing_checklist") {
    return maintenance.closing_session || null;
  }
  return null;
}

function getChecklistLocalState(sessionId) {
  if (!sessionId) {
    return { steps: {}, note: "" };
  }
  try {
    return JSON.parse(window.sessionStorage.getItem(checklistStorageKey(sessionId)) || "{\"steps\":{},\"note\":\"\"}");
  } catch {
    return { steps: {}, note: "" };
  }
}

function setChecklistLocalState(sessionId, payload) {
  if (!sessionId) {
    return;
  }
  window.sessionStorage.setItem(checklistStorageKey(sessionId), JSON.stringify(payload));
}

function clearChecklistLocalState(sessionId) {
  if (!sessionId) {
    return;
  }
  window.sessionStorage.removeItem(checklistStorageKey(sessionId));
}

function mergedChecklist(session) {
  if (!session) {
    return { steps: [], note: "" };
  }
  const local = getChecklistLocalState(session.sessionId);
  const mergedSteps = (session.steps || []).map((step) => {
    const localEntry = local.steps[String(step.stepCode || "")] || {};
    return {
      ...step,
      completed: Boolean(localEntry.completed ?? step.completed),
    };
  });
  return {
    steps: mergedSteps,
    note: local.note || session.note || "",
  };
}

function checklistProgress(steps) {
  const total = steps.length;
  const done = steps.filter((step) => step.completed).length;
  const ready = steps.every((step) => !step.required || step.completed);
  return { total, done, ready };
}

function renderOperatorSelect() {
  const snapshot = state.snapshot || {};
  const operators = Array.isArray(snapshot.operators) ? snapshot.operators : [];
  const currentValue = readStoredOperatorId() || (snapshot.operator || {}).operator_id || (snapshot.device || {}).last_operator_id || "";
  els.operatorSelect.innerHTML = "";
  for (const operator of operators) {
    const option = document.createElement("option");
    option.value = String(operator.operator_id || "");
    option.textContent = `${safeText(operator.operator_code, "-")} - ${safeText(operator.operator_name, "-")}`;
    if (option.value === currentValue) {
      option.selected = true;
    }
    els.operatorSelect.appendChild(option);
  }
  if (!els.operatorSelect.value && operators.length > 0) {
    els.operatorSelect.value = String(operators[0].operator_id || "");
    writeStoredOperatorId(els.operatorSelect.value);
  }
}

function renderFaultOptions() {
  const snapshot = state.snapshot || {};
  const options = Array.isArray(snapshot.fault_options) ? snapshot.fault_options : [];
  const currentValue = els.faultSelect.value;
  els.faultSelect.innerHTML = "";
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Sebep seç";
  els.faultSelect.appendChild(placeholder);
  for (const row of options) {
    const option = document.createElement("option");
    option.value = String(row.fault_type_code || row.fault_type_id || "");
    option.textContent = safeText(row.fault_reason_tr || row.fault_type_code, "Arıza");
    if (option.value === currentValue) {
      option.selected = true;
    }
    els.faultSelect.appendChild(option);
  }
}

function renderLineStatus() {
  const snapshot = state.snapshot || {};
  const lineStatus = snapshot.line_status || {};
  const kpis = lineStatus.kpis || {};
  const conveyor = lineStatus.conveyor || {};
  els.lineStateText.textContent = snapshot.operational_state === "shift_active_running"
    ? (!conveyor.online ? "Konveyör bağlı değil" : conveyor.mode === "auto" ? "Konveyör çalışıyor" : "Konveyör durdu")
    : operationalLabel(snapshot.operational_state);
  els.metricOee.textContent = pct(kpis.oee);
  els.metricAvailability.textContent = pct(kpis.availability);
  els.metricPerformance.textContent = pct(kpis.performance);
  els.metricQuality.textContent = pct(kpis.quality);
}

function renderControls() {
  const snapshot = state.snapshot || {};
  const conveyor = (snapshot.line_status || {}).conveyor || {};
  const running = snapshot.operational_state === "shift_active_running";
  // Durum bilinmiyorsa düğme durdurmada kalır: operatör her zaman durdurabilir, başlatmak için Sistem Start vardır.
  state.toggle = conveyor.online && conveyor.mode === "manual" ? "start" : "stop";
  els.conveyorToggleButton.textContent = state.toggle === "start" ? "Konveyörü başlat" : "Konveyörü durdur";
  const startAllowed = Boolean((snapshot.system_start || {}).enabled);
  els.conveyorToggleButton.disabled = state.conveyorPending || !state.moduleId || (state.toggle === "start" && !startAllowed);
  els.systemStartButton.disabled = state.busy || state.conveyorPending || !startAllowed;
  els.secondaryShiftStopButton.disabled = state.busy || !running;

  const maintenanceSession = getActiveChecklistSession();
  if (!maintenanceSession) {
    els.maintenancePanel.classList.add("hidden");
    els.maintenanceChecklist.innerHTML = "";
    els.maintenanceNote.value = "";
    return;
  }

  const merged = mergedChecklist(maintenanceSession);
  const progress = checklistProgress(merged.steps);
  els.maintenanceButton.disabled = state.busy || progress.total === 0 || !progress.ready;
  els.maintenanceButton.textContent = maintenanceSession.phase === "closing" ? "Kontrolleri tamamla ve vardiyayı kapat" : "Kontrolleri tamamla";
  els.maintenancePanel.classList.remove("hidden");
  els.maintenanceTitle.textContent = maintenanceSession.phase === "closing" ? "Vardiya sonu kontrolü" : "Açılış kontrolü";
  els.maintenanceProgress.textContent = `${progress.done} / ${progress.total}`;
  els.maintenanceNote.value = merged.note;
  els.maintenanceChecklist.innerHTML = "";
  for (const step of merged.steps) {
    const wrapper = document.createElement("label");
    wrapper.className = "checklist-item";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = Boolean(step.completed);
    checkbox.dataset.stepCode = String(step.stepCode || "");
    checkbox.addEventListener("change", handleChecklistChange);
    const text = document.createElement("span");
    text.textContent = step.required ? `${safeText(step.stepLabel)} *` : safeText(step.stepLabel);
    wrapper.appendChild(checkbox);
    wrapper.appendChild(text);
    els.maintenanceChecklist.appendChild(wrapper);
  }
}

function renderFaultPanel() {
  const snapshot = state.snapshot || {};
  const activeFault = snapshot.active_fault || null;
  const helpRequest = snapshot.help_request || null;
  if (activeFault) {
    els.faultStateText.textContent = `${safeText(activeFault.reason, "Arıza")} / ${shortDateTime(activeFault.startedAt)}`;
  } else {
    els.faultStateText.textContent = "Aktif arıza yok";
  }
  if (helpRequest) {
    els.helpStateText.textContent = helpRequest.status === "acknowledged" ? "Teknisyen çağrıyı aldı" : `Teknisyen çağrıldı (${helpRequest.repeatCount || 1})`;
  } else {
    els.helpStateText.textContent = "Teknisyen çağrısı yok";
  }
  els.faultReasonPreview.textContent = faultReasonText() || "Yazılı sebep yok";
  els.faultReasonButton.textContent = faultReasonText() ? "Sebebi düzenle" : "Sebep yaz";
  const helpEnabled = ["shift_active_running", "manual_fault_active"].includes(snapshot.operational_state);
  els.helpButton.disabled = state.busy || !helpEnabled;
  els.faultReasonButton.disabled = state.busy || Boolean(activeFault);
  els.faultStartButton.disabled = state.busy || Boolean(activeFault);
  els.faultClearButton.disabled = state.busy || !Boolean(activeFault);
}

function render() {
  renderOperatorSelect();
  renderFaultOptions();
  renderLineStatus();
  renderControls();
  renderFaultPanel();
}

function handleChecklistChange() {
  const session = getActiveChecklistSession();
  if (!session) {
    return;
  }
  const steps = {};
  els.maintenanceChecklist.querySelectorAll("input[type='checkbox']").forEach((checkbox) => {
    steps[String(checkbox.dataset.stepCode || "")] = { completed: checkbox.checked };
  });
  setChecklistLocalState(session.sessionId, {
    steps,
    note: els.maintenanceNote.value || "",
  });
  renderControls();
}

els.maintenanceNote.addEventListener("input", () => {
  const session = getActiveChecklistSession();
  if (!session) {
    return;
  }
  const local = getChecklistLocalState(session.sessionId);
  setChecklistLocalState(session.sessionId, {
    ...local,
    note: els.maintenanceNote.value || "",
  });
});

async function performAction(callback) {
  if (state.busy) {
    return;
  }
  state.busy = true;
  render();
  try {
    await callback();
  } catch (error) {
    window.alert(String(error.message || error));
  } finally {
    state.busy = false;
    render();
  }
}

async function handleMaintenanceComplete() {
  const session = getActiveChecklistSession();
  if (!session) return;
  await performAction(async () => {
    const merged = mergedChecklist(session);
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/maintenance/complete`, {
      method: "POST",
      body: JSON.stringify({
        ...currentActorPayload(),
        phase: session.phase,
        completed_steps: merged.steps.filter(step => step.completed).map(step => ({step_code: step.stepCode, completed: true})),
        note: merged.note || "",
      }),
    });
    clearChecklistLocalState(session.sessionId);
    await loadBootstrap();
  });
}

const komutHatalari = {
  409: "Bu kipte komut yayını kapalı.",
  503: "MQTT bağlantısı komutu iletemedi.",
};

async function handleSystemStart() {
  if (state.conveyorPending) return;
  state.conveyorPending = true;
  renderControls();
  try {
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/system/start`, {
      method: "POST",
      body: JSON.stringify(currentActorPayload()),
    });
    els.conveyorStatus.textContent = "Başlatma komutu gönderildi.";
  } catch (error) {
    els.conveyorStatus.textContent = komutHatalari[error.status] || "Başlatma komutunun sonucu alınamadı.";
  } finally {
    state.conveyorPending = false;
    renderControls();
  }
}

async function handleConveyorStop() {
  if (state.conveyorPending || !state.moduleId) return;
  state.conveyorPending = true;
  renderControls();
  const status = els.conveyorStatus;
  const base = `/api/modules/${encodeURIComponent(state.moduleId)}`;
  const readDashboard = () => fetchJson(`${base}/dashboard`, {
    cache: "no-store",
    signal: AbortSignal.timeout(2500),
  });

  try {
    status.textContent = "Durdurma isteği gönderiliyor…";
    const command = fetchJson(`${base}/commands`, {
      method: "POST",
      body: JSON.stringify({kind: "preset", value: "stop"}),
      signal: AbortSignal.timeout(4000),
    });
    const [, before] = await Promise.all([command, readDashboard().catch(() => null)]);
    const baseline = Date.parse(before?.timestamps?.snapshot_at);
    if (!Number.isFinite(baseline)) {
      status.textContent = "Duruş cihazdan teyit edilemedi.";
      return;
    }

    status.textContent = "Cihazdan duruş teyidi bekleniyor…";
    const deadline = performance.now() + 10000;
    while (performance.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 500));
      const snapshot = await readDashboard().catch(() => null);
      const device = snapshot?.system_status;
      const reportedAt = Date.parse(snapshot?.timestamps?.last_status_at);
      if (snapshot?.connection?.mqtt?.connected === true &&
          snapshot.connection.mega_heartbeat?.state === "online" &&
          reportedAt > baseline &&
          device?.conveyor_state === "stop" && device.mode === "manual" &&
          (device.system_state === "stopped" || device.stop_request === true)) {
        const time = new Date(reportedAt).toLocaleTimeString("tr-TR");
        status.textContent = `${time} · Cihaz duruşu teyit etti.`;
        return;
      }
    }
    status.textContent = "Duruş cihazdan teyit edilemedi.";
  } catch (error) {
    status.textContent = komutHatalari[error.status] ||
      "Durdurma isteğinin sonucu alınamadı. Cihaz duruşu teyit edilmedi.";
  } finally {
    state.conveyorPending = false;
    renderControls();
  }
}

async function handleShiftStop() {
  if (els.boxList.querySelector('[data-karar="true"]') &&
      !window.confirm("Karar bekleyen kutu var. Vardiya şimdi biterse bu kutular OEE’ye yazılmaz. Devam edilsin mi?")) return;
  await performAction(async () => {
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/shift/stop`, {
      method: "POST",
      body: JSON.stringify(currentActorPayload()),
    });
    await loadBootstrap();
  });
}

async function handleHelpRequest() {
  await performAction(async () => {
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/help/request`, {
      method: "POST",
      body: JSON.stringify(currentActorPayload()),
    });
    await loadBootstrap();
  });
}

function handleFaultReasonEdit() {
  const reason = promptReason("Arıza sebebini yazın.", faultReasonText());
  if (reason === null) {
    return;
  }
  setFaultReasonText(reason);
  renderFaultPanel();
}

async function handleFaultStart() {
  await performAction(async () => {
    let reasonText = faultReasonText();
    if (!els.faultSelect.value && !reasonText) {
      const prompted = promptReason("Hazır sebep seçilmedi. Arıza sebebini yazın.", "");
      if (prompted === null || !prompted) {
        return;
      }
      setFaultReasonText(prompted);
      reasonText = prompted;
    }
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/fault/start`, {
      method: "POST",
      body: JSON.stringify({
        ...currentActorPayload(),
        reason_code: els.faultSelect.value || "",
        reason_text: reasonText,
      }),
    });
    setFaultReasonText("");
    await loadBootstrap();
  });
}

async function handleFaultClear() {
  await performAction(async () => {
    await fetchJson(`/api/modules/${state.moduleId}/kiosk/fault/clear`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    await loadBootstrap();
  });
}

async function handleOperatorChange() {
  writeStoredOperatorId(els.operatorSelect.value || "");
  await performAction(async () => {
    await registerDevice();
    await loadBootstrap();
  });
}

function connectSocket() {
  if (state.socket) {
    state.socket.close();
  }
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  state.socket = new WebSocket(`${protocol}://${window.location.host}/ws/modules/${encodeURIComponent(state.moduleId)}/kiosk/${encodeURIComponent(state.deviceId)}`);
  state.socket.addEventListener("open", () => {
    setConnectionState("Canlı");
  });
  state.socket.addEventListener("close", () => {
    setConnectionState("Bağlantı koptu");
    window.setTimeout(connectSocket, 2000);
  });
  state.socket.addEventListener("message", (event) => {
    const payload = JSON.parse(event.data);
    if (payload.type !== "kiosk_snapshot") {
      return;
    }
    state.snapshot = payload.data || null;
    render();
  });
}

async function init() {
  const parts = window.location.pathname.split("/").filter(Boolean);
  state.deviceId = decodeURIComponent(parts[parts.length - 1] || "");
  if (!state.deviceId) {
    window.alert("DEVICE_ID_REQUIRED");
    return;
  }
  try {
    setConnectionState("Hazırlanıyor");
    state.moduleId = await resolveModuleId();
    await loadBootstrap();
    await registerDevice();
    await loadBootstrap();
    connectSocket();
    renderControls();
  } catch (error) {
    setConnectionState("Hata");
    window.alert(String(error.message || error));
  }
}

els.maintenanceButton.addEventListener("click", handleMaintenanceComplete);
els.systemStartButton.addEventListener("click", handleSystemStart);
els.conveyorToggleButton.addEventListener("click", () => state.toggle === "start" ? handleSystemStart() : handleConveyorStop());
els.secondaryShiftStopButton.addEventListener("click", handleShiftStop);
els.helpButton.addEventListener("click", handleHelpRequest);
els.faultReasonButton.addEventListener("click", handleFaultReasonEdit);
els.faultClearButton.addEventListener("click", handleFaultClear);
els.faultStartButton.addEventListener("click", handleFaultStart);
els.operatorSelect.addEventListener("change", handleOperatorChange);

window.addEventListener("load", init);

// --- İş emri ve kutular ---------------------------------------------------------------------

const kutuDurumlari = {
  bekliyor: "Banda konmadı", bantta: "Bantta", saglam: "Sağlam", rework: "Rework", hurda: "Hurda",
  belirsiz: "Belirsiz", rework_bekleniyor: "Yeniden banda konacak", uyusmazlik: "Renk uyuşmuyor", bag_koptu: "Eşleşme koptu",
};
const kararlar = {saglam: "Sağlam", rework: "Rework", hurda: "Hurda"};

function kararAcik(kutu, karar) {
  if (kutu.durum === "bantta" || kutu.durum === "bekliyor") return karar === "hurda" && kutu.durum === "bantta";
  if (["belirsiz", "rework_bekleniyor"].includes(kutu.durum) && karar === "saglam") return false;
  return !(kutu.durum === "rework_bekleniyor" && karar === "rework");
}

function kutulariCiz(kalite) {
  els.queueState.textContent = `Kuyruk ${kalite.kuyruk} / ${kalite.kuyruk_siniri}`;
  const uyari = kalite.kuyruk_dolu ? "Kuyruk dolu. Kol bir kutu alana kadar banda yeni kutu koymayın."
    : kalite.fazla ? `${kalite.fazla} fazla kutu geçti. Bu kutular emre yazılmadı.` : "";
  els.queueWarning.textContent = uyari;
  els.queueWarning.hidden = !uyari;

  const belirsiz = kalite.kutular.filter(k => k.durum === "belirsiz" || k.durum === "rework_bekleniyor").length;
  ciz(els.boxCounts, [kalite.order_id, kalite.saglam, kalite.rework, kalite.hurda, belirsiz, kalite.renk], () =>
    [[renkAdlari[kalite.renk] || "Sağlam", kalite.saglam, kalite.renk], ["Belirsiz", belirsiz, "belirsiz"],
      ["Rework", kalite.rework, "rework"], ["Hurda", kalite.hurda, "hurda"]].map(([ad, adet, renk]) => {
      const kutu = el("div", {}, el("strong", {metin: adet}), el("span", {metin: ad}));
      kutu.dataset.renk = renk;
      return kutu;
    }));

  ciz(els.boxList, kalite.order_id ? kalite.kutular : null, () => kalite.kutular.length
    ? kalite.kutular.map(kutu => {
      const dugmeler = Object.entries(kararlar).map(([karar, ad]) => {
        const dugme = el("button", {type: "button", metin: ad, disabled: !kararAcik(kutu, karar)});
        dugme.setAttribute("aria-pressed", String(kutu.durum === karar));
        dugme.addEventListener("click", () => {
          if (kutu.durum !== karar) kiosk.gonder("/api/v2/kalite/karar", {order_id: kalite.order_id, box_id: kutu.box_id, karar});
        });
        return dugme;
      });
      const satir = el("li", {},
        el("div", {}, el("strong", {metin: kutu.box_id.split("-").pop()}),
          el("span", {metin: kutuDurumlari[kutu.durum] || kutu.durum}),
          kutu.okunan ? el("span", {sinif: "istasyon-ikincil", metin: "Okunan: " + (renkAdlari[kutu.okunan] || kutu.okunan)}) : ""),
        el("div", {sinif: "kutu-kararlari"}, ...dugmeler));
      satir.dataset.durum = kutu.durum;
      satir.dataset.karar = String(kutu.karar_gerekli);
      return satir;
    })
    : el("li", {sinif: "istasyon-ikincil", metin: "İş emri başlayınca kutular burada görünür."}));
  els.lostButton.hidden = !kalite.kutular.some(k => ["bekliyor", "bantta", "rework_bekleniyor"].includes(k.durum));
  els.lostButton.dataset.emir = kalite.order_id;
}

const kiosk = istasyonKiosku({
  istasyon: "konveyor",
  kap: document.getElementById("ortak"),
  operator: () => els.operatorSelect.value,
  async yukle() {
    const kalite = await oku("/api/v2/kalite");
    kutulariCiz(kalite);
    return kalite;
  },
  ana({ozel}) {
    if (ozel.bitir_acik) return {bitir: true, onay: ozel.hurda ? `${ozel.hurda} kutu hurda sayılacak. İş bitirilsin mi?` : ""};
    if (ozel.kutular.some(k => k.karar_gerekli)) return {etiket: "Karar bekleyen kutu var"};
    return {etiket: "Kutular bekleniyor: " + (ozel.hedef - ozel.bekleyen) + " / " + ozel.hedef};
  },
});

els.lostButton.addEventListener("click", () => {
  if (window.confirm("Bant boş mu? Gelmeyen kutular hurda sayılacak.")) {
    kiosk.gonder("/api/v2/kalite/kayip", {order_id: els.lostButton.dataset.emir});
  }
});
