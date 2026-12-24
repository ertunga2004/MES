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

const mode = await readMode();
if (!mode) {
  badge.dataset.ikizKip = "bilinmiyor";
  badge.textContent = "KİP BİLİNMİYOR";
} else {
  badge.dataset.ikizKip = mode;
  badge.textContent = modes[mode];
  panel.dataset.ikizReady = "";
  const { acceptDashboardSnapshot, acceptGiyotinCycle } = await import("./digital-twin.js");
  const lifetime = new AbortController();
  window.addEventListener("pagehide", event => {
    if (!event.persisted) lifetime.abort();
  });
  connectDashboard(acceptDashboardSnapshot, lifetime.signal);
  pollStationEvents(acceptGiyotinCycle, lifetime.signal);
}
