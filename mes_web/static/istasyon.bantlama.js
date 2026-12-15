const panel = document.getElementById("bantlama-panel");

if (panel && location.pathname.split("/").filter(Boolean).pop() === "bantlama") {
  const find = name => panel.querySelector("#bantlama-" + name);
  const adimlar = find("adimlar");
  const basla = find("basla");
  const bitir = find("bitir");
  const hata = find("hata");
  const renkler = {red: "kırmızı", yellow: "sarı", blue: "mavi"};
  const hatalar = {
    ACIK_KUTU: "Önce açık kutuyu tamamlayın.",
    ADIM_SIRASI: "Sıradaki adımı seçin.",
    BANT_YOK: "Yeni kutu için yeterli bant yok.",
    ERP_IPTAL: "İş emri ERPNext’te iptal edildi.",
    KESIM_BITMEDI: "Önce kesimi tamamlayın.",
    VARDIYA_KAPALI: "Önce vardiyayı açın.",
  };
  let istasyon = null;
  let bantlama = null;
  let gonderiliyor = false;
  let tur = 0;

  function uyar(element, message) {
    element.textContent = message;
    element.hidden = !message;
  }

  function goster() {
    const emir = istasyon?.progress.order;
    const satir = emir?.istasyonlar.bantlama;
    const ayniEmir = Boolean(emir && bantlama?.order_id === emir.order_id);
    const kullanilabilir = ayniEmir && !gonderiliyor;
    const kutu = ayniEmir ? bantlama.aktif_kutu : null;
    const siradaki = kullanilabilir ? bantlama.siradaki_adim : null;
    const stok = istasyon?.progress.ara_stok || {};
    const renk = renkler[emir?.renk] || emir?.renk;
    find("kutu").textContent = kutu?.box_id || "—";
    find("kalan").textContent = ayniEmir ? bantlama.kalan_bant : "—";
    find("stok").textContent = Object.entries(renkler)
      .map(([key, ad]) => ad + " " + (stok[key] ?? 0)).join(" · ");
    uyar(find("stok-notu"), ayniEmir && bantlama.siradaki_adim === 2 && stok[emir.renk] > 0
      ? "Önce ara stoktaki " + renk + " bandı al." : "");

    if (bantlama?.adimlar && !adimlar.children.length) {
      bantlama.adimlar.forEach((ad, index) => {
        const li = document.createElement("li");
        const dugme = document.createElement("button");
        dugme.type = "button";
        dugme.dataset.adim = String(index + 1);
        dugme.textContent = (index + 1) + ". " + ad;
        li.append(dugme);
        adimlar.append(li);
      });
    }
    for (const dugme of adimlar.querySelectorAll("button")) {
      const mevcut = Number(dugme.dataset.adim) === siradaki;
      dugme.disabled = !mevcut;
      if (mevcut) dugme.setAttribute("aria-current", "step");
      else dugme.removeAttribute("aria-current");
    }

    basla.disabled = !kullanilabilir || !istasyon.vardiya_acik || emir.erp_iptal ||
      emir.istasyonlar.kesim?.durum !== "bitti" || satir?.durum !== "bekliyor";
    bitir.disabled = !kullanilabilir || !satir?.bitir_acik || Boolean(kutu);
  }

  async function getir(url) {
    const response = await fetch(url, {cache: "no-store"});
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  }

  async function yenile() {
    const kimlik = ++tur;
    const [table, bant] = await Promise.allSettled([
      getir("/api/v2/istasyonlar"),
      getir("/api/v2/bantlama"),
    ]);
    if (kimlik !== tur) return;
    istasyon = table.status === "fulfilled" ? table.value : null;
    bantlama = bant.status === "fulfilled" ? bant.value : null;
    if (istasyon && !bantlama) {
      hata.dataset.baglanti = "kesik";
      uyar(hata, "Bantlama durumuna ulaşılamıyor.");
    } else if (hata.dataset.baglanti === "kesik") {
      delete hata.dataset.baglanti;
      uyar(hata, "");
    }
    goster();
  }

  async function gonder(url, payload) {
    if (gonderiliyor) return;
    gonderiliyor = true;
    uyar(hata, "");
    goster();
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...payload, device_id: "tablet-bantlama", request_id: window.istekKimligi()}),
      });
      if (!res.ok) {
        const {detail} = await res.json();
        uyar(hata, hatalar[detail] || "Bantlama işlemi tamamlanamadı.");
      } else {
        bantlama = null;
      }
    } catch {
      uyar(hata, "İşlem için MES’e ulaşılamadı.");
    } finally {
      await yenile();
      gonderiliyor = false;
      goster();
    }
  }

  adimlar.addEventListener("click", event => {
    const dugme = event.target.closest("button[data-adim]");
    if (dugme && !dugme.disabled) gonder("/api/v2/bantlama/adim", {adim: Number(dugme.dataset.adim)});
  });
  basla.addEventListener("click", () => gonder("/api/v2/istasyonlar/bantlama/basla", {}));
  bitir.addEventListener("click", () => gonder("/api/v2/istasyonlar/bantlama/bitir", {}));
  document.getElementById("basla").parentElement.hidden = true;
  panel.hidden = false;

  async function yokla() {
    await yenile();
    setTimeout(yokla, 2000);
  }
  yokla();
}
