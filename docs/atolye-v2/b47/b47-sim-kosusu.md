# B4.7 · AnyLogic ile SİM koşusu

Koşu 21 Aralık 2026 gecesi Ertunga'nın Windows bilgisayarında (`C:\dev\atolye-mes-v2`, dal `atolye-mes-v2`, B4.1 ve B4.6 birleşmiş hâli) yapıldı. Gerçek hat, `logs/` ve gerçek ERPNext kullanılmadı.

## Zincir

AnyLogic modeli → `live/live-state.json` → `tools/sim_hat.py --izle --hazirla B46-ORNEK` → `sau/iot/sim/...` (broker.emqx.io) → SİM MES (`MES Web.cmd sim`, 8090, `logs/sim/`).

| Adım | Sonuç |
| --- | --- |
| `python -B -m mes_web.prepare_anylogic simulation/anylogic/Excel_Test_Konveyor.alp --desktop` | `AnyLogic export ready`, çıkış kodu 0 (AnyLogic komut satırıyla Java dışa aktarımı, `javac` ile `MesEngineBridge`) |
| Motor, `MesEngineBridge` ile başsız çalıştırıldı (hız 10, senaryo `T01`, mod `TEST`) | `TAMAMLANDI / K:1 M:0 S:0`, `KESIM_BASLADI`, `KESIM_BITTI`, `KAMERA_BITIS`, `ROBOT_BIRAKTI`, `DEPOLANDI`, `PAKETLENDI` olayları |
| SİM MES `B46-ORNEK` emri | kesim `adet 1`, emir `pending_approval`, kiosk onayıyla (`accept-active`) kapandı |
| Giyotin | `/api/v2/giyotin`: `izin true`, `n 1`, `boot SIMHAT-...`; Excel'de olay 42, 43 ve 40 |
| Konveyör | Excel'de `queue_enq`, `pick_released`, `pickplace_done` (kırmızı, aynı `ITEM_ID`) |
| İkiz | `http://127.0.0.1:8090/ikiz` sağ üstte **SİM** rozeti, Sayaç 1 ([ekran görüntüsü](ikiz-sim-rozeti.png)) |
| ERPNext | SİM kipinde yoklama ve bildirim kapalı |

Koşu sonunda SİM MES, `sim_hat` ve AnyLogic süreçleri kapatıldı, geçici `B46-ORNEK.json` ve `.local/` silindi.

## K14 yanıtı: lisans ve `live-state.json`

- **Lisans:** Bu bilgisayarda **AnyLogic 8.9 Professional** (`8.9.8`) kurulu. Java dışa aktarımı çalıştı; bu işlev yalnız Professional sürümde vardır. Dışa aktarılan model çalışırken lisans penceresi açmadı. **Lisansın türü (akademik, ticari, adlandırılmış kullanıcı) kurulum dosyalarından okunamadı.** Ertunga AnyLogic'te Help → About ile türü teyit edip bu satıra yazacak: `Lisans türü: ____`.
- **`live-state.json` yeterli mi:** Evet. `KAMERA_BITIS`, `ROBOT_BIRAKTI`, `KESIM_BASLADI` ve `KESIM_BITTI` olayları Mega ve giyotin cümlelerini üretmeye yetti (`sim_hat.py`). Kareler `tests/test_sim_hat.py` ve bu koşuyla doğrulandı.

## Sınırlar

- Tek kutulu `T01` koşusu. Karışık sıralı senaryolar (T07, T08) denenmedi.
- Koşu başsız yapıldı; AnyLogic arayüzünde (F5) elle koşu ayrıca denenmedi.
- Ortak broker kullanıldığı için eşzamanlı koşular birbirini görebilir.
