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
