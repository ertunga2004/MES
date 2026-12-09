import { showWorkspaceNavigation } from './workspace-navigation.mjs?v=4';

const workspace = document.querySelector('[data-workspace-content]');
const feedback = document.querySelector('#feedback');
const activationDialog = document.querySelector('#activate-order-dialog');
const activationForm = document.querySelector('#activate-order-form');
const titles = { line: 'Hat Durumu', 'work-orders': 'İş Emirleri', 'conveyor-colors': 'Kamera Kayıtları', stations: 'İstasyonlar',
  parameters: 'Parametreler', history: 'Geçmiş ve Tanılama', management: 'Yönetim' };
const requestedTab = new URLSearchParams(location.search).getAll('tab').at(-1);
const tab = Object.hasOwn(titles, requestedTab) ? requestedTab : 'line';
const orderStates = { active: 'Aktif', pending_approval: 'Kapanış onayı bekliyor', queued: 'Sırada', completed: 'MES üretimi kapandı' };
const erpStates = { pending: 'Teslim bekliyor', processed: 'Olaylar teslim edildi', error: 'Teslim uyarısı', unavailable: 'HTTP kaydı yok' };
const ferpStates = { queued: 'Dosya hazır', pending: 'Bekliyor', error: 'Hata', unknown: 'Bilinmiyor' };
const connectionStates = {
  online: 'Bağlı', offline: 'Bağlantı yok', reconnecting: 'Bağlantı yeniden kuruluyor', unknown: 'Güncel durum bekleniyor',
};
const devices = { mqtt: 'MQTT broker', esp32: 'Konveyör ESP32', mega: 'Mega', giyotin: 'Giyotin Nano' };
const unknown = 'Bilinmiyor';
let data;
let painted = '';
let busy = false;
let refreshTask;
let connectionLost = false;
let activation;

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

function when(value) {
  const date = value && new Date(value);
  return date && Number.isFinite(+date) ? date.toLocaleString('tr-TR') : '—';
}

function badge(label, tone = '') {
  return `<span class="status" data-tone="${esc(tone)}">${esc(label)}</span>`;
}

function orderText(order, empty) {
  return order ? `<strong>${esc(order.id)}</strong><span class="muted">${esc(order.name)}</span>` : esc(empty);
}

function renderLine(snapshot) {
  const { active, queue, flow, reason } = snapshot;
  const kioskUrls = new Map(snapshot.stations.map(station => [station.id, kioskUrl(snapshot, station)]));
  return `<div class="summary">
      <section class="card"><h2>Aktif iş emri</h2>${orderText(active, 'Açık emir yok.')}
        ${active ? `<p>İyi ${esc(active.good ?? '—')} · Hatalı ${esc(active.bad ?? '—')} · Kalan ${esc(active.remaining)}</p>` : ''}</section>
      <section class="card reason"><h2>Hat şu anda</h2><p>${esc(reason)}</p></section>
      <section class="card"><h2>Sıradaki iş</h2>${orderText(queue[0], 'Kuyruk boş.')}<p><a href="/?tab=work-orders">İş emirlerini aç</a></p></section>
    </div>
    <h2 class="section-title">Üretim akışı</h2>
    <div class="flow">${flow.map(station => `<section class="card"><h3>${esc(station.name)}</h3>
      ${badge(station.status, station.tone)}
      ${station.reason && (active || station.tone === 'blocked') ? `<p class="muted">${esc(station.reason)}</p>` : ''}
      <a href="${esc(kioskUrls.get(station.id))}" target="_blank" rel="noopener">${esc(station.name)} kiosku</a></section>`).join('')}</div>`;
}

function orderRow(order, controls = '') {
  return `<div class="order-row"><div>${orderText(order)}<span class="muted"> · ${esc(order.target)} hedef / ${esc(order.remaining)} kalan</span></div>
    <div class="actions">${badge(orderStates[order.status])}${badge(`ERP · ${erpStates[order.erp]}`, order.erp)}
    ${order.ferp ? badge(`FERP · ${ferpStates[order.ferp] ?? unknown}`) : ''}${controls}</div></div>`;
}

