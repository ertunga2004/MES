// Dört istasyon kiosku için ortak akış: İşe başla → kontrol listesi → günün emirleri → tek ana düğme.
// İstasyona özgü kısım `istasyonKiosku({...})` seçenekleriyle verilir.

export const renkAdlari = {red: "Kırmızı", blue: "Mavi", yellow: "Sarı", green: "Yeşil", unknown: "Bilinmiyor"};
const kisaAdlar = {kesim: "Giyotin", bantlama: "Bantlama", konveyor: "Konveyör", paketleme: "Paketleme"};
const durumAdlari = {bekliyor: "Bekliyor", basladi: "Sürüyor", bitti: "Bitti"};
export const mesajlar = {
  VARDIYA_KAPALI: "Vardiya kapalı. Yeniden “İşe başla”ya basın.",
  ISE_BASLANMADI: "Önce “İşe başla”ya basın.",
  KONTROL_GEREKLI: "Önce kontrol listesini tamamlayın.",
  KONTROL_EKSIK: "Bütün kontrolleri işaretleyin.",
  BASKA_IS_EMRI_AKTIF: "Bu istasyonda başka bir iş emri sürüyor.",
  IS_EMRI_SECILMEDI: "Bir iş emri seçin.",
  WORK_ORDER_NOT_FOUND: "İş emri bulunamadı.",
  ZATEN_BASLADI: "Bu iş emri zaten başladı.",
  ISTASYON_BITTI: "Bu istasyon işini zaten bitirdi.",
  KESIM_BITMEDI: "Önce giyotin işi bitmeli.",
  BANTLAMA_BITMEDI: "Önce bantlama işi bitmeli.",
  KONVEYOR_BITMEDI: "Önce konveyör işi bitmeli.",
  ISTASYON_BASLAMADI: "Önce iş emrini başlatın.",
  MINIMUM_ALTINDA: "Gerekli adet tamamlanmadı.",
  KARAR_BEKLEYEN_KUTU: "Karar bekleyen kutu var.",
  KUTU_BANTTA: "Kutu henüz banttan çıkmadı.",
  BELIRSIZ_KUTU: "Belirsiz kutu sağlam sayılamaz. Rework ya da hurda seçin.",
  KUTU_BULUNAMADI: "Kutu bulunamadı.",
  ACIK_KUTU: "Önce açık kutuyu tamamlayın.",
  ADIM_SIRASI: "Sıradaki adımı tamamlayın.",
  BANT_YOK: "Yeni kutu için yeterli bant yok.",
  ERP_IPTAL: "İş emri ERPNext’te iptal edildi.",
  ACTIVE_ORDER_MISMATCH: "İş emri değişti. Ekran yenilendi.",
  GIYOTIN_SONUC_BEKLENIYOR: "Giyotinin son durumu bekleniyor.",
  COMMAND_PUBLISH_DISABLED: "Bu kipte komut yayını kapalı.",
};

// LAN tabletlerinde düz HTTP'de randomUUID yoktur.
export function istekKimligi() {
  if (window.crypto.randomUUID) return window.crypto.randomUUID();
  return "t-" + Array.from(window.crypto.getRandomValues(new Uint32Array(4)),
    word => word.toString(16).padStart(8, "0")).join("");
}

export function el(tag, {sinif, metin, ...ozellikler} = {}, ...cocuklar) {
  const element = Object.assign(document.createElement(tag), ozellikler);
  if (sinif) element.className = sinif;
  if (metin !== undefined) element.textContent = metin;
  element.append(...cocuklar);
  return element;
}

// Aynı içerik yeniden çizilmez: dokunma sırasında düğme yer değiştirmez, odak kaybolmaz.
export function ciz(kap, anahtar, uret) {
  const imza = JSON.stringify(anahtar);
  if (kap.dataset.imza === imza) return;
  kap.dataset.imza = imza;
  kap.replaceChildren(...[uret()].flat().filter(Boolean));
}

export function renkRozeti(renk) {
  const rozet = el("span", {sinif: "renk-rozeti", metin: renkAdlari[renk] || renk || "Renk yok"});
  rozet.dataset.renk = renk || "unknown";
  return rozet;
}

export async function oku(url) {
  const yanit = await fetch(url, {cache: "no-store"});
  if (!yanit.ok) throw new Error("HTTP " + yanit.status);
  return yanit.json();
}

