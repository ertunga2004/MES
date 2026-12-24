// Giyotin (kesim), bantlama ve paketleme kioskları. Konveyörün ekranı kiosk.html'dir.
import {ciz, el, istasyonKiosku, oku, renkAdlari} from "/static/kiosk-ortak.js";

const istasyon = location.pathname.split("/").filter(Boolean).pop();
const icerik = document.getElementById("icerik");
const izin = document.getElementById("izin");
const izinNedenleri = {
  yayin_yetkisi_yok: "Bu kipte giyotine izin gönderilemez.",
  vardiya_kapali: "Vardiya kapalı.",
  kesim_baslamadi: "Kesim başlamadı.",
  is_emri_bitti: "Kesim işi bitti.",
  vardiya_kapandi: "Vardiya kapandı.",
  baglanti_koptu: "Giyotin bağlantısı kesildi.",
  mes_yeniden_basladi: "MES yeniden başladı.",
  kontrol_gerekli: "Önce kontrol listesini tamamlayın.",
  erp_iptal: "İş emri ERPNext’te iptal edildi.",
};

function adimListesi(adimlar, tamamlanan) {
  return el("ol", {sinif: "adim-listesi"}, ...adimlar.map((ad, i) => {
    const li = el("li", {metin: ad});
    li.dataset.durum = i < tamamlanan ? "bitti" : i === tamamlanan ? "simdi" : "bekliyor";
    if (i === tamamlanan) li.setAttribute("aria-current", "step");
    return li;
  }));
}

const ekranlar = {
  kesim: {
    baslik: "Giyotin",
    async yukle() {
      const cihaz = await oku("/api/v2/giyotin").catch(() => null);
      const durum = !cihaz?.bagli ? "bagli-degil" : cihaz.izin ? "acik" : "kapali";
      izin.dataset.durum = durum;
      izin.textContent = {"bagli-degil": "GİYOTİN BAĞLI DEĞİL", acik: "İZİN AÇIK", kapali: "İZİN KAPALI"}[durum];
      return cihaz;
    },
    goster({ozel}) {
      const neden = ozel?.bagli && !ozel.izin ? izinNedenleri[ozel.neden] || ozel.neden || "" : "";
      ciz(icerik, neden, () => el("p", {sinif: "istasyon-ikincil", metin: neden || "Her kesim kendiliğinden sayılır."}));
    },
    ana: ({satir}) => satir.bitir_acik ? {bitir: true}
      : {etiket: "Kesim bekleniyor: " + satir.adet + " / " + satir.minimum},
  },

  bantlama: {
    baslik: "Bantlama",
    yukle: () => oku("/api/v2/bantlama"),
    goster({emir, ozel}) {
      ciz(icerik, ozel, () => [
        el("p", {metin: (ozel.aktif_kutu ? "Kutu " + ozel.aktif_kutu.box_id + " · " : "") + "Kalan bant " + ozel.kalan_bant}),
        ozel.siradaki_adim === 2 && ozel.ara_stok > 0
          ? el("p", {sinif: "istasyon-not", metin: "Önce ara stoktaki " + ozel.ara_stok + " " + (renkAdlari[emir.renk] || "").toLocaleLowerCase("tr") + " bandı kullanın."})
          : null,
        adimListesi(ozel.adimlar, ozel.siradaki_adim ? ozel.siradaki_adim - 1 : -1),
      ]);
    },
    ana({satir, ozel}) {
      if (satir.bitir_acik && !ozel.aktif_kutu) return {bitir: true};
      if (!ozel.siradaki_adim) return {etiket: "Bant bekleniyor"};
      return {etiket: "Tamamla: " + ozel.adimlar[ozel.siradaki_adim - 1],
        yol: "/api/v2/bantlama/adim", govde: {adim: ozel.siradaki_adim}};
    },
  },

  paketleme: {
    baslik: "Paketleme",
    yukle: () => oku("/api/v2/paketleme"),
    goster({ozel}) {
      ciz(icerik, ozel, () => [
        el("ul", {sinif: "paket-listesi"}, ...ozel.paketler.map(p => {
          const li = el("li", {metin: p.no + ". paket · " + p.boyut + "’lik"});
          li.dataset.durum = p.durum === "bitti" ? "bitti" : p.no === ozel.paket?.no ? "simdi" : "bekliyor";
          return li;
        })),
        ozel.paket ? adimListesi(ozel.paket.adimlar, ozel.paket.adim)
          : el("p", {metin: "Bütün paketler tamamlandı."}),
      ]);
    },
    ana({emir, ozel}) {
      if (!ozel.paket || emir.erp_iptal) return {bitir: true};
      return {etiket: "Tamamla: " + ozel.paket.adimlar[ozel.siradaki_adim - 1],
        yol: "/api/v2/paketleme/adim", govde: {paket: ozel.paket.no, adim: ozel.siradaki_adim}};
    },
  },
};

const ekran = ekranlar[istasyon];
if (ekran) {
  document.getElementById("baslik").textContent = ekran.baslik;
  document.title = ekran.baslik + " · MES";
  izin.hidden = istasyon !== "kesim";
  istasyonKiosku({istasyon, kap: document.getElementById("ortak"), icerik, ...ekran});
} else {
  document.getElementById("baslik").textContent = "Bu istasyonun ayrı ekranı var";
}