function renderOrders(snapshot) {
  const { active, queue, completed, pcMode } = snapshot;
  const rollback = active && snapshot.canRollbackActive
    ? `<button type="button" data-rollback-order="${esc(active.id)}">İş emrini geri al</button>` : '';
  const controls = (order, index) => [
    ['up', 'Yukarı', index === 0], ['down', 'Aşağı', index === queue.length - 1], ['first', 'Sıradaki yap', index === 0],
  ].map(([action, label, disabled]) => `<button type="button" data-move="${action}" data-order="${esc(order.id)}"
    aria-label="${esc(order.id)} · ${label}"${disabled ? ' disabled' : ''}>${label}</button>`).join('');
  const activationControl = order => !snapshot.orderActivationModule ? '' : order.activationReason
    ? `<span class="muted">${esc(order.activationReason)}</span>`
    : `<button type="button" data-activate-order="${esc(order.id)}" aria-label="Aktif iş emri yap · ${esc(order.id)}">Aktif iş emri yap</button>`;
  const localOrder = pcMode ? `<details id="local-order-entry"><summary>Yerel iş emri ekle</summary>
    <form id="local-order-form" class="local-order-fields">
      <label>Emir numarası <input name="orderId" maxlength="60" pattern="[A-Za-z0-9][A-Za-z0-9._\\-]*" required></label>
      <label>Stok kodu <input name="stockCode" maxlength="60" required></label>
      <label>Ürün adı <input name="stockName" maxlength="120" required></label>
      <label>Bant rengi <select name="color" required><option value="red">Kırmızı</option><option value="yellow">Sarı</option><option value="blue">Mavi</option></select></label>
      <label>Kutu adedi <input name="quantity" type="number" min="1" max="10000" required></label>
      <button type="submit">Kuyruğa ekle</button>
    </form>
    <p class="muted">Yerel emir MES kuyruğuna kaydedilir. ERP aktarım dosyası koli kapanışında hazırlanır.</p>
  </details>` : '';
  return `<section class="card"><h2 id="active-order-heading" tabindex="-1">Aktif iş emri</h2>${active ? orderRow(active,
    `${active.status === 'active' ? '' : badge('Aktif')}${rollback}`) : '<p>Açık emir yok.</p>'}</section>
    <h2 class="section-title">İş emri kuyruğu</h2><section class="card" aria-label="İş emri kuyruğu">
      ${queue.map((order, index) => orderRow(order, `${controls(order, index)}${activationControl(order)}`)).join('') || '<p>Kuyruk boş.</p>'}</section>
    ${localOrder}
    <details id="completed"><summary>MES’te kapananlar (${completed.length})</summary>
      ${completed.map(order => orderRow(order, activationControl(order))).join('') || '<p>MES’te kapanan emir yok.</p>'}</details>`;
}

function kioskUrl(snapshot, station) {
  return snapshot.pcMode ? `/operations/${station.id}` : station.url;
}

function renderStations(snapshot) {
  return `<details id="tablet-directory"><summary>Tablet bağlantıları ve önizlemeler</summary>
    <div class="cards">${snapshot.stations.map(station => `<section class="card"><h2>${esc(station.name)}</h2>
    <p class="muted">${esc(station.url)}</p><div class="actions">
      <a class="action" href="${esc(kioskUrl(snapshot, station))}" target="_blank" rel="noopener">Aç</a>
      <button type="button" data-copy="${esc(station.url)}" aria-label="${esc(station.name)} bağlantısını kopyala">Bağlantıyı kopyala</button>
      <a class="action" href="${esc(station.preview)}" target="_blank" rel="noopener">Önizle</a>
    </div></section>`).join('')}</div></details>
    <details id="advanced"><summary>Gelişmiş</summary>
      <p>İstasyon şablonu için taslak oluşturun, önizleyin veya yayınlayın.</p>
      <a class="action" href="/atolye-onizleme">Kiosk Tasarımcı</a></details>`;
}

function parameterRow(device, [label, key, format = String]) {
  const value = device.values?.[key];
  if (value == null || (Array.isArray(value) && !value.length)) {
    return `<dt>${esc(label)}</dt><dd class="muted">Veri yok</dd>`;
  }
  const fresh = device.field_fresh?.[key];
  return `<dt>${esc(label)}</dt><dd class="parameter-reading"><span>${esc(format(value))}</span>
    ${badge(fresh ? 'Güncel' : 'Güncel değil', fresh ? 'ready' : '')}</dd>`;
}

