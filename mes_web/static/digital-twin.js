import { analyze, liveKpis, physicalLog, WINDOW_MS } from "./digital-twin/analytics.mjs?v=1";
import { createAnalysisView, elapsedLabel } from "./digital-twin/analysis-view.mjs?v=1";

const scenarioLabels = {
  normal_run: "Normal",
  planned_pause: "Planlı Duruş",
  recovery: "Toparlanma",
  temperature_warning: "Sıcaklık Uyarısı",
  restart: "Yeniden Başlatma",
};

const panel = document.getElementById("tab-digital-twin");
const response = await fetch(new URL("./digital-twin/test-telemetry.json", import.meta.url));
if (!response.ok) {
  throw new Error(`Sample telemetry request returned ${response.status}`);
}

const { sourceBasis, scenarios, samples } = await response.json();
const normalRun = scenarios.find((scenario) => scenario.id === "normal_run");
const number = new Intl.NumberFormat("tr-TR");
const percent = new Intl.NumberFormat("tr-TR", { style: "percent" });
const metrics = panel.querySelectorAll("[data-twin-value]");
const telemetryStatus = panel.querySelector("[data-twin-status]");
const selector = panel.querySelector("#digital-twin-scenario");
const source = panel.querySelector("#digital-twin-source");
const giyotinStatus = panel.querySelector("[data-twin-giyotin-status]");
const liveRequested = new URLSearchParams(location.search).get("twin") === "live"
  && source.querySelector('option[value="live"]:enabled') !== null;
source.value = document.body.dataset.mesSource === "anylogic" ? "anylogic" : liveRequested ? "live" : "demo";
const lineLabel = panel.querySelector("[data-twin-line]");
const initialScenario = normalRun ?? scenarios[0];
const updateAnalysis = createAnalysisView(panel);
let dashboard, live, model;
let previousSource = "demo";
let anyLogicPacket;
let giyotinState = "unknown";
let stationView = null;
const sampleStride = 2000;
const MAX_LIVE_RELEASE_IDS = 512;

lineLabel.textContent = source.value === "anylogic" ? "AnyLogic konveyör modeli" : sourceBasis.line;
selector.replaceChildren(...scenarios.map(({ id }) => new Option(scenarioLabels[id] ?? id, id)));
selector.value = initialScenario.id;

let displayedSample;
function showSample(sample) {
  if (sample === displayedSample) return;
  displayedSample = sample;
  telemetryStatus.textContent = sample?.running ? "Örnek hatta üretim sürüyor" : "Örnek hat duruyor";

  for (const metric of metrics) {
    const field = metric.dataset.twinValue;
    const value = sample?.[field];
    if (!Number.isFinite(value)) {
      metric.textContent = "—";
    } else if (field === "fillLevel") {
      metric.textContent = percent.format(value / 100);
    } else {
      metric.textContent = number.format(value) + (field === "temperature" ? " °C" : "");
    }
  }
}

export function acceptDashboardSnapshot(snapshot) {
  dashboard = snapshot;
  if (source.value === "live") model?.setCuttingTapeColor(snapshot?.cuttingTapeColor);
  if (source.value === "live" && !panel.classList.contains("hidden")) updateLive();
}

export function setAnyLogicMode(active) {
  if (active === (source.value === "anylogic")) return;
  if (active) {
    previousSource = source.value;
    source.value = "anylogic";
  } else {
    source.value = previousSource;
    anyLogicPacket = undefined;
  }
  source.dispatchEvent(new Event("change"));
}

export function acceptAnyLogicFrame(packet) {
  if (source.value !== "anylogic") return;
  anyLogicPacket = packet;
  let cutting;
  let waiting;
  if (!packet.detail || packet.engineConnected) {
    if (packet.state === "running" || packet.state === "paused") {
      cutting = packet.frame?.giyotin?.active;
      if (packet.frame && typeof cutting !== "boolean") {
        waiting = "Bu AnyLogic modeli kesim durumu göndermiyor. Güncel modeli açın.";
      }
    } else if (packet.state === "completed" || packet.state === "stopped") {
      cutting = false;
    }
  }
  setGiyotinStatus(cutting, waiting);
  model?.applyAnyLogic(packet);
}

