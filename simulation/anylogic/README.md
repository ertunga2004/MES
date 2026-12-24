# AnyLogic konveyör simülasyonu

Bu paket MES ile kullanılan konveyör modelini, Paketleme akışını ve iki Giyotin durum göstergesini içerir. Model AnyLogic **8.9.8 Professional** ile doğrulandı.

`Excel_Test_Konveyor.alp` ile `AnyLogic_Test_Plani.xlsx`, `uretim_modu.txt` ve `senaryo.txt` dosyalarını aynı klasörde tutun. Modeli düzenlemek için AnyLogic’te **File → Open model** ile `.alp` dosyasını açın.

## Windows’ta çalıştırma

Depoyu indirdikten sonra PowerShell’de depo kökünden çalıştırın. Hazırlık komutu modeli ve Excel dosyasını yeni bilgisayarın yollarını kullanacak şekilde `.local` altında kopyalar ve MES için Java dışa aktarımını hazırlar.

```powershell
python -B -m mes_web.prepare_anylogic simulation/anylogic/Excel_Test_Konveyor.alp --desktop
```

AnyLogic farklı bir klasöre kuruluysa komuta `--installation 'C:/AnyLogic kurulum klasörü'` ekleyin.

Komutun yazdığı `AnyLogic export ready` klasöründeki `model/Excel_Test_Konveyor.alp` dosyasını AnyLogic’te açın. **Projects → Simulation → Run (F5)** ile simülasyonu çalıştırın. Varsayılan mod sürekli akıştır (`SUREKLI`). Üç kutulu T07 senaryosunu çalıştırmak için `.local/anylogic-mqtt/desktop/uretim_modu.txt` dosyasına `TEST` yazın ve `senaryo.txt` değerini `T07` olarak bırakın.

MES’te simülasyonu izlemek ve yönetmek için [AnyLogic MQTT kurulum adımlarını](../../mes_web/README.md) izleyin.

## B4.6 SİM MES

AnyLogic gerektirmeyen örnek koşu: SİM'i `"Baslaticilar/MES Web.command" sim` (macOS) veya
`"Baslaticilar\MES Web.cmd" sim` (Windows) ile açın. `http://127.0.0.1:8090/` panelindeki **Is Emirleri**
sekmesinde örnek emirler yoksa yeniden yükleyin. Sonra depo kökünden çalıştırın:

```sh
python tools/sim_hat.py simulation/anylogic/ornek/kareler-3-kutu.json --hazirla ORNEK-KRM-001 --hiz 5
```

`--hazirla` emri giyotin ve bantlamadan geçirir, konveyörde başlatır ve kutuları o anda gönderir.
AnyLogic kutu başına bir kesim yolladığı için araç her kesimi iki bant sayar. Kalan adımlar sizindir:
`http://127.0.0.1:8090/kiosk/konveyor` ekranında **İşi bitir**, ardından
`http://127.0.0.1:8090/istasyon/paketleme` ekranında paketleme. İkiz: `http://127.0.0.1:8090/ikiz`.
Yalnız dönüşümü incelemek için `--kuru` kullanın. Bu önizleme izni açık varsayar.

AnyLogic koşusunu canlı takip etmek için simülasyon başlamadan önce koşuya ait
`live/live-state.json` yolunu araca verin.

```sh
python tools/sim_hat.py DOSYA_YOLU/live/live-state.json --izle --hazirla EMIR_ID
```

Araç, aynı koşunun tekrarlanan karelerini atlar. AnyLogic yalnız son 512 olayı tuttuğu için
olay sırası koparsa aktarım durur. `--izle` modunda yarım kalan kare için devam kaydı
tutulmaz. Kesintiden sonra yeni bir AnyLogic koşusu ve temiz bir SİM emriyle başlayın.
`KAMERA_BITIS` olayı kuyruğa girişi, `ROBOT_BIRAKTI` bırakma ve tamamlamayı üretir.
Kesim başlangıcı `BTN` ve `DOWN`, çevrim sonu `UP` üretir. Yeni çevrim için taze SİM
`IZIN|1|wo=EMIR_ID` gerekir. Çevrim sonu `STATE` mesajı, çevrimin başladığı emri taşır. MES,
kesim kaydını açarken aktif emri aynı kilit altında denetler. Emir değişmişse olay 40
başlangıç emrine sayılmadı olarak kaydedilir. İzin kapanırsa başlamış çevrim tamamlanır.
SİM MES verileri `logs/sim/` altında, MQTT trafiği `sau/iot/sim/` altındadır.

SİM MES, kesimi tamamlanmış çevrimin `STATE` mesajıyla sayar. Aktarım çalışırken
araç, yeni çevrim başlayana kadar bu durumu yaklaşık her saniye tekrar gönderir.
Bir mesaj kaybolursa sonraki tekrar kesimin sayılmasını sağlar. Tamamlanma mesajı
ve tekrarları art arda kaybolursa ya da ilk tekrar gönderilmeden yeni çevrim
başlarsa bir kesim eksik sayılabilir. Ortak broker üzerindeki tek emirli örnek
koşu için bu sınır kabul edilmiştir.