/**
 * @param {object} s
 * @param {string} s.istasyon            istasyon kimliği
 * @param {HTMLElement} s.kap            ortak panelin yerleşeceği kap
 * @param {HTMLElement} [s.icerik]       aktif emir varken görünen istasyon paneli
 * @param {() => Promise<any>} [s.yukle] istasyona özgü durum
 * @param {(v) => void} [s.goster]       istasyon panelini çizer
 * @param {(v) => ({etiket, yol?, govde?, onay?})} s.ana  aktif emirde ana düğme; `yol` yoksa düğme kapalıdır
 * @param {() => string} [s.operator]    seçili operatör kimliği
 */
export function istasyonKiosku(s) {
  const yol = "/api/v2/istasyonlar/" + s.istasyon;
  const uyari = el("p", {sinif: "istasyon-uyari", hidden: true});
  uyari.setAttribute("role", "alert");
  const govde = el("div", {sinif: "ortak-govde"});
  const hata = el("p", {sinif: "istasyon-uyari", hidden: true});
  hata.setAttribute("role", "alert");
  const dugme = el("button", {type: "button", sinif: "ana-dugme", disabled: true, metin: "Bağlanıyor…"});
  s.kap.append(uyari, govde, ...(s.icerik ? [s.icerik] : []), hata, dugme);

  const isaretli = new Set();
  let secili = "";
  let veri = null;
  let gonderiliyor = false;
  let tur = 0;
  let baglantiKoptu = false;
  let anaIs = null;

  function bildir(kutu, metin) {
    if (kutu.textContent !== (metin || "")) kutu.textContent = metin || "";
    kutu.hidden = !metin;
  }

  function listeyiCiz(emirler) {
    const uygun = emirler.filter(e => e.siradaki === s.istasyon && !e.erp_iptal);
    if (!uygun.some(e => e.order_id === secili)) secili = uygun[0]?.order_id || "";
    ciz(govde, ["liste", emirler, secili], () => {
      if (!emirler.length) return el("p", {sinif: "istasyon-ikincil", metin: "Bugün için iş emri yok. ERPNext’te onaylanan emirler burada görünür."});
      return [
        el("h2", {metin: "Günün iş emirleri"}),
        el("ul", {sinif: "emir-listesi"}, ...emirler.map(emir => {
          const secilebilir = uygun.includes(emir);
          const satir = el("button", {type: "button", sinif: "emir-satiri", disabled: !secilebilir},
            el("strong", {metin: emir.order_id}), renkRozeti(emir.renk), el("span", {metin: emir.kutu + " kutu"}),
            el("span", {sinif: "emir-istasyonlari"}, ...Object.entries(emir.istasyonlar).map(([id, row]) => {
              const rozet = el("span", {metin: (kisaAdlar[id] || id) + ": " + (durumAdlari[row.durum] || row.durum)});
              rozet.dataset.durum = row.durum;
              return rozet;
            })));
          satir.setAttribute("aria-pressed", String(emir.order_id === secili));
          satir.addEventListener("click", () => { secili = emir.order_id; goster(); });
          return el("li", {}, satir);
        })),
      ];
    });
  }

  function goster() {
    const {ortak, ozel, red} = veri || {};
    const emir = ortak?.progress.order;
    if (s.icerik) s.icerik.hidden = !emir;
    dugme.classList.toggle("bekliyor", gonderiliyor);
    if (!ortak) {
      anaIs = null;
      dugme.disabled = true;
      return;
    }
    bildir(uyari, emir?.uyari || (red.length
      ? "ERPNext " + [...new Set(red.map(r => r.emir))].join(", ") + " bildirimini reddetti. Panelde İş Emirleri sekmesine bakın." : ""));
    const oturum = ortak.progress.oturum[s.istasyon];
    if (!oturum.basladi) {
      isaretli.clear();
      ciz(govde, ["giris", ortak.vardiya_acik, emir?.order_id], () => el("p", {sinif: "istasyon-ikincil", metin:
        (emir ? emir.order_id + " yarım kaldı. " : "") +
        (ortak.vardiya_acik ? "Bu istasyonda işe başlayın." : "İlk “İşe başla” vardiyayı da açar.")}));
      anaIs = {etiket: "İşe başla", yol: yol + "/ise-basla"};
      if (s.icerik) s.icerik.hidden = true;
    } else if (!oturum.tamam) {
      ciz(govde, ["kontrol", oturum.adimlar], () => [
        el("h2", {metin: "Başlangıç kontrolü"}),
        ...oturum.adimlar.map(ad => {
          const kutu = el("input", {type: "checkbox", checked: isaretli.has(ad)});
          kutu.addEventListener("change", () => {
            if (kutu.checked) isaretli.add(ad); else isaretli.delete(ad);
            goster();
          });
          return el("label", {sinif: "kontrol-satiri"}, kutu, el("span", {metin: ad}));
        }),
      ]);
      const hazir = oturum.adimlar.every(ad => isaretli.has(ad));
      anaIs = {etiket: "Kontrolleri tamamla", yol: hazir && yol + "/kontrol", govde: {adimlar: [...isaretli]}};
      if (s.icerik) s.icerik.hidden = true;
    } else if (!emir) {
      listeyiCiz(ortak.progress.emirler);
      anaIs = {etiket: secili ? secili + " emrini başlat" : "Bu istasyona sıra gelen emir yok",
        yol: secili && yol + "/basla", govde: {order_id: secili}};
    } else {
      const satir = emir.istasyonlar[s.istasyon];
      ciz(govde, ["emir", emir.order_id, emir.renk, emir.kutu, satir], () => [
        el("div", {sinif: "istasyon-baslik"}, el("h2", {metin: emir.order_id}), renkRozeti(emir.renk)),
        el("p", {sinif: "emir-sayac"}, el("strong", {metin: satir.adet + " / " + satir.minimum}),
          " " + satir.unit + (satir.fazla ? " · " + satir.fazla + " fazla" : "")),
      ]);
      s.goster?.({emir, satir, ozel, ortak});
      anaIs = s.ana({emir, satir, ozel, ortak});
      if (anaIs.bitir) anaIs = {etiket: "İşi bitir", yol: yol + "/bitir", govde: {order_id: emir.order_id}, onay: anaIs.onay};
    }
    if (dugme.textContent !== anaIs.etiket) dugme.textContent = anaIs.etiket;
    dugme.disabled = gonderiliyor || !anaIs.yol;
  }

  async function yenile() {
    const kimlik = ++tur;
    try {
      const [ortak, ozel, erp] = await Promise.all([
        oku("/api/v2/istasyonlar?istasyon=" + s.istasyon), s.yukle ? s.yukle() : null,
        oku("/api/v2/erpnext").catch(() => null)]);
      if (kimlik !== tur) return;
      veri = {ortak, ozel, red: erp?.reddedilenler || []};
      if (baglantiKoptu) bildir(hata, "");
      baglantiKoptu = false;
    } catch {
      if (kimlik !== tur) return;
      veri = null;
      baglantiKoptu = true;
      bildir(hata, "MES’e ulaşılamıyor.");
    }
    goster();
  }

  async function gonder(adres, icerik = {}) {
    if (gonderiliyor) return;
    gonderiliyor = true;
    bildir(hata, "");
    goster();
    const istek = {...icerik, device_id: "kiosk-" + s.istasyon, operator_id: s.operator?.() || ""};
    try {
      for (;;) {
        const yanit = await fetch(adres, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({...istek, request_id: istekKimligi()}),
        });
        if (yanit.ok) break;
        const {detail} = await yanit.json().catch(() => ({}));
        const kod = typeof detail === "string" ? detail : detail?.code;
        if (kod === "WORK_ORDER_REASON_REQUIRED" && !istek.transition_reason) {
          const neden = window.prompt("Önceki emirle ara uzun. Geçiş nedenini yazın:")?.trim();
          if (neden) {
            istek.transition_reason = neden;
            continue;
          }
        }
        bildir(hata, mesajlar[kod] || "İşlem tamamlanamadı" + (kod ? " (" + kod + ")." : "."));
        break;
      }
    } catch {
      bildir(hata, "İşlem için MES’e ulaşılamadı.");
    } finally {
      gonderiliyor = false;
      await yenile();
    }
  }

  dugme.addEventListener("click", () => {
    if (!anaIs?.yol || (anaIs.onay && !window.confirm(anaIs.onay))) return;
    gonder(anaIs.yol, anaIs.govde);
  });

  (async function yokla() {
    if (!gonderiliyor) await yenile();
    setTimeout(yokla, 1500);
  })();
  return {gonder, yenile};
}
