# Fiziksel hat MQTT profili

Atölye MES ve Konveyör ESP32, `main@19d1e2b` ile uyumlu olarak `broker.emqx.io:1883` kullanır. Bu proje profili kullanıcı adı ve parola gerektirmez. Normal `Baslaticilar/Atolye MES.cmd` başlatıcısı MES’in bu MQTT varsayılanlarını kullanır. `MES_WEB_COMMAND_MODE=read_only` veya `MES_WEB_PUBLISH_ENABLED=0` ile yalnız telemetri izlenir.

Konveyörün konu kökü `sau/iot/mega/konveyor`. ESP32, Mega’nın seri durum ve log satırlarını `BRIDGE_SEQ` ve `BRIDGE_RX_MS` ile aktarır. `BRIDGE_RX_MS`, ESP32’nin seri alım anındaki çalışma süresidir. MES canlı ve boş köprü kuyruğunu gördükten sonra yeni Mega durumu ister. Komut teyidi için eşleşen Mega komut kaydı ve daha yeni durum gerekir. Başlat teyidi otomatik modu, Durdur teyidi manuel modu ve durmuş bandı gösterir. Bant durumu ekranda ayrı gösterilir.

Giyotin aynı broker’ı `sau/iot/giyotin` konularıyla kullanır. `MES_WEB_GIYOTIN_PROTOCOL4_ENABLED` varsayılan olarak kapalıdır. Kullanılan Nano derleme hedefi ve izin zinciri saha kabulünde doğrulanır.

Konveyör ve Giyotin yazılım doğrulaması için `Baslaticilar/Atolye MES.cmd --test-mqtt` sahte MQTT istemcisiyle çalışır.