function renderParameters({ parameters }) {
  const degrees = value => `${value}°`;
  const milliseconds = value => `${value} ms`;
  const labels = { KIRMIZI: 'Kırmızı', SARI: 'Sarı', MAVI: 'Mavi' };
  const rows = [
    ['Giyotin', parameters.giyotin, [['Başlangıç açısı', 'home_angle', degrees], ['Çevrim açısı', 'cycle_angle', degrees],
      ['Komutlanan servo hızı', 'servo_speed_dps', value => `${value} °/s`]]],
    ['Konveyör', parameters.konveyor, [['Bant sürüş ayarı (PWM)', 'pwm', value => `${value} / 255`],
      ['Algılamadan duruşa ek süre', 'center_ms', milliseconds], ['Duruştan ölçüme bekleme', 'settle_ms', milliseconds],
      ['Ölçümden robot alma noktasına', 'travel_ms', milliseconds]]],
    ['Robot Kolu', parameters.robot, [...['S1', 'S2', 'S3', 'S4'].map(axis => [`${axis} bildirilen hedef açı`, axis, degrees]),
      ['Adım gecikmesi', 'step_us', value => `${value} µs`], ['Bobin tutma', 'step_hold', value => value ? 'Açık' : 'Kapalı'],
      ['Adım motoru hareketi', 'step_enabled', value => value ? 'Çalışıyor' : 'Duruyor']]],
    ['Renk Sensörü', parameters.color, [['Kalibrasyon profili', 'profiles', profiles => profiles.map(key => labels[key]).join(', ')],
      ['Hazır durumu', 'ready', value => value ? 'Hazır' : 'Hazır değil']]],
  ];
  return `<div class="cards">${rows.map(([title, device, fields]) => `<section class="card"><h2>${title}</h2>
      <p>${badge(device.online ? 'Bağlı' : 'Bağlantı yok')}</p>
      <dl>${fields.map(field => parameterRow(device, field)).join('')}</dl>
      ${title === 'Robot Kolu' ? '<p><a href="/?tab=digital-twin&amp;detail=1">Robot pozunu simülasyonda dene</a></p>' : ''}</section>`).join('')}</div>`;
}

function records(rows, empty) {
  return rows.length ? `<ul class="records">${rows.map(row => `<li>${row}</li>`).join('')}</ul>` : `<p>${empty}</p>`;
}

function renderHistory(snapshot) {
  const history = snapshot.history.map(row => `<strong>${esc(row.orderId)}</strong> · ${esc(({ started: 'Başlatıldı', completed: 'Tamamlandı',
    accepted: 'Kapanış onaylandı', auto_completed: 'Hedefe ulaştı', returned: 'Kuyruğa döndü',
    suspended: 'Kuyruğa döndü', resumed: 'Yeniden etkinleştirildi' })[row.eventType] || row.eventType)}
    ${row.outOfOrder ? badge('Sıra dışı başlangıç') : ''}<br>${esc(row.startedByName || row.startedBy)}
    ${row.station ? ` · ${esc(snapshot.stations.find(station => station.id === row.station)?.name)}` : ''}
    ${row.outOfOrder ? ` · İlk sıradaki emir ${esc(row.priorityOrderId)}` : ''}${row.note ? `<br>${esc(row.note)}` : ''}
    <time>${when(row.time)}</time>`);
  const errors = snapshot.erpErrors.map(row => `<strong>${esc(row.order)} · ${esc(row.operation || 'Operasyon bilinmiyor')}</strong>
    <br>${esc(row.status)} · ${esc(row.attempts)} deneme${row.at ? `<time>${when(row.at)}</time>` : ''}`);
  const logs = snapshot.logs.map(row => `${esc(row.message)}<time>${when(row.received_at)} · ${esc(row.source)}</time>`);
  return `<div class="cards">${Object.entries(snapshot.connections).map(([key, row]) => `<section class="card"><h2>${devices[key]}</h2>
      <p>${badge(connectionStates[row.state] || row.state)}</p><p class="muted">Son görülme ${when(row.last_seen_at || row.last_message_at)}</p></section>`).join('')}</div>
    <section class="card"><h2>İş emri hareketleri</h2>${records(history, 'Henüz iş emri hareketi yok.')}</section>
    <details id="erp-errors"${errors.length ? ' open' : ''}><summary>ERP hataları (${errors.length})</summary>${records(errors, 'ERP hatası yok.')}</details>
    <details id="logs"><summary>Ayrıntılı cihaz ve sistem logları</summary>${records(logs, 'Henüz log yok.')}</details>
    <div class="actions"><a class="action" href="/?tab=system-status&amp;detail=1">MQTT ve sistem olayları</a>
      <a class="action" href="/?tab=monitoring">Çalışan İzleme</a></div>`;
}

