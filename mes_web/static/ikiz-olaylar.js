const panel = document.querySelector("#tab-digital-twin");
const badge = panel.querySelector("[data-ikiz-kip]");
const modes = { gercek: "GERÇEK", sim: "SİM" };

async function readMode() {
  try {
    const reply = await fetch("/api/v2/kip", { cache: "no-store", signal: AbortSignal.timeout(4000) });
    if (reply.ok) {
      const { kip } = await reply.json();
      if (typeof kip === "string" && Object.hasOwn(modes, kip)) return kip;
    }
  } catch {
    // Keep the scene empty when MES mode cannot be verified.
  }
}

// Giyotin, konveyorden farkli bir emirde calisabilir; bant rengi kesim istasyonunun emrinden gelir.
let cuttingTapeColor;

async function readCuttingColor(signal) {
  const reply = await fetch("/api/v2/istasyonlar", { cache: "no-store", signal });
  if (!reply.ok) throw new Error("Station state unavailable");
  const { progress } = await reply.json();
  cuttingTapeColor = progress.emirler.find(row => row.order_id === progress.aktif.kesim)?.renk || undefined;
}

function connectDashboard(acceptDashboardSnapshot, signal) {
  const url = new URL("/ws/modules/konveyor_main", location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  let socket;
  let retryTimer;
  let retryDelay = 1000;

  function connect() {
    socket = new WebSocket(url);
    socket.addEventListener("open", () => { retryDelay = 1000; });
    socket.addEventListener("message", ({ data }) => {
      let message;
      try {
        message = JSON.parse(data);
      } catch {
        return;
      }
      if (message?.type !== "dashboard_snapshot" || !message.data) return;

      const snapshot = message.data;
      const counts = snapshot.counts ?? {};
      acceptDashboardSnapshot({
        ...snapshot,
        cuttingTapeColor,
        connection: { ...snapshot.connection, mega_status: snapshot.connection?.mega_heartbeat },
        counts: { ...counts, total: (counts.red ?? 0) + (counts.yellow ?? 0) + (counts.blue ?? 0) },
      });
    });
    socket.addEventListener("close", () => {
      if (signal.aborted) return;
      acceptDashboardSnapshot(null);
      retryTimer = setTimeout(connect, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 5000);
    });
  }

  signal.addEventListener("abort", () => {
    clearTimeout(retryTimer);
    socket?.close();
  }, { once: true });
  connect();
}

function pollStationEvents(acceptGiyotinCycle, signal) {
  let seq = 0;
  let initialized = false;
  let cutting;
  let timer;
  let pulseTimer;

  function clearPulse() {
    clearTimeout(pulseTimer);
    pulseTimer = undefined;
  }

  async function poll() {
    const started = performance.now();
    try {
      await readCuttingColor(AbortSignal.any([signal, AbortSignal.timeout(4000)]));
      const reply = await fetch(`/api/v2/olaylar?after=${seq}`, {
        cache: "no-store",
        signal: AbortSignal.any([signal, AbortSignal.timeout(4000)]),
      });
      if (!reply.ok) throw new Error("Station events unavailable");
      const { events } = await reply.json();
      if (signal.aborted) return;

      let latest;
      let sawStart = false;
      for (const event of events) {
        if (event.seq <= seq) continue;
        seq = event.seq;
        if (event.event_type_id === 42) {
          sawStart = true;
          latest = true;
        } else if (event.event_type_id === 40) {
          latest = false;
        }
      }

      if (latest !== undefined) {
        clearPulse();
        cutting = latest;
      }
      if (initialized && sawStart && latest === false) {
        // Show one pulse for cycles that started and ended between polls.
        acceptGiyotinCycle(true);
        pulseTimer = setTimeout(() => {
          pulseTimer = undefined;
          acceptGiyotinCycle(cutting);
        }, 500);
      } else if (pulseTimer === undefined) {
        acceptGiyotinCycle(cutting);
      }
      initialized = true;
    } catch {
      clearPulse();
      if (!signal.aborted) acceptGiyotinCycle(undefined);
    } finally {
      if (!signal.aborted) timer = setTimeout(poll, Math.max(0, 1000 - (performance.now() - started)));
    }
  }

  signal.addEventListener("abort", () => {
    clearTimeout(timer);
    clearPulse();
  }, { once: true });
  void poll();
}

function pollStationView(acceptStationView, signal) {
  const bantlamaMetric = panel.querySelector("[data-twin-bantlama]");
  const paketlemeMetric = panel.querySelector("[data-twin-paketleme]");
  const colorNames = { red: "Kırmızı", yellow: "Sarı", blue: "Mavi" };
  const colorName = color => Object.hasOwn(colorNames, color) ? colorNames[color] : "Renk yok";
  let timer;

  async function read(path) {
    const response = await fetch(path, {
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(4000)]),
    });
    if (!response.ok) throw new Error("Station view unavailable");
    return response.json();
  }

  async function poll() {
    try {
      const results = await Promise.allSettled([
        read("/api/v2/bantlama"),
        read("/api/v2/paketleme"),
        read("/api/v2/istasyonlar"),
      ]);
      if (signal.aborted) return;
      if (results.some(result => result.status === "rejected")) {
        throw new Error("Station view unavailable");
      }

      const [{ value: bantlama }, { value: paketleme }, { value: { progress } }] = results;
      const order = progress.emirler.find(row => row.order_id === bantlama.order_id);
      const minimum = order?.istasyonlar.bantlama.minimum;
      const kutuSayisi = minimum == null ? bantlama.teslim_sayisi : `${bantlama.teslim_sayisi} / ${minimum}`;
      bantlamaMetric.textContent = bantlama.order_id
        ? `${bantlama.order_id} · ${colorName(bantlama.renk)} · ${kutuSayisi} kutu`
        : "Emir yok";

      const done = paketleme.paketler.filter(paket => paket.durum === "bitti").length;
      const paketSayisi = paketleme.paketler.length ? `${done} / ${paketleme.paketler.length} paket` : "Paket yok";
      paketlemeMetric.textContent = paketleme.order_id
        ? `${paketleme.order_id} · ${colorName(paketleme.renk)} · ${paketSayisi}`
        : "Emir yok";

      acceptStationView(bantlama.order_id
        ? { renk: bantlama.renk, adim: bantlama.aktif_kutu ? bantlama.adim : 0 }
        : null);
    } catch {
      if (signal.aborted) return;
      bantlamaMetric.textContent = paketlemeMetric.textContent = "Veri alınamadı";
      acceptStationView(null);
    } finally {
      if (!signal.aborted) timer = setTimeout(poll, 1000);
    }
  }

  signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
  if (!signal.aborted) void poll();
}

const mode = await readMode();
if (!mode) {
  badge.dataset.ikizKip = "bilinmiyor";
  badge.textContent = "KİP BİLİNMİYOR";
} else {
  badge.dataset.ikizKip = mode;
  badge.textContent = modes[mode];
  panel.dataset.ikizReady = "";
  const { acceptDashboardSnapshot, acceptGiyotinCycle, acceptStationView } = await import("./digital-twin.js");
  const lifetime = new AbortController();
  window.addEventListener("pagehide", event => {
    if (!event.persisted) lifetime.abort();
  });
  connectDashboard(acceptDashboardSnapshot, lifetime.signal);
  pollStationEvents(acceptGiyotinCycle, lifetime.signal);
  pollStationView(acceptStationView, lifetime.signal);
}
