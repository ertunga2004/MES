# 23 Aralık saha testi: sonuç özeti

Kaynak: test günü adım kaydı (Ertunga gözetiminde, `fiziksel` ve `fiziksel erp`). Değerler durum dosyası, MQTT kaydı ve ERPNext API okumalarındandır; "beyan" yazanlar yalnız öğrenci gözlemidir. ERP koşuları `b41b734` üzerinde yapıldı (466 test OK).

## Konveyör Ek A
7 madde geçti, 2.3 sapmayla kabul (Mega açılışında `HOME_DONE` ve `STATUS=READY` satırları panele ulaşmadı). 10/10 değil. Panel görüntüsü ve imza bu kayıtta yok.

## Uçtan uca koşular
| Emir | Kesim | Kalite | Kapanış | ERPNext |
|---|---|---|---|---|
| `MFG-WO-2026-00001` kırmızı | 6 (istenen fazla kesim yapılmadı) | 2 onay, 1 hurda | eksik kapatıldı (2/3) | `Closed`, tek Manufacture `MAT-STE-2026-00002`, miktar 2 |
| `MFG-WO-2026-00002` sarı | 6 | 3 onay | tamam | `Completed`, `MAT-STE-2026-00003`, miktar 3 |
| `MFG-WO-2026-00003` mavi | 6 | 3 onay | tamam | `Completed`, `MAT-STE-2026-00004`, miktar 3 |
| `MFG-WO-2026-00005` kırmızı | 7 (6 + 1 fazla) | 2 onay, 1 hurda | eksik kapatıldı | `Closed`, üretilen 2 |

## Diğer
- Kutu izleme (B2.4): `K001` kesim → bantlama → onay; `K003` hurda (okunan mavi, beklenen kırmızı).
- Paketleme: `WO-PKT-RED-001` 1/1, GOOD, 7,6 sn; ERPNext'e yeni kayıt gitmedi.
- SİM: 8090'da 143 satır oynatıldı, 4 kutu işlendi; gerçek konveyöre komut gitmedi, ERPNext kayıt sayısı değişmedi.
- Tek tuşla ve iş bitiminden sonra iki elle basışta giyotin hareket etmedi (beyan).
