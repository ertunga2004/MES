# Atölye ERPNext kurulumu

Atölye ERPNext, `atolye-erpnext` adlı ayrı Docker Compose projesinde çalışır. Web arayüzü bu bilgisayardan `http://127.0.0.1:8081` adresiyle açılır. Compose dosyası [frappe_docker `d2593e8`](https://github.com/frappe/frappe_docker/blob/d2593e8/pwd.yml) sürümünden alınmıştır ve `frappe/erpnext:v16.62.0` imajını kullanır.

## İlk kurulum

Windows’ta Docker Desktop’ı WSL2 arka ucuyla çalıştırın. Docker Desktop’ı yeni kurduysanız terminali yeniden açın. macOS’ta işlemcinize uygun Docker Desktop sürümünü kullanın. Bilgisayarda en az 8 GB RAM ve 10 GB boş disk alanı olmalı. Komutları MES reposunun kökünde çalıştırın.

Windows PowerShell:

```powershell
if (-not (Test-Path -LiteralPath erpnext/.env)) {
    Copy-Item -LiteralPath erpnext/.env.example -Destination erpnext/.env
}
```

macOS:

```sh
if [ ! -e erpnext/.env ]; then
  cp erpnext/.env.example erpnext/.env
fi
```

`erpnext/.env` dosyasında `ATL_ADMIN_PASSWORD` ve `ATL_DB_ROOT_PASSWORD` için iki farklı güçlü parola belirleyin. İlk değer web arayüzündeki `Administrator` hesabına, ikincisi yalnız MariaDB yönetimine aittir. `.env` Git tarafından yoksayılır. İlk kurulum parolalarını sonraki başlatmalarda da kullanın.

İki parolayı da **tek tırnak** içinde yazın. Docker Compose tek tırnak içindeki `$VAR` ve `${VAR}` ifadelerini olduğu gibi okur. Aşağıdaki `...` alanlarını kendi parolalarınızla değiştirin.

```dotenv
ATL_ADMIN_PASSWORD='...'
ATL_DB_ROOT_PASSWORD='...'
```

## Başlatma ve durum

Docker Desktop çalışırken her iki işletim sisteminde aynı komutları kullanın:

```sh
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env config --quiet
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env pull --policy missing
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env up -d --pull never
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env ps -a
docker compose ls
```

`pull --policy missing`, eksik imajları indirir ve servislerin kullandığı ortak ERPNext imajını tek seferde hazırlar. İlk başlatmada `create-site` yaklaşık beş dakika sürebilir. `ps -a` çıktısında tek seferlik `create-site` işleminin `Exited (0)` olduğunu ve `docker compose ls` çıktısında `atolye-erpnext` projesinin göründüğünü kontrol edin. Gerekirse `create-site` günlüklerini bu komutla inceleyin:

```sh
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env logs --tail 50 create-site
```

Windows PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8081/api/method/ping
```

macOS:

```sh
curl -fsS http://127.0.0.1:8081/api/method/ping
```

Ping yanıtında `pong` göründüğünde `http://127.0.0.1:8081` adresinde `Administrator` ve `ATL_ADMIN_PASSWORD` değeriyle oturum açın.

## Atölye örnek verileri

ERPNext çalışırken, MES deposunun kökünden önce şirketi, sonra hat verilerini kurun. Betikler parolayı terminal oturumundaki `ATL_ADMIN_PASSWORD` değişkeninden okur. İki betiği tekrar çalıştırdığınızda mevcut kayıtları tanır. `MES-TEST` açıklamalı emir B3.7 canlı denemesi için ayrılmıştır.

Windows PowerShell:

```powershell
$env:ATL_ADMIN_PASSWORD = (Get-Credential -UserName Administrator -Message 'Yerel Atölye ERPNext').GetNetworkCredential().Password
.venv\Scripts\python.exe erpnext/seed/01_kurulum_sihirbazi.py
if ($LASTEXITCODE -eq 0) { .venv\Scripts\python.exe erpnext/seed/03_seed_atolye_hatti.py }
Remove-Item Env:\ATL_ADMIN_PASSWORD
```

macOS (zsh veya Bash):

```sh
printf 'Yerel Atölye ERPNext parolası: '
IFS= read -rs ATL_ADMIN_PASSWORD
printf '\n'
export ATL_ADMIN_PASSWORD
.venv/bin/python erpnext/seed/01_kurulum_sihirbazi.py && .venv/bin/python erpnext/seed/03_seed_atolye_hatti.py
unset ATL_ADMIN_PASSWORD
```

## Durdurma

```sh
docker compose -p atolye-erpnext -f erpnext/pwd.yml --env-file erpnext/.env stop
```

## MES'te ERPNext iş emri kaynağı

Yoklama için ERPNext kullanıcısının Work Order ve BOM okuma yetkisi olmalı. Anahtar çiftini Git dışında tutulan `erpnext/.env` dosyasında `ATL_API_KEY` ve `ATL_API_SECRET` olarak saklayın. MES aynı değişkenler süreç ortamında tanımlıysa onları okur. Yerel dosyadaki anahtarlar yalnızca yerel ERPNext adresi için kullanılır.

`GET /api/v2/erpnext` son yoklamayı ve bağlantı durumunu gösterir. ERPNext kipinde paneldeki **İş emirlerini yeniden yükle** seçeneğini kullanmayın. Bu seçenek bekleyen ERPNext emirlerinin üzerine dosya kuyruğunu yükler.

Paket emirlerini çalışan yerel MES'e eklemek için repo kökünden aşağıdaki komutu çalıştırın. Betik mevcut kuyruğu korur.

```text
python tools/paket_emri_yukle.py
```

`stop` proje verilerini korur. Tekrar açmak için `up -d --pull never` komutunu kullanın. Ertunga’nın bilgisayarında Super MES ERPNext’ini yalnız Ertunga durdurur ve başlatır.
