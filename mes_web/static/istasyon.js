// Ince istasyon tableti (B1.4 iskeleti): Basla / Isi bitir, 2 sn yoklama.
// Istasyon kimligi URL'den (/istasyon/<id>). Kesim sayisi tarayicida artirilmaz; giyotin sayar.
const stationId = location.pathname.split("/").pop();
const $ = (id) => document.getElementById(id);
let sonVeri = null;

async function yenile() {
  const data = await (await fetch("/api/v2/istasyonlar")).json();
  sonVeri = data;
  const st = data.stations.find((s) => s.id === stationId);
  $("baslik").textContent = st ? st.name : stationId;
  $("vardiya").textContent = data.vardiya_acik ? "acik" : "kapali";
  const order = data.progress.order;
  const row = order && order.istasyonlar[stationId];
  $("emir").textContent = order ? order.order_id : "aktif is emri yok";
  $("renk").textContent = order ? order.renk : "";
  $("durum").textContent = row ? row.durum : "-";
  $("adet").textContent = row ? row.adet : 0;
  $("minimum").textContent = row ? row.minimum : 0;
  $("birim").textContent = row ? row.unit : "";
  $("fazla").textContent = row ? row.fazla : 0;
  $("basla").disabled = !data.vardiya_acik || (row && row.durum !== "bekliyor");
  $("bitir").disabled = !row || !row.bitir_acik;
  const ev = await (await fetch("/api/v2/olaylar")).json();
  $("son").innerHTML = ev.events.filter((e) => e.istasyon === stationId).slice(-10).reverse()
    .map((e) => `<li>#${e.seq} ${e.ts} ${e.kod}</li>`).join("");
}

// crypto.randomUUID yalniz HTTPS/localhost'ta var; LAN'da duz HTTP tablet icin yedek uretici.
function istekKimligi() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
  const rastgele = Array.from({ length: 4 }, () => Math.floor(Math.random() * 0x100000000).toString(16).padStart(8, "0"));
  return `t-${Date.now().toString(16)}-${rastgele.join("")}`;
}

async function gonder(eylem, ek = {}) {
  $("hata").textContent = "";
  const body = { request_id: istekKimligi(), device_id: `tablet-${stationId}`, ...ek };
  // Aktif emir yoksa kesim "Basla" siradaki ilk emri baslatir (secim ekrani B2.1'de).
  if (eylem === "basla" && !sonVeri?.progress.order && sonVeri?.progress.sirada.length) {
    body.order_id = sonVeri.progress.sirada[0];
  }
  const res = await fetch(`/api/v2/istasyonlar/${stationId}/${eylem}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = (await res.json()).detail;
    // Tolerans asildiysa main gecis nedeni ister; operatore sor ve yeni istekle tekrar gonder.
    if (detail && detail.code === "WORK_ORDER_REASON_REQUIRED" && !ek.transition_reason) {
      const neden = window.prompt(`Onceki emir (${detail.previous_order_id}) ile ara uzun. Gecis nedeni:`);
      if (neden && neden.trim()) return gonder(eylem, { transition_reason: neden.trim() });
    }
    $("hata").textContent = typeof detail === "string" ? detail : JSON.stringify(detail);
  }
  await yenile();
}

$("basla").addEventListener("click", () => gonder("basla"));
$("bitir").addEventListener("click", () => gonder("bitir"));
yenile();
setInterval(yenile, 2000);