const modelColors = { kirmizi: "red", mavi: "blue", sari: "yellow", red: "red", blue: "blue", yellow: "yellow" };
const tapeColors = {
  red: [0.9, 0.22, 0.2],
  blue: [0.12, 0.53, 0.9],
  yellow: [0.99, 0.82, 0.21],
  green: [0.16, 0.62, 0.32],
  unknown: [0.54, 0.58, 0.62],
};

function mapModelPoint([x, y, z], { start, end }) {
  const scale = 9.6 / (end[0] - start[0]);
  return [5.55 - (x - start[0]) * scale, 1.47 + (z - start[2]) * scale, (y - start[1]) * scale];
}

function setGiyotinStatus(active, waiting = source.value === "anylogic" ? "Kesim verisi bekleniyor" : "Cihaz verisi yok") {
  const state = active === true ? "active" : active === false ? "idle" : "unknown";
  const label = { active: "Çevrim sürüyor", idle: "Kesim yok", unknown: waiting }[state];
  if (giyotinStatus.dataset.state === state && giyotinStatus.textContent === label) return;
  giyotinState = state;
  giyotinStatus.dataset.state = state;
  giyotinStatus.textContent = label;
  model?.setGiyotinLights(state);
}

export function acceptGiyotinCycle(active) { if (source.value === "live") setGiyotinStatus(active); }

export function acceptStationView(view) {
  stationView = view;
  if (source.value === "live") model?.applyStationView(view);
}

function keepRecentReleasedIds(released) {
  if (released.size > MAX_LIVE_RELEASE_IDS) released.delete(released.values().next().value);
}

function updateLive() {
  const stamp = Date.parse(dashboard?.timestamps?.snapshot_at);
  // Dashboard messages are sent on changes. The socket clears the snapshot on close.
  const connected = dashboard?.connection?.mqtt?.connected === true;
  if (Number.isFinite(stamp) && connected && live.lastStamp !== stamp) {
    const reconnected = live.connected === false && live.lastStamp != null;
    if (reconnected) live.events.push({at:live.lastStamp, kind:"gap"});
    const since = Math.max(live.start, Date.parse(dashboard.connection.mqtt.last_online_at) || 0, stamp - WINDOW_MS);
    const logs = [...(dashboard.recent_logs ?? [])].reverse();
    const additions = [];
    for (const log of logs) {
      const logAt = Date.parse(log.received_at);
      if (!log.id || live.seen.has(log.id) || !Number.isFinite(logAt) || logAt < since || logAt > stamp) continue;
      live.seen.set(log.id, logAt);
      for (const event of physicalLog(log)) {
        if (event.kind !== "energy") additions.push(event);
        else if (!live.meter || event.at >= live.meter.at) live.meter = event;
      }
    }
    live.events.push(...additions);
    live.events = live.events.filter(event => event.at >= stamp - WINDOW_MS - 15000).sort((a,b) => a.at - b.at);
    model?.applyLive(additions, stamp - live.start);
    for (const [id, at] of live.seen) if (at < stamp - WINDOW_MS) live.seen.delete(id);
    live.kpis = liveKpis(dashboard);
    const values = { at:stamp, ...live.kpis };
    for (const event of additions) {
      if (event.kind === "queue") {
        live.released.delete(event.id);
      } else if (event.kind === "released" && !live.released.has(event.id)) {
        live.released.add(event.id);
        keepRecentReleasedIds(live.released);
        live.releasedCount++;
      }
    }
    if (Number.isFinite(live.kpis.oee)) values.count = dashboard.oee.production?.total;
    else if (live.releasedCount) values.count = live.releasedCount;
    if (stamp - (live.history.at(-1)?.at ?? -Infinity) < sampleStride) live.history.pop();
    live.history.push(values);
    live.history = live.history.filter(row => row.at >= stamp - WINDOW_MS);
    live.lastStamp = stamp;
  }
  live.connected = Boolean(connected);
  const end = live.lastStamp ?? live.start;
  const start = Math.max(live.start, end - WINDOW_MS);
  const data = analyze(live.events, start, end);
  const megaOnline = dashboard?.connection?.mega_status?.state === "online";
  const beltStatus = dashboard?.system_status?.conveyor_state;
  telemetryStatus.textContent = connected ? megaOnline ? `Mega bağlı · ${beltStatus === "run" ? "Konveyör çalışıyor" : beltStatus === "stop" ? "Konveyör duruyor" : "Bant durumu bekleniyor"}`
    : "Broker bağlı · Mega’dan güncel durum bekleniyor" : "Fiziksel hat bağlantısı bekleniyor";
  for (const metric of metrics) {
    const value = dashboard?.counts?.total;
    metric.textContent = connected && megaOnline && metric.dataset.twinValue === "count" && Number.isFinite(value)
      ? number.format(value) : "—";
  }
  updateAnalysis({...data, ...live.kpis, energyKwh:live.meter?.value}, live.history, {
    demo:false, start, end, stale:!connected || !megaOnline, energyAt:live.meter?.at,
    source:connected ? "MES telemetrisi · vardiya OEE’si, ekipman olayları ve varsa enerji sayacı"
      : "Fiziksel hat için MES’in MQTT üzerinden cihaz verisi alması gerekiyor.",
  });
}

