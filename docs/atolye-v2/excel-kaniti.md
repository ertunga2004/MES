# B2.5 eksik kapama ve Excel kanıtı

15 Aralık 2026, Windows Demo. Yalıtılmış yerel MES'te sahte giyotin ve Mega kullanıldı. Excel olayları kapanıştan sonra alınan `B2.5-Excel-kaniti.xlsx` kopyasının `1_Olay_Logu` sayfasından okundu.

## Renk uyuşmazlığı

`WO-DEMO-MAVI2-KALITE` emrinde iki mavi kutu için beş kesim yapıldı. Tablet, mavi çıkan `K001` kutusunu onayladı ve kırmızı çıkan `K002` kutusu için hurda kabı uyarısını gösterdi. Operatör onayından sonra emir bir iyi kutuyla kapandı.

| Excel sırası | Doğrulanan kayıt |
| --- | --- |
| 46 → 5 × (42 → 43 → 40) → 47 | Kesim, `adet=5`, `fazla=1` |
| 46 → 2 × (50 → 51 → 51 → 51 → 41) → 47 | Bantlama, iki kutu kimliğiyle `adet=2` |
| 48 → 49 → 47 | `K001` mavi onay, `K002` kırmızı hurda, Renk Ayırma `adet=1` |

İlk emirdeki 32 olay beklenen sırada. `notes` alanı iki kutunun kimliğini, okunan kırmızı rengi ve beklenen mavi rengi içeriyor. Kesim fazlası her iki prova emrinde de birer mavi bant ve son Demo durumunda mavi ara stok iki bant.

## Kayıp kutu

`WO-DEMO-MAVI2-KAYIP` emrinde iki kutu teslim edildi ve yalnız `K001` konveyör sonucu aldı. Düğme teslimden önce görünmedi. “Konveyör boş mu?” sorusu iptal edildiğinde hiç kayıp isteği gönderilmedi. Onay sonrası tek istek `K002` için `49` olayını `okunan=yok` değeriyle yazdı, eksik kapama düğmesi açıldı ve emir bir iyi kutuyla kapandı.

İptal edilmiş bir emrin API denemesinde, tek kutu teslim edilmişken `kayip_acik` bantlama bitene kadar kapalı kaldı. Bantlama bitince kayıp açıldı ve kapanış izleyiciye bırakıldı.

## Prova dosyaları

- `B2.5-Excel-kaniti.xlsx` gerçek Demo çalışma kitabının kopyası
- `B2.5-Excel-olaylari.png` kopyadan okunan ilk 32 olayın görünümü
- `B2.5-hurda-tableti.png` hurda uyarısı ve eksik kapama düğmesi
- `B2.5-kapama-prova.webm` iki tablet, hurda ve kayıp kutu kapamaları
