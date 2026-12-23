const stationId = location.pathname.split("/").filter(Boolean).pop();
const kesim = stationId === "kesim";
const $ = (id) => document.getElementById(id);
const olayAdlari = {40: "Kesim tamamlandı", 42: "Giyotin düğmesine basıldı", 43: "Giyotin indi"};
const renkAdlari = {red: "Kırmızı", blue: "Mavi", yellow: "Sarı", green: "Yeşil", unknown: "Bilinmiyor"};
const durumAdlari = {bekliyor: "Bekliyor", basladi: "Başladı", bitti: "Bitti"};
const mesajlar = {
  VARDIYA_KAPALI: "Önce vardiyayı açın.",
  BASKA_IS_EMRI_AKTIF: "Başka bir iş emri etkin.",
  PAKET_EMRI_ISTASYONDA_BASLATILAMAZ: "Paket emrini kiosk ekranından başlatın.",
  IS_EMRI_SECILMEDI: "Bir iş emri seçin.",
  WORK_ORDER_NOT_FOUND: "İş emri bulunamadı.",
  ZATEN_BASLADI: "İstasyon zaten başladı.",
  ISTASYON_BITTI: "İstasyon işi zaten bitirdi.",
  KESIM_BITMEDI: "Önce kesim tamamlanmalı.",
  IS_EMRI_AKTIF_DEGIL: "İş emri etkin değil.",
  ISTASYON_BASLAMADI: "Önce istasyonu başlatın.",
  MINIMUM_ALTINDA: "Gerekli adet tamamlanmadı.",
  KESIM_BASLAMADI: "Kesim henüz başlamadı.",
  BANTLAMA_BASLAMADI: "Bantlama henüz başlamadı.",
  BOX_ID_GEREKLI: "Kutu kimliği gerekli.",
  KUTU_ZATEN_SAYILDI: "Bu kutu zaten sayıldı.",
  ERP_IPTAL: "İş emri ERPNext’te iptal edildi.",
  GIYOTIN_SONUC_BEKLENIYOR: "Giyotinin son durumu bekleniyor.",
  WORK_ORDER_REASON_REQUIRED: "İş emri geçişi için neden gerekli.",
  yayin_yetkisi_yok: "Bu kipte giyotine izin gönderilemez.",
  vardiya_kapali: "Vardiya kapalı.",
  kesim_baslamadi: "Kesim henüz başlamadı.",
  is_emri_bitti: "İş emri tamamlandı.",
  vardiya_kapandi: "Vardiya kapandı.",
  baglanti_koptu: "Giyotin bağlantısı kesildi.",
  mes_yeniden_basladi: "MES yeniden başladı.",
  erp_iptal: "İş emri ERPNext’te iptal edildi.",
};
const select = $("emir-sec");
let sonVeri = null;
let suAnGonderiliyor = false;
let yenileme = 0;
const secimAnahtari = "mes-kesim-emir-secimi";
let secilenEmir = kesim ? sessionStorage.getItem(secimAnahtari) || "" : "";

function metin(id, value) {
  const element = $(id);
  if (element.textContent !== String(value)) element.textContent = value;
}

function bildir(id, message) {
  metin(id, message || "");
  $(id).hidden = !message;
}

async function json(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("HTTP " + response.status);
  return response.json();
}

function dugmeleriGuncelle() {
  const order = sonVeri?.progress.order;
  const row = order?.istasyonlar[stationId];
  $("basla").disabled = suAnGonderiliyor || !sonVeri?.vardiya_acik ||
    (order ? order.paket_emri || row?.durum !== "bekliyor" : kesim && !select.value);
  $("bitir").disabled = suAnGonderiliyor || !row?.bitir_acik;
}

function istasyonuGoster(data) {
  const order = data.progress.order;
  const row = order?.istasyonlar[stationId];
  const queue = data.progress.kesim_sirasi || [];
  if (kesim && !order) {
    const options = [new Option("İş emri seçin", ""), ...queue.map(({order_id, renk, kutu}) =>
      new Option(`${order_id} · ${renkAdlari[renk] || renk} · ${kutu} adet`, order_id))];
    if (options.length !== select.options.length || options.some((option, index) =>
      option.value !== select.options[index].value || option.text !== select.options[index].text)) {
      select.replaceChildren(...options);
    }
    select.value = queue.some(item => item.order_id === secilenEmir) ? secilenEmir : "";
    if (!select.value && secilenEmir) {
      secilenEmir = "";
      sessionStorage.removeItem(secimAnahtari);
    }
  }
  $("emir-alani").hidden = !kesim || Boolean(order);
  metin("baslik", kesim ? "Kesim tableti" : data.stations.find(s => s.id === stationId)?.name || stationId);
  metin("vardiya", data.vardiya_acik ? "Açık" : "Kapalı");
  metin("emir", order?.order_id || "Aktif iş emri yok");
  bildir("renk", order?.renk ? renkAdlari[order.renk] || order.renk : "");
  metin("durum", durumAdlari[row?.durum] || "—");
  metin("adet", row?.adet ?? 0);
  metin("minimum", row?.minimum ?? 0);
  metin("birim", row?.unit || "");
  metin("fazla", row?.fazla ?? 0);
  bildir("uyari", order?.uyari);
  dugmeleriGuncelle();
}