async function mountModel() {
  const canvas = panel.querySelector("#digital-twin-canvas");
  const diagram = panel.querySelector("[data-twin-diagram]");
  const sceneStatus = panel.querySelector("[data-twin-scene-status]");
  const {
    Engine, PointerEventTypes, createFactory, FactoryController, Replay, createTelemetryScenario, demoGiyotinStroke,
  } = await import("./digital-twin/engine/model.js?v=3");
  const recording = createTelemetryScenario({ samples });

  let engine;
  let factory;
  try {
    canvas.hidden = false;
    engine = new Engine(canvas, true, { stencil: true });
    factory = createFactory(engine, canvas);
  } catch (error) {
    engine?.dispose();
    canvas.hidden = true;
    throw error;
  }

  const controller = new FactoryController(factory);
  controller.pauses = recording.pauses;
  controller.conveyorPauses = recording.conveyorPauses;
  const replay = new Replay(recording.events, controller);
  const playback = panel.querySelector(".digital-twin-playback");
  const play = panel.querySelector("[data-twin-play]");
  const pause = panel.querySelector("[data-twin-pause]");
  const restart = panel.querySelector("[data-twin-restart]");
  const timeline = panel.querySelector("#digital-twin-timeline");
  const speed = panel.querySelector("#digital-twin-speed");
  const playbackStatus = panel.querySelector("[data-twin-playback-status]");
  const time = panel.querySelector("[data-twin-time]");
  const views = panel.querySelector(".digital-twin-views");
  const viewButtons = views.querySelectorAll("[data-twin-view]");
  const pose = panel.querySelector("[data-twin-pose]");
  const poseNote = pose.querySelector("[data-twin-pose-note]");
  const cameraHint = "Sürükle: döndür · sağ tuş: kaydır · tekerlek: yakınlaş";
  let rangeStart;
  let rangeEnd;
  let scenario;
  let history = [];
  let lastAnalysisAt = -Infinity;
  let livePosition = 0;
  let simulationRun, simulationSeq;
  let simulationDisconnected = false;
  let rendering = false;
  let firstView = true;

  function setPlayback(playing, status) {
    replay.playing = playing;
    play.disabled = playing;
    pause.disabled = !playing;
    playbackStatus.textContent = status;
  }

  function updateTime() {
    const next = `${elapsedLabel(replay.position - rangeStart)} / ${elapsedLabel(rangeEnd - rangeStart)}`;
    if (time.textContent !== next) time.textContent = next;
    timeline.value = Math.round(replay.position - rangeStart);
  }

  function drawDemo(force = false) {
    const at = replay.position;
    if (!force && performance.now() - lastAnalysisAt < 140) return;
    lastAnalysisAt = performance.now();
    const planned = scenario.id === "planned_pause";
    const options = {demo:true, planned, idealCycleMs:8000};
    const values = analyze(controller.events, rangeStart, at, options);
    for (let sample = (history.at(-1)?.at ?? rangeStart - sampleStride) + sampleStride; sample <= at; sample += sampleStride) {
      history.push({at:sample, ...analyze(controller.events, rangeStart, sample, options)});
    }
    const points = history.at(-1)?.at === at ? history : [...history, {at, ...values}];
    updateAnalysis(values, points, {
      demo:true, start:rangeStart, end:at, planned,
      source:"Örnek simülasyon · her 8. ürün ilk geçişte başarısız kabul edilir. Enerji, ekipman durumuna bağlı tahmindir.",
    });
  }

  function drawDemoGiyotin() {
    const stroke = demoGiyotinStroke(replay.position, rangeStart, rangeEnd, recording.pauses);
    factory.setDemoGiyotinStroke(stroke);
    setGiyotinStatus(stroke !== null);
  }

  function seek(position, status) {
    poseNote.textContent = "";
    setPlayback(false, status);
    replay.seek(position);
    drawDemoGiyotin();
    displayedSample = undefined;
    showSample(controller.lineSample);
    updateTime();
    history = [];
    drawDemo(true);
  }

  function selectScenario(next) {
    scenario = next;
    rangeStart = Date.parse(samples[scenario.from].timestamp) - replay.start;
    rangeEnd = Date.parse(samples[scenario.to].timestamp) - replay.start;
    timeline.max = rangeEnd - rangeStart;
    controller.pauses = recording.pauses;
    controller.conveyorPauses = recording.conveyorPauses;
    seek(rangeStart, "Hazır");
  }

  function draw() {
    if (replay.playing) {
      const delta = Math.min(engine.getDeltaTime(), 100) * Number(speed.value);
      const step = Math.min(delta, rangeEnd - replay.position);
      replay.advance(step);
      controller.update(replay.position, step / 1000);
      drawDemoGiyotin();
      showSample(controller.lineSample);
      updateTime();
      const finished = replay.position >= rangeEnd;
      if (finished) setPlayback(false, "Senaryo tamamlandı");
      drawDemo(finished);
    } else if (source.value === "live") {
      controller.update(livePosition, engine.getDeltaTime() / 1000);
    }
    factory.scene.render();
  }

  function syncRendering() {
    const visible = !document.hidden && canvas.clientWidth > 0 && canvas.clientHeight > 0;
    if (visible) engine.resize();
    if (visible === rendering) return;
    rendering = visible;
    if (visible) {
      if (firstView) {
        factory.view("overview");
        firstView = false;
      }
      engine.runRenderLoop(draw);
      if (source.value === "demo") drawDemo(true);
    } else {
      engine.stopRenderLoop(draw);
      if (replay.playing) setPlayback(false, "Duraklatıldı");
    }
  }

  const selected = () => scenarios.find(({ id }) => id === selector.value) ?? initialScenario;
  selector.addEventListener("change", () => selectScenario(selected()));
  play.addEventListener("click", () => {
    if (replay.position >= rangeEnd) selectScenario(selected());
    poseNote.textContent = "";
    setPlayback(true, "Oynatılıyor");
  });
  pause.addEventListener("click", () => { setPlayback(false, "Duraklatıldı"); drawDemo(true); });
  restart.addEventListener("click", () => seek(rangeStart, "Hazır"));
  timeline.addEventListener("input", () => seek(rangeStart + Number(timeline.value), "Duraklatıldı"));
  pose.querySelector('form').addEventListener('submit', event => {
    event.preventDefault();
    if (source.value !== 'demo') return;
    const values = [...new FormData(event.currentTarget).values()].map(Number);
    if (values.length !== 4 || values.some(value => !Number.isInteger(value) || value < 0 || value > 180)) return;
    const [base, shoulder, elbow] = values.map(value => (value - 90) * Math.PI / 180);
    setPlayback(false, 'Robot poz simülasyonu');
    factory.base.rotation.y = base;
    factory.shoulder.rotation.z = shoulder;
    factory.elbow.rotation.z = elbow;
    const opening = .04 + .12 * values[3] / 180;
    factory.fingers.forEach((finger, index) => { finger.position.z = index ? opening : -opening; });
    views.querySelector('[data-twin-view="robot"]').click();
    poseNote.textContent = values.map((value, index) => `S${index + 1} ${value}°`).join(' · ');
  });

  for (const button of viewButtons) {
    button.addEventListener("click", () => {
      factory.view(button.dataset.twinView);
      for (const view of viewButtons) view.setAttribute("aria-pressed", String(view === button));
      sceneStatus.textContent = cameraHint;
    });
  }
  factory.scene.onPointerObservable.add(({ type, pickInfo }) => {
    if (type === PointerEventTypes.POINTERPICK && pickInfo?.pickedMesh) {
      sceneStatus.textContent = pickInfo.pickedMesh.name;
    }
  });

  diagram.hidden = true;
  pose.hidden = false;
  views.hidden = false;
  selector.disabled = false;
  playback.disabled = false;
  time.parentElement.hidden = false;
  const tape = factory.scene.getMeshByName("Sarı bant şeridi");
  const originalTapeMaterial = tape?.material;
  const liveTapeMaterial = originalTapeMaterial?.clone("İş emri bant rengi");
  const stationBox = factory.scene.getMeshByName("Bantlanacak kutu");
  const stationTape = factory.scene.getMeshByName("Mavi paketleme bandı");
  const originalBoxMaterial = stationBox?.material;
  const originalStationTapeMaterial = stationTape?.material;
  const coloredBoxMaterial = originalBoxMaterial?.clone("Bantlama kutusunun emir rengi");
  const coloredStationTapeMaterial = originalStationTapeMaterial?.clone("Bantlama bandının emir rengi");

  model = {
    demo() {
      if (tape) tape.material = originalTapeMaterial;
      this.resetStationView();
      factory.setGiyotinLights("idle");
      selectScenario(selected());
      sceneStatus.textContent = cameraHint;
    },
    live() {
      this.setCuttingTapeColor(dashboard?.cuttingTapeColor);
      this.applyStationView(stationView);
      setPlayback(false, "Hazır");
      controller.reset();
      controller.pauses = [];
      controller.conveyorPauses = undefined;
      livePosition = 0;
      factory.setGiyotinLights(giyotinState);
      sceneStatus.textContent = "Sahne, gözlenen cihaz olaylarıyla güncellenir.";
    },
    setCuttingTapeColor(color) {
      if (!tape || !liveTapeMaterial) return;
      const code = String(color ?? "").trim().toLowerCase();
      const normalized = Object.hasOwn(modelColors, code) ? modelColors[code] : code;
      const rgb = Object.hasOwn(tapeColors, normalized) ? tapeColors[normalized] : tapeColors.unknown;
      liveTapeMaterial.albedoColor.set(...rgb);
      tape.material = liveTapeMaterial;
    },
    applyStationView(view) {
      if (!stationBox || !stationTape) return;
      const step = view?.adim ?? 0;
      const rgb = ["red", "yellow", "blue"].includes(view?.renk) ? tapeColors[view.renk] : tapeColors.unknown;
      if (step === 4 && coloredBoxMaterial) coloredBoxMaterial.albedoColor.set(...rgb);
      if (step >= 3 && coloredStationTapeMaterial) coloredStationTapeMaterial.albedoColor.set(...rgb);
      stationBox.material = step === 4 && coloredBoxMaterial ? coloredBoxMaterial : originalBoxMaterial;
      stationTape.material = coloredStationTapeMaterial ?? originalStationTapeMaterial;
      stationBox.setEnabled(step > 0);
      stationTape.setEnabled(step >= 3);
    },
    resetStationView() {
      if (!stationBox || !stationTape) return;
      stationBox.material = originalBoxMaterial;
      stationTape.material = originalStationTapeMaterial;
      stationBox.setEnabled(true);
      stationTape.setEnabled(true);
    },
    setGiyotinLights: factory.setGiyotinLights,
    applyLive(events, at) {
      for (const event of events) {
        if (!["departure", "queue", "arrived", "pick", "drop", "released", "returned", "belt-state"].includes(event.kind)) continue;
        // Mega can reuse an item ID after a restart.
        if (event.kind === "queue") controller.released.delete(event.id);
        controller.apply(event, Math.max(livePosition, event.at - live.start));
        if (event.kind === "released") keepRecentReleasedIds(controller.released);
      }
      livePosition = Math.max(livePosition, at);
    },
    anylogic() {
      if (tape) tape.material = originalTapeMaterial;
      this.resetStationView();
      setPlayback(false, "Hazır");
      controller.reset();
      factory.setGiyotinLights(giyotinState);
      simulationRun = simulationSeq = undefined;
      simulationDisconnected = false;
      sceneStatus.textContent = "Sahne AnyLogic modelini bekliyor.";
      if (anyLogicPacket) this.applyAnyLogic(anyLogicPacket);
    },
    applyAnyLogic({ run, frame, detail, engineConnected }) {
      if (detail && !engineConnected) {
        simulationDisconnected = true;
        sceneStatus.textContent = "AnyLogic bağlantısı kesildi. Son alınan kare gösteriliyor.";
        return;
      }
      if (run?.id !== simulationRun) {
        controller.reset();
        simulationRun = run?.id;
        simulationSeq = undefined;
        sceneStatus.textContent = "Sahne AnyLogic modelini bekliyor.";
      }
      if (!frame?.layout || !frame.robot || !Array.isArray(frame.products)) {
        if (simulationDisconnected) sceneStatus.textContent = "Sahne AnyLogic modelini bekliyor.";
        simulationDisconnected = false;
        return;
      }
      if (simulationSeq == null || simulationDisconnected) sceneStatus.textContent = cameraHint;
      simulationDisconnected = false;
      if (!(frame.seq > (simulationSeq ?? -1))) return;
      simulationSeq = frame.seq;
      const { layout, robot } = frame;
      factory.setLiveLayout(layout, mapModelPoint);
      const joints = robot.links.map(point => mapModelPoint(point.map((value, index) => value + layout.robotBase[index]), layout));
      const base = mapModelPoint(layout.robotBase, layout);
      factory.setLiveRobot([[base[0], 0, base[2]], base, ...joints]);
      const seen = new Set();
      let coatingIndex = 0;
      let bufferIndex = 0;
      for (const product of frame.products) {
        const color = modelColors[product.color] || "unknown";
        // Once stored, the inventory mesh shows the box in its actual depot slot.
        if (product.phase === "placed") continue;
        const mesh = factory.product(product.id, color);
        let point;
        if (product.phase === "buffer" || product.phase === "coating") {
          const inBuffer = product.phase === "buffer";
          const index = inBuffer ? (product.bufferIndex >= 0 ? product.bufferIndex : bufferIndex++) : coatingIndex++;
          point = [3.9 - (index % 6) * 0.58, 0.2, (inBuffer ? 1.6 : 3.5) + Math.floor(index / 6) * 0.32];
        } else {
          point = mapModelPoint(product.phase === "robot" ? robot.tool : product.position, layout);
        }
        mesh.scaling.set(0.5 / 0.32, 0.256 / 0.28, 0.2 / 0.32);
        mesh.position.set(...point);
        controller.items.set(product.id, { mesh });
        seen.add(product.id);
      }
      for (const id of controller.items.keys()) if (!seen.has(id)) controller.remove(id);
      for (const color of ["red", "blue", "yellow"]) {
        const stock = frame.inventory?.[color];
        if (stock) factory.setPalletCount(color, stock.count, stock.capacity);
      }
    },
  };
  model[source.value]();

  const observer = new ResizeObserver(() => {
    syncRendering();
    if (source.value === "demo" && rangeStart != null && rendering) drawDemo(true);
  });
  observer.observe(canvas);
  document.addEventListener("visibilitychange", syncRendering);
  window.addEventListener("pagehide", (event) => {
    if (event.persisted) return;
    observer.disconnect();
    document.removeEventListener("visibilitychange", syncRendering);
    engine.dispose();
  });
  syncRendering();
}

