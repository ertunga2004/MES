# AI Guide

Bu belge, repo uzerinde calisan ekip uyelerinin ChatGPT, Codex, Claude veya benzeri araclara daha dogru baglam vermesini saglar. Amac, AI'nin eski CSV merkezli varsayimlara kaymasini engellemektir. Ajanlarin uymasi gereken kurallar (tek baslatici, kilitli dosyalar, test komutu) repo kokundeki [AGENTS.md](../AGENTS.md) dosyasindadir.

## Atolye v2 (bu dal)

Ogrenci isinin plani ve sirasi `docs/atolye-v2/` altindadir; kurallar kokteki `AGENTS.md`'de. Yapay zeka araci bir karta baslamadan once ilgili karti okur, yalniz kartin "Dokun" listesine dokunur ve kartin "AI'ye ekle" satirina uyar. Atolye v2'de renk uyusmazligi artik hurda karari uretir (B2.8); asagidaki "tamamlanan urun good" maddesi cekirdegin bugunku davranisidir.

## Repo Icin Kisa Baglam

- ana uygulama katmani `mes_web/` altindadir
- fiziksel kontrol otoritesi `mega.cpp` tarafindadir
- MQTT bridge `esp32.cpp` tarafindadir
- workbook ve OEE runtime backend tarafinda uretilir
- Node-RED kullanilmiyor ve bu repoda yok

## AI'ye Verilmesi Gereken Temel Gercekler

- MQTT root'u `sau/iot/mega/konveyor/` olarak kalir
- `PICKPLACE_DONE` tamamlanan urun anlamina gelir
- tamamlanan urun varsayilan olarak `good` kabul edilir
- kalite override dashboard ve kiosk uzerinde aktif olarak vardir
- kiosk sadece son 5 tamamlanan urun icin quality override yapar
- `Ariza Bildir`, manuel fault ile birlikte teknisyen cagrisi acar
- teknisyen ekrani `acknowledge/resolve` ile cevap, giderme ve toplam sureleri backend state'e yazar
- `__reset_counts__` artik Mega'ya gitmez, backend icinde yerel calisir
- OEE aktif vardiya olmadan baslamaz
- sistem acildiginda onceki vardiya otomatik acik gelmez
- dahili sure alani birincil olarak ms tutulur
- birincil kalici veri siniri CSV degil, workbook'tur

## AI'den Beklenen Varsayimlar

- yeni ekran veya veri akisi onerirken `mes_web` hedeflenmelidir
- dashboard kontrati bozulmamali, mevcut snapshot alanlari korunmalidir
- operator kiosk ve teknisyen snapshot kontratlari ayri tutulmalidir
- Mega tarafina yeni karar otoritesi yuklenmemelidir
- vision verisi yardimci ve pasif katman olarak ele alinmalidir
- workbook sheet yapisi entegrasyon siniri oldugu icin keyfi degistirilmemelidir

## Kaynak Onceligi

- kod degisikligi, test veya runtime davranisi icin nihai kaynak repo dosyalari ve testlerdir
- harici not veya ozet (NotebookLM, sohbet gecmisi vb.) kod kararina dayanak yapilacaksa ilgili kaynak dosya repoda ayrica okunmalidir

## AI'nin Yapmamasi Gerekenler

- MQTT root'unu degistirmek
- Mega tarafina keyfi yeni komut eklemek
- workbook'u gecici bir CSV turevi gibi yorumlamak
- OEE hesabini aktif vardiya disinda baslatmak

## Faydali Prompt Ornekleri

- "`mes_web` icinde yeni kiosk davranisi ekle, mevcut dashboard snapshot kontratini bozma."
- "`mes_web` icinde teknisyen cagri akisini genislet, mevcut kiosk snapshot kontratini bozma."
- "Workbook sheet yapisini koruyarak yeni alanlari projector tarafinda doldur."
- "OEE hesabini `PICKPLACE_DONE`, maintenance ve fault olaylarina gore backend tarafinda guncelle."

## Yanlis Prompt Ornekleri

- "CSV uretelim, sonra belki Excel'e doneriz."
- "Vision karari Mega kararinin yerini alsin."
- "Vardiya acik olmasa da OEE sayimi baslasin."

## Dokuman Onceligi

Bir AI aracina repo baglami verilirken su belgeler once okunmalidir:

1. [AGENTS.md](../AGENTS.md) (repo kokundeki proje kurallari)
2. [README.md](../README.md) (repo kokundeki genel bakis)
3. [architecture.md](architecture.md)
4. [data-model.md](data-model.md)
5. [SYSTEM_FLOW.md](SYSTEM_FLOW.md)
6. [mes_web/README.md](../mes_web/README.md)
7. [mqtt-topics.md](mqtt-topics.md)