function renderManagement() {
  return `<div class="cards">
    <section class="card"><h2>Bağlantı yapılandırması</h2><p>ERP bağlantısını ve MQTT ayarlarını MES başlatıcısı üzerinden yönetin.</p>
      <p><a href="/?tab=history">Bağlantı durumunu ve hataları aç</a></p></section>
    <section class="card"><h2>Yedekleme</h2><p>MES’i durdurup çalışma durumu dosyası, istasyon verisi ve ERP aktarım kayıtlarını aynı anda yedekleyin.</p>
      <p>ERP için <code>python -m erp_production backup</code> komutunu ERP klasöründen çalıştırın.</p></section>
    </div><details id="reset"><summary class="danger">İş emirlerini ve depoyu sıfırla</summary>
      <form id="reset-orders"><p>Devam etmek için SIFIRLA yazın.</p><label>Onay <input name="confirm" required pattern="SIFIRLA" autocomplete="off"></label>
        <button type="submit" class="danger">İş emirlerini ve depoyu sıfırla</button></form></details>`;
}

const renderers = { line: renderLine, 'work-orders': renderOrders, stations: renderStations,
  parameters: renderParameters, history: renderHistory, management: renderManagement };
document.querySelector('#page-title').textContent = titles[tab];
document.querySelector('#page-context').textContent = {
  line: 'Fiziksel hat', 'conveyor-colors': 'Konveyör renk sensörü · Türkiye saati',
}[tab] ?? '';
showWorkspaceNavigation(document.querySelector('[data-workspace-navigation]'), tab);
if (tab === 'stations') {
  const monitor = document.querySelector('[data-workspace-stations]');
  monitor.hidden = false;
  import('./calisan-izleme.mjs?v=8').catch(() => {
    monitor.querySelector('[data-watch-notice]').textContent = 'İstasyon izleme ekranı yüklenemedi. Sayfayı yenileyin.';
  });
}

async function request(path, body) {
  const options = { cache: 'no-store' };
  if (body) Object.assign(options, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail :
    result.detail?.code === 'WORK_ORDER_REASON_REQUIRED' ? 'Emirler arasındaki bekleme için geçiş gerekçesi girin.' : 'İşlem tamamlanamadı.');
  return result;
}

function notify(message, error = false) {
  feedback.textContent = message;
  feedback.toggleAttribute('data-error', error);
}

function refresh(force = false) {
  if (!force && (busy || activationDialog.open || workspace.contains(document.activeElement))) return;
  if (refreshTask) return force ? refreshTask.then(() => refresh(true)) : refreshTask;
  refreshTask = readWorkspace();
  return refreshTask;
}

async function readWorkspace() {
  try {
    const next = await request('/api/workspace/line');
    const html = renderers[tab](next);
    if (html !== painted) {
      const open = new Map([...workspace.querySelectorAll('details')].map(item => [item.id, item.open]));
      workspace.innerHTML = html;
      workspace.querySelectorAll('details').forEach(item => { if (open.has(item.id)) item.open = open.get(item.id); });
      painted = html;
    }
    data = next;
    if (connectionLost) notify('');
    connectionLost = false;
  } catch (error) {
    connectionLost = true;
    notify(data ? 'MES bağlantısı kesildi. Gösterilen bilgiler güncel olmayabilir.' : error.message, true);
  } finally {
    refreshTask = undefined;
  }
}