source.addEventListener("change", () => {
  const isLive = source.value === "live";
  const isAnyLogic = source.value === "anylogic";
  setGiyotinStatus(source.value === "demo" ? false : undefined);
  panel.querySelector("[data-twin-demo-controls]").hidden = source.value !== "demo";
  panel.querySelector("[data-twin-source-badge]").textContent = isLive ? "FİZİKSEL HAT" : isAnyLogic ? "ANYLOGIC SİMÜLASYONU" : "ÖRNEK VERİ";
  panel.querySelector("[data-twin-source-badge]").classList.toggle("is-live", isLive);
  lineLabel.textContent = isAnyLogic ? "AnyLogic konveyör modeli" : sourceBasis.line;
  if (isLive) {
    live = {start:Date.now(), events:[], history:[], seen:new Map(), kpis:{}, released:new Set(), releasedCount:0};
    model?.live();
    updateLive();
  } else if (isAnyLogic) {
    telemetryStatus.textContent = "";
    model?.anylogic();
  } else {
    model?.demo();
  }
});
const liveTimer = setInterval(() => {
  if (source.value === "live" && !panel.classList.contains("hidden") && !document.hidden) updateLive();
}, 1000);
window.addEventListener("pagehide", event => {
  if (event.persisted) return;
  clearInterval(liveTimer);
});

source.dispatchEvent(new Event("change"));
if (source.value === "demo") showSample(samples[initialScenario.from]);
try {
  await mountModel();
} catch (error) {
  console.error("Dijital İkiz 3B model başlatılamadı", error);
  panel.querySelector("[data-twin-scene-status]").textContent = "3B model açılamadı. Hat şeması gösteriliyor.";
}