function izinGoster(cihaz) {
  const durum = !cihaz?.bagli ? "bagli-degil" : cihaz.izin ? "acik" : "kapali";
  $("izin").dataset.durum = durum;
  metin("izin", durum === "bagli-degil" ? "GİYOTİN BAĞLI DEĞİL" : cihaz.izin ? "İZİN AÇIK" : "İZİN KAPALI");
  bildir("izin-neden", cihaz?.bagli && cihaz.neden ? mesajlar[cihaz.neden] || cihaz.neden : "");
}

function olaylariGoster(events) {
  const items = events.filter(e => e.istasyon === stationId && (!kesim || Object.hasOwn(olayAdlari, e.event_type_id)))
    .slice(-10).reverse().map(e => {
      const li = document.createElement("li");
      li.textContent = "#" + e.seq + " · " + e.ts + " · " + (olayAdlari[e.event_type_id] || e.kod);
      return li;
    });
  $("son").replaceChildren(...items);
  $("son").hidden = !items.length;
  $("olay-bos").hidden = Boolean(items.length);
}

async function yenile() {
  const current = ++yenileme;
  const [table, events, device] = await Promise.allSettled([
    json("/api/v2/istasyonlar"),
    json("/api/v2/olaylar"),
    kesim ? json("/api/v2/giyotin") : null,
  ]);
  if (current !== yenileme) return;
  sonVeri = table.status === "fulfilled" ? table.value : null;
  if (sonVeri) {
    istasyonuGoster(sonVeri);
    if ($("hata").dataset.baglanti === "kesik") bildir("hata", "");
    $("hata").dataset.baglanti = "";
  } else {
    dugmeleriGuncelle();
    bildir("hata", "MES’e ulaşılamıyor.");
    $("hata").dataset.baglanti = "kesik";
  }
  if (events.status === "fulfilled") olaylariGoster(events.value.events);
  if (kesim) izinGoster(device.value);
}

// LAN tabletlerinde düz HTTP için kimlik üretimine devam et.
function istekKimligi() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  const words = window.crypto.getRandomValues(new Uint32Array(4));
  return "t-" + Array.from(words, word => word.toString(16).padStart(8, "0")).join("");
}

async function gonder(eylem) {
  if (suAnGonderiliyor || !sonVeri || $(eylem).disabled) return;
  suAnGonderiliyor = true;
  dugmeleriGuncelle();
  bildir("hata", "");
  const body = {device_id: "tablet-" + stationId};
  if (eylem === "basla" && !sonVeri.progress.order) {
    const id = kesim ? select.value : sonVeri.progress.sirada[0];
    if (id) body.order_id = id;
  }
  try {
    for (;;) {
      const res = await fetch("/api/v2/istasyonlar/" + stationId + "/" + eylem, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...body, request_id: istekKimligi()}),
      });
      if (res.ok) break;
      const {detail} = await res.json();
      const code = typeof detail === "string" ? detail : detail?.code;
      if (code === "WORK_ORDER_REASON_REQUIRED" && !body.transition_reason) {
        const note = window.prompt("Önceki emir (" + detail.previous_order_id + ") ile ara uzun. Geçiş nedeni:")?.trim();
        if (note) {
          body.transition_reason = note;
          continue;
        }
      }
      bildir("hata", mesajlar[code] || "İşlem tamamlanamadı.");
      break;
    }
  } catch {
    bildir("hata", "İşlem için MES’e ulaşılamadı.");
  } finally {
    await yenile();
    suAnGonderiliyor = false;
    dugmeleriGuncelle();
  }
}

$("giyotin").hidden = !kesim;
if (kesim) metin("olay-baslik", "Son giyotin olayları");
select.addEventListener("change", () => {
  secilenEmir = select.value;
  sessionStorage.setItem(secimAnahtari, secilenEmir);
  dugmeleriGuncelle();
});
$("basla").addEventListener("click", () => gonder("basla"));
$("bitir").addEventListener("click", () => gonder("bitir"));

async function yokla() {
  await yenile();
  setTimeout(yokla, 2000);
}
yokla();