workspace.addEventListener('click', async event => {
  const button = event.target.closest('button');
  if (!button || busy) return;
  if (button.dataset.activateOrder) {
    const order = data?.queue.find(item => item.id === button.dataset.activateOrder);
    if (!data?.orderActivationModule || !order || order.activationReason) return;
    activation = { module: data.orderActivationModule, order: order.id, previous: data.active?.id ?? '' };
    activationForm.reset();
    activationDialog.querySelector('[data-previous-order]').textContent = activation.previous || 'Açık emir yok';
    activationDialog.querySelector('[data-selected-order]').textContent = activation.order;
    activationDialog.querySelector('[role="alert"]').textContent = '';
    activationDialog.showModal();
    return;
  }
  const rollbackOrder = button.dataset.rollbackOrder;
  if (rollbackOrder) {
    if (window.confirm(`${rollbackOrder} iş emri kuyruğa geri alınsın mı?`)) {
      await change('/api/workspace/line/rollback-active', { orderId: rollbackOrder },
        `${rollbackOrder} kuyruğa geri alındı.`, button);
    }
    return;
  }
  if (button.dataset.copy) {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      notify('Kiosk bağlantısı kopyalandı.');
    } catch {
      const url = window.prompt('Kiosk bağlantısını kopyalayın.', button.dataset.copy);
      if (url == null) return;
    }
  }
  if (!button.dataset.move || !data) return;
  const expected = data.queue.map(order => order.id);
  const index = expected.indexOf(button.dataset.order);
  if (index < 0) return;
  const orderIds = [...expected];
  const [order] = orderIds.splice(index, 1);
  const target = { up: index - 1, down: index + 1, first: 0 }[button.dataset.move];
  orderIds.splice(target, 0, order);
  await change('/api/workspace/line/queue', { expected, orderIds }, 'Kuyruk sırası kaydedildi.', button);
});

activationDialog.querySelector('[data-cancel-activation]').addEventListener('click', () => activationDialog.close());
activationDialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
activationForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (busy || !activation) return;
  const { module, order, previous } = activation;
  const errorMessage = activationDialog.querySelector('[role="alert"]');
  const buttons = [...activationForm.querySelectorAll('button')];
  const transitionReason = activationForm.elements.transitionReason.value.trim();
  busy = true;
  buttons.forEach(button => { button.disabled = true; });
  errorMessage.textContent = '';
  try {
    await request(`/api/modules/${encodeURIComponent(module)}/work-orders/start`,
      { orderId: order, expectedActiveOrderId: previous, transitionReason });
    activationDialog.close();
    notify(`${order} aktif iş emri oldu.`);
    await refresh(true);
    workspace.querySelector('#active-order-heading')?.focus();
  } catch (error) {
    errorMessage.textContent = error.message;
  } finally {
    busy = false;
    buttons.forEach(button => { button.disabled = false; });
  }
});

async function change(path, body, message, button) {
  busy = true;
  button.disabled = true;
  try {
    await request(path, body);
    notify(message);
  } catch (error) {
    notify(error.message, true);
  } finally {
    button.disabled = false;
    busy = false;
    await refresh(true);
    const replacement = [...workspace.querySelectorAll('[data-move]')].find(item =>
      item.dataset.order === button.dataset.order && item.dataset.move === button.dataset.move && !item.disabled);
    replacement?.focus();
  }
}

workspace.addEventListener('submit', async event => {
  if (event.target.id === 'local-order-form') {
    event.preventDefault();
    if (busy) return;
    const fields = Object.fromEntries(new FormData(event.target));
    fields.quantity = Number(fields.quantity);
    await change('/api/workspace/line/local-order', fields, 'Yerel iş emri kuyruğa eklendi.', event.submitter);
    return;
  }
  if (event.target.id !== 'reset-orders') return;
  event.preventDefault();
  if (busy || event.target.elements.confirm.value !== 'SIFIRLA') return;
  await change('/api/modules/konveyor_main/work-orders/reset', {}, 'Sıfırlama tamamlandı.', event.submitter);
});

if (tab === 'conveyor-colors') {
  import('./conveyor-colors.mjs?v=1').then(({ mountConveyorColors }) => mountConveyorColors(workspace, feedback))
    .catch(() => notify('Konveyör renk kayıtları ekranı yüklenemedi.', true));
} else {
  refresh();
  setInterval(() => refresh(), 3500);
}
