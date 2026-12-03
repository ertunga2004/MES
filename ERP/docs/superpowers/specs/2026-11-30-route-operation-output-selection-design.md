# Ürün Rotası Operasyon Çıktısı

Ürün rotası sayfasında her normal operasyon adımının çıktı kalemi seçilebilir olsun; buna son adım da dahildir. Örneğin çıktı `Kesilmiş Mavi Bant` seçilebilsin.

Bugün son adım rota mamulüne kilitleniyor ve sunucu doğrulaması da son çıktının rota mamulü olmasını şart koşuyor. Değişiklik, rota formunda son adım kilidini kaldırıp bu son eşitlik kontrolünü gevşetir. Çıktı yine aktif yarı mamul veya mamul olmalı; sonraki adım girdisi önceki adım çıktısını izlemeli. `PASS_THROUGH` adımında çıktı girdiye eşit ve kilitli kalmalı.

Yeni rotada varsayılan son çıktı seçili rota mamulüdür. Rota mamulü değişirse çıktı hâlâ önceki varsayılan değerdeyse yeni mamule geçer; kullanıcı özel bir çıktı seçmişse korunur. Yeni eklenen son adım seçili rota mamulüyle başlar.

Kapsam yalnız `/routes` editörü ve rota sunucu doğrulamasıdır. BOM, iş emri ve MES uygulama kodu değişmez.
