# B3.8 · Windows masa provası

19 Aralık 2026 · Windows · `MES Web.cmd demo erp` · yerel Atölye ERPNext 8081. İzole Demo kayıtlarıyla sahte giyotin ve Mega kullanıldı. Giyotin simülatörü MES’in otomatik iznini aldı.

| Deneme | Doğrulanan sonuç |
| --- | --- |
| Üretim emri | `MFG-WO-2026-00008`, üç kırmızı kutu hedefi |
| Kesim ve bantlama | 7 kesim, 1 fazla bant, 3 teslim edilen kutu |
| Renk ayırma | İki kırmızı kutu onaylandı. Mavi çıkan kutu hurdaya ayrıldı. |
| ERPNext geri yazımı | `MAT-STE-2026-00005`, onaylı tek `Manufacture`, 2 iyi kutu. Emir `Closed`. |
| Tekrar gönderim | Aynı bildirim yeni geçici outbox üzerinden tekrar işlendi. ERPNext’teki stok kaydı sayısı 1 kaldı. |
| İptal emri | `MFG-WO-2026-00009` aktifken ERPNext’te iptal edildi. Kesim ve bantlama tabletlerinde iptal uyarısı görüldü. Bu emirde stok kaydı sıfır. |

Excel `1_Olay_Logu`, üretim emri için üç olay 47 içeriyor.

| Operasyon | Adet | Fazla |
| --- | ---: | ---: |
| Kesim | 7 | 1 |
| Bantlama | 3 | 0 |
| Renk Ayirma | 2 | 0 |

İlk koşudaki Demo çalışma kitabı kapanışta bozuldu. Tekrar koşusunda ayrı örnek emirler kullanıldı ve bu tablolar çalışma kitabı açıkken alınan kopyadan doğrulandı.

Mac koşusu Zehra’nın kendi ortamında ayrıca kaydedilecek. [B3.8 görev ve eşgüdüm kaydı](https://github.com/ertunga2004/MES/issues/43#issuecomment-7870789299)
