# FERP JSON Contract

Bu dokuman MES ile FERP arasindaki JSON sozlesmesini tarif eder. UI dili MES olarak kalir; dis JSON, import/export ve entegrasyon dokumantasyonu FERP object + label diliyle calisir.

## Tek Kaynak

- Label kaynagi: `README/ferp_labels.xlsx`
- Registry kodu: `mes_web/ferp_labels.py`
- Excel okunamazsa registry fonksiyonlari acik hata doner.
- Import akisi registry hatasinda is emrini dusurmez; response icinde warning doner.
- Export akisi kapanisi geri almaz; dosya yazma veya registry hatasi `ferp_export.status = error` veya export warnings icinde gorunur.

## Kapsam

Ilk kapsam bu FERP object kodlariyla sinirlidir:

- Uretim Yonetimi: `mym4104`, `mym4004`, `mym4008`, `mym4009`, `mym4043`, `mym4086`
- Malzeme Yonetimi: `mym2008`, `mym2010`, `mym2056`

## Registry API

Kod ici yardimcilar:

- `get_labels_for_object(object_code)`
- `find_label(object_code, label_code)`
- `require_label(object_code, label_code)`
- `validate_label_payload(object_code, payload)`

`validate_label_payload` ciktisi:

```json
{
  "valid": false,
  "known_labels": ["lblMMFB0_NUMBER"],
  "unknown_labels": ["lblUNKNOWN"],
  "missing_required_labels": ["lblMMFB0_QTY"],
  "warnings": ["FERP_UNKNOWN_LABELS: lblUNKNOWN"]
}
```

## Label-First Import

Public import JSON FERP label-first payload kabul eder. Bu payload MES runtime state icindeki normalize alanlara cevrilir; runtime tamamen `lbl...` alanlarina tasinmaz.

Varsayilan FERP import klasoru:

```text
mes_web/ferp_import/
```

Dashboard reload ve uygulama startup yuklemesi varsayilan olarak bu klasordeki en guncel `.json` dosyasini okur. Gerekirse `MES_WEB_WORK_ORDERS_DIR` veya `MES_WEB_FERP_IMPORT_DIR` ile kaynak klasor override edilebilir.

```json
{
  "orders": [
    {
      "ferp_object": "mym4004",
      "ferp_screen": "Is Emirleri",
      "ferp_labels": {
        "lblMMFB0_NUMBER": "WO-FERP-001",
        "lblMMFB0_DATE": "2026-04-27",
        "lblMMFB0_QTY": 3,
        "lblMTM00_CODE": "FIN-RED",
        "lblMTM00_NAME": "Finished Red",
        "lblMUNT0_CODE": "AD",
        "lblMMFB4_TIME": 15
      }
    }
  ],
  "replace_existing": true
}
```

Mevcut MES canonical input sekli korunur. Bilinmeyen label importu patlatmaz; response icinde `warnings` olarak doner.

### Atölye istasyon emirleri

Pilot için mevcut `orders` listesindeki ana emre `station_orders` eklenebilir. ERP her istasyon işini ayrı ve kalıcı bir kimlikle gönderir. Aşağıdaki örnekte bir kutu için iki bant parçası kesilir.

```json
{
  "replace_existing": false,
  "orders": [
    {
      "order_id": "ATOLYE-001",
      "stock_code": "KUTU-MAVI",
      "product_color": "blue",
      "quantity": 1,
      "unit": "adet",
      "station_orders": [
        {"station_code": "giyotin", "station_order_id": "ATOLYE-001-KES", "target_qty": 2, "unit": "adet"},
        {"station_code": "bantlama", "station_order_id": "ATOLYE-001-BNT", "target_qty": 1, "unit": "adet"},
        {"station_code": "konveyor", "station_order_id": "ATOLYE-001-KNV", "target_qty": 1, "unit": "adet"},
        {"station_code": "paketleme", "station_order_id": "ATOLYE-001-PKT", "target_qty": 1, "unit": "adet"}
      ]
    }
  ]
}
```

İstasyon emirlerini ana emir başlamadan önce aktarın. Aynı rota yeniden gönderilebilir. Fiziksel bant uygulamasının istasyon kodu `bantlama`dır. Üretim tabletleri rotadaki dört istasyon iş emrini bekler. MES, doğrulanmış kesim, boş kutu tüketimi ve bantlama kayıtlarını `1_Olay_Logu` sayfasında `event_uid`, `production_order_id`, `station_order_id`, `station_code`, `quantity` ve `unit` alanlarıyla gösterir.

Yeni emirde eski `kaplama` kodu gönderilirse MES `STATION_ORDER_USE_BANTLAMA` yanıtını verir. Önceden kaydedilmiş emirlerin istasyon kimlikleri ve geçmiş kayıtları korunur.

Dört istasyonlu rotada sağlam kutu Bantlama’dan Konveyör’ün teslim kuyruğuna geçer. Operatör kutuyu sensörün `ITEM_ID` ve `MEASURE_ID` çiftiyle eşleştirir. Aynı çifte ait `ROBOT|EVENT=RELEASED` ve uygun renk birlikte doğrulanınca Paketleme açılır. `1_Olay_Logu` sayfasında eşleşme, çıkış ve kapanış satırlarının `item_id` alanı MES kutu kodunu içerir. Bantlama satırının `notes` alanı kullanılan kesim olaylarının kimliklerini de taşır.

Paketleme operatörü koli kapanışını onayladığında MES iş emrini kapatır ve `pending` klasörüne `FERP_PAKETLEME_<kimlik>.json` yazar. Paket `ferp_mes_export.v1` zarfını kullanır. `station_flow` içinde her kutu için `event_type_code: "packing_closed"` olan bir satır bulunur. Bu satır `event_uid`, `production_order_id`, `station_order_id`, `item_id`, `measure_id`, `operator`, `quantity` ve `unit` alanlarını içerir. ERP dosyasındaki `event_uid` Excel’deki kapanış olayının kimliğidir. Kapanış tekrar gönderildiğinde aynı olay kimliği ve dosya adı kullanılır. Dosya MES’in aktarım için hazırladığı örnek kapanış kaydıdır. ERP kabulü ayrı bir doğrulama gerektirir.

Dosya yazımı başarısızsa Paketleme ekranındaki **ERP aktarımını tekrar dene** işlemi aynı paketle yazımı tekrarlar. MES, dosyayı oluşturduğunu kaydettikten sonra açılışta aynı paketi yeniden kuyruğa eklemez. Önceki sürümdeki veya yarıda kesilmiş aktarımın durumu belirsizse ekran sonucu doğrulamayı ister. ERP’den teslim onayı alma biçimi ortak entegrasyon sözleşmesinde belirlenecek.

## Export

Is emri operator onayi ile kapatildiktan sonra accept-active response semasi korunur ve sadece `ferp_export` alani eklenir.

Pending dosya yolu:

```text
logs/ferp_exports/pending/FERP_<order_id>_<timestamp>.json
```

Dosya adi guvenlidir: `order_id` sanitize edilir, timestamp dosya adina uygun uretilir, ayni ad varsa overwrite yapilmaz.

Export paket semasi:

```json
{
  "schema": "ferp_mes_export.v1",
  "source": {
    "system": "MES",
    "module_id": "konveyor_main"
  },
  "work_order": {
    "ferp_object": "mym4004",
    "ferp_screen": "Is Emirleri",
    "ferp_labels": {
      "lblMMFB0_NUMBER": "WO-FERP-001",
      "lblMMFB0_QTY": 3
    }
  },
  "station_flow": [],
  "ferp_documents": [],
  "quality_summary": {
    "GOOD": 1,
    "REWORK": 0,
    "SCRAP": 0,
    "TOTAL": 1
  },
  "warnings": []
}
```

## Istasyon Akisi

Export `station_flow` list/dict tabanlidir; yeni istasyon eklemek icin `mes_web/ferp_export.py` icindeki template genisletilir.

- `SENSOR-01`: hammadde girer, renk okuma sonrasi yari mamul cikar.
- `VISION-01`: yari mamul kalite izinden gecer.
- `ROBOT-01`: yari mamul girer, mamul cikar.

## Belge/Hareket Adaylari

Export bu FERP belge adaylarini uretir:

- `mym2010` Cikis Hareketleri: hammadde cikisi
- `mym2008` Giris Hareketleri: yari mamul ve mamul girisi
- `mym2056` Onayli Depo Transferleri: istasyon/depo/lokasyon arasi yari mamul hareketi

Kalite ayrimi:

- `GOOD`: mamul giris satiri
- `REWORK`: ayri rework/yari mamul satiri
- `SCRAP`: normal mamul girisinden ayri fire/hurda satiri

Malzeme hareket miktari icin FERP Excel kaynaginda net hareket satiri quantity label'i bulunmadigi icin satir miktari simdilik `qty` alaninda acik sekilde export edilir ve warning eklenir.
