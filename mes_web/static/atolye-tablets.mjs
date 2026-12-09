import { esc, duration, renderStepper } from './atolye-onizleme-core.js?v=6';
import { conveyorControls, requestStaffConveyorCommand } from './conveyor-controls.mjs?v=3';
import { SAMPLE_MONITOR_DATA } from './atolye-onizleme-data.js';
import {
  COLORS, OUTCOMES, BANTLAMA_STEPS, FAULT_STATUS, completedTapingSteps, restoreTapingProgress,
  elapsedTaping, packedTotal, readyPairs, readyToPack,
} from './atolye-tablet-state.mjs?v=4';

const colorEntries = Object.entries(COLORS);
const outcomes = Object.entries(OUTCOMES);
const orderLabel = order => `${order.id} · ${order.customer}`;
const goodOrReject = [['good', 'Uygun'], ['scrap', 'Red']];

function options(rows, placeholder = 'Seçin') {
  return `<option value="">${esc(placeholder)}</option>${rows.map(([value, label]) =>
    `<option value="${esc(value)}">${esc(label)}</option>`).join('')}`;
}

function panel(title, content, wide = false) {
  return `<section class="panel card${wide ? ' panel-span-12' : ''}"><div class="panel-head"><h3>${esc(title)}</h3></div>${content}</section>`;
}

function details(title, content, key) {
  return `<details class="tablet-details" data-details="${key}"><summary>${title}</summary>${content}</details>`;
}

function stats(rows) {
  return `<div class="tablet-stats">${rows.map(([label, value]) =>
    `<div class="connection-card"><p>${esc(label)}</p><strong>${esc(value)}</strong></div>`).join('')}</div>`;
}

function button(label, { primary = false, disabled = false, hidden = false } = {}) {
  return `<button type="submit" class="preset-button tablet-button${primary ? '' : ' tablet-button-secondary'}"${disabled ? ' disabled' : ''}${hidden ? ' hidden' : ''}>${esc(label)}</button>`;
}

function blank(text) {
  return `<p class="tablet-muted tablet-empty">${esc(text)}</p>`;
}

function pill(label, tone = '') {
  return `<span class="runtime-badge tablet-pill${tone ? ` tablet-pill-${tone}` : ''}">${esc(label)}</span>`;
}

function colorMark(color) {
  return `<span class="tablet-color"><span class="tablet-dot tablet-dot-${color}" aria-hidden="true"></span>${COLORS[color]}</span>`;
}

function actionForm(action, fields, label, settings = {}) {
  return `<form class="tablet-form" data-task="${action}">${fields}<div class="tablet-actions">${button(label, settings)}</div></form>`;
}

function boxOptions(boxes) {
  return options(boxes.map(box => [box.id, [box.id, box.orderId, COLORS[box.color], box.measurement].filter(Boolean).join(' · ')]), 'Kutu seçin');
}

function field(label, name, type = 'text', extra = '') {
  return `<label>${label}<input name="${name}" type="${type}"${extra ? ` ${extra}` : ''} required></label>`;
}

function checkField(label, name) {
  return `<label class="tablet-inline-check"><input name="${name}" type="checkbox" required>${label}</label>`;
}

function workRef(state) {
  if (state.stationProgress) return '';
  const order = state.orders[0];
  if (!order) return '';
  if (state.erpOrder) {
    return `<div class="tablet-order"><span class="tablet-muted">ERP iş emri</span>
      <strong>${esc(`Ana emir ${order.id} · İstasyon emri ${state.erpOrder.stationOrderId}`)}</strong></div>`;
  }
  return `<div class="tablet-order"><span class="tablet-muted">Aktif örnek iş emri</span><strong>${esc(orderLabel(order))}</strong></div>`;
}

function tapingStepper(state, { readOnly, completed }) {
  return renderStepper(completed, { active: Boolean(state.activeBox), paused: state.activeBox?.paused, showButton: !readOnly });
}

function tapingStepsPanel(state, view, notice = '') {
  return panel('İş Adımları',
    `${notice ? blank(notice) : ''}<div data-bantlama-stepper>${tapingStepper(state, view)}</div>`, true);
}

function taping(state, view) {
  const box = state.activeBox;
  const ready = colorEntries.map(([color, label]) => [label, readyPairs(state, color)]);
  const pending = state.boxes.filter(row => row.stage === 'handoff').length;
  const good = state.boxes.filter(row => row.taping && row.outcome === 'good').length;
  const scrap = state.boxes.filter(row => row.taping && row.outcome === 'scrap').length;
  const rework = state.boxes.filter(row => row.taping && row.outcome === 'rework').length;
  const stockReady = state.emptyBoxesAvailable !== 0;
  const stockNotice = state.emptyBoxesAvailable === undefined ? '' :
    `<p class="tablet-muted">${stockReady ? `Kullanılabilir boş kutu: ${state.emptyBoxesAvailable}` : 'Bu emir için Malzeme istasyonundan boş kutu girişi bekleniyor.'}</p>`;
  const current = !box ? `${stockNotice}${actionForm('start', `
    <div class="tablet-fields">
      <label>Bant rengi<select name="color" required>${options(colorEntries.filter(([color]) => readyPairs(state, color) > 0))}</select></label>
      <label>Kutu kodu<input name="box" maxlength="60" required></label>
    </div>`, 'Kutuyu başlat', { primary: true, disabled: !stockReady || state.erpOrder?.open === false || !ready.some(([, count]) => count > 0) })}` : `
    <div class="tablet-row tablet-active-box"><div><strong>${esc(box.id)}</strong> ${colorMark(box.color)}</div>${pill(box.paused ? 'Duraklatıldı' : 'İşlemde', box.paused ? 'amber' : 'green')}</div>
    ${actionForm('finish', `<div class="tablet-fields">
      <label>Kontrol sonucu<select name="outcome"${box.paused ? ' disabled' : ''}>${outcomes.filter(([name]) => name !== 'allowed').map(([name, title]) => `<option value="${name}">${title}</option>`).join('')}</select></label>
      <label data-outcome-reason hidden>Kalite gerekçesi<input name="reason" maxlength="240" disabled></label>
    </div>`, 'İş Tamamlandı', {
      primary: true, disabled: box.paused, hidden: view.completed < BANTLAMA_STEPS.length,
    })}`;
  const timeControls = !box ? blank('Kutu başladığında süre sayacı çalışır.') : `
    <p class="tablet-time" data-taping-clock>${duration(elapsedTaping(box, Date.now()))}</p>
    ${box.paused ? `<p class="tablet-muted">${esc(box.pauseReason)}</p>${actionForm('resume', '', 'Bantlamaya devam et')}` :
      actionForm('pause', '<label>Duraklatma nedeni<input name="reason" maxlength="240" required></label>', 'Duraklat')}`;
  const usesPublishedStepper = state.template?.design.cards.some(card => card.kind === 'stepper' && card.visible);
  const stepper = usesPublishedStepper ? '' : tapingStepsPanel(state, view);
  return `${workRef(state)}
    <div class="content-grid tablet-grid">
      ${panel('Kutu bantlama', current)}
      ${panel('İş süresi', timeControls)}
      ${stepper}
      ${details('İlerleme ve bekleme alanları', `${stats([['Sağlam bantlanan', `${good} / ${state.orders[0].qty}`],
        ['Konveyör teslimi bekliyor', pending], ['Fire', scrap], ['Yeniden işlem', rework]])}
        <p class="tablet-muted">Renge göre hazır kutu</p>${stats(ready)}
        ${stats(state.wip.map(area => [area.name, `${area.occupied} / ${area.capacity}`]))}`, 'taping-progress')}
    </div>`;
}

function cutting(state) {
  const rows = colorEntries.map(([color]) => {
    const remaining = state.cut[color] - state.used[color];
    return `<tr><th scope="row">${colorMark(color)}</th><td>${state.cut[color]} / ${state.goals[color] * 2}</td><td>${readyPairs(state, color)}</td><td>${remaining % 2}</td></tr>`;
  }).join('');
  const log = state.cutLog.slice(0, 12).map(row => {
    const source = row.source === 'manual' ? 'Operatör girişi' : 'Örnek veya eski kayıt';
    const time = row.recordedAt ? new Date(row.recordedAt).toLocaleString('tr-TR') : '';
    const details = [source, row.orderId, time].filter(Boolean).join(' · ');
    return `<div class="tablet-row"><div><strong>${esc(row.lot)}</strong>${colorMark(row.color)}<span>${esc(details)}</span></div><span>${row.count} bant${row.length ? ` · ${row.length} mm` : ''}</span>${pill(row.result === 'good' ? 'Uygun' : 'Fire', row.result === 'good' ? 'green' : 'amber')}</div>`;
  }).join('');
  return `${workRef(state)}<div class="content-grid tablet-grid">
    ${panel('Elle kesim kaydı', `<p class="tablet-muted">Bir kutu için aynı renkten iki uygun bant gerekir.</p>${actionForm('cut', `<div class="tablet-fields">
      <label>Bant rengi<select name="color" required>${options(colorEntries.filter(([color]) => !state.erpOrder || color === state.erpOrder.color))}</select></label>
      <label>Kesilen bant adedi<input name="count" type="number" inputmode="numeric" min="1" max="10000" required></label>
      <label>Kesim partisi<input name="lot" maxlength="60" required></label>
      ${field('Ölçülen uzunluk (mm)', 'length', 'number', 'min="0.01" step="any"')}
      <label>Kalite sonucu<select name="result" required>${options([['good', 'Uygun'], ['scrap', 'Fire']])}</select></label>
      </div>${checkField('Koruyucu kalkan kontrol edildi', 'shield')}`, 'Kesimi kaydet', { primary: true, disabled: state.erpOrder?.open === false })}`)}
    ${details('Kesim adedi ve son kayıtlar', `<div class="tablet-table-wrap"><table class="tablet-table"><thead><tr><th scope="col">Renk</th><th scope="col">Uygun bant / Hedef</th><th scope="col">Bantla hazırlanabilecek kutu</th><th scope="col">Artan bant</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="tablet-list">${log || 'Kesim kaydı yok.'}</div>`, 'cut-history')}
  </div>`;
}

const hiddenField = (name, value) => `<input type="hidden" name="${name}" value="${esc(value)}">`;

const giyotinModes = {
  offline: 'ESP32 ve Nano bağlantısı bekleniyor.',
  not_ready: 'Nano yeni çevrim için hazır değil.',
  awaiting_permit: 'Cihaz onayı bekleniyor.',
  permitted: 'İzin verildi · Fiziksel butonları kullanın.',
  running: 'Çevrim sürüyor.',
  awaiting_event: 'Sonraki izin için çevrim kaydı veya güncel cihaz durumu bekleniyor.',
  revoking: 'İzin kaldırma onayı bekleniyor.',
  review: 'Çevrim uzlaştırması gerekli.',
};

function giyotinPermitStatus(state, readOnly) {
  const device = state.protocol4;
  if (state.giyotinLinkLost) return 'MES bağlantısı kesildi.';
  if (readOnly) return 'Kesim izni istasyonun çalışma ekranından istenir.';
  if (!device?.permitEnabled) return 'Giyotin kesim izinleri bu oturumda kapalı.';
  if (['review', 'revoking', 'running'].includes(device.mode)) return giyotinModes[device.mode];
  if (state.orderUnavailable || !device.order) return state.orderUnavailable?.message || 'Aktif iş emri yok.';
  if (!state.shift) return 'Önce Giyotin vardiyasını açın.';
  if (device.order.completed >= device.order.target) return 'İş emri hedefi tamamlandı.';
  if (device.canStart) return device.reason === 'permit_expired'
    ? 'Son çevrim izninin kapanışı doğrulanamadı. Devam etmek için İşe başla düğmesine basın.'
    : 'İş emrinin kalan kesimlerini onaylamak için İşe başla düğmesine basın.';
  return giyotinModes[device.mode] || 'Bu iş emri için çevrim izni kullanılamıyor.';
}

function giyotinOrderPanel(state, readOnly) {
  const queue = state.giyotinOrders;
  const pending = queue?.pending ?? [];
  const completed = queue?.completed ?? [];
  const device = state.protocol4;
  const activeKey = device?.order?.key ?? state.erpOrder?.key;
  const reason = state.giyotinLinkLost ? 'MES bağlantısı kesildi.' : !queue ? 'İş emri listesi için güncel MES oturumu gerekli.' :
    !state.shift ? 'Emir tamamlamak için Giyotin vardiyasını açın.' : queue.blockReason;
  const orderDetails = order => `<div><strong>${esc(order.id)}</strong><p class="tablet-muted">${esc(order.name)} · ${esc(order.stationOrderId)}
    ${order.operationSeq == null ? '' : ` · Operasyon ${esc(order.operationSeq)}`} · ${esc(order.target)} ${esc(order.unit)} hedef</p></div>`;
  const pendingRows = pending.map((order, index) => `<div class="tablet-row giyotin-order-row" data-order="${esc(order.id)}">
    ${orderDetails(order)}<div class="tablet-actions">${order.key === activeKey ? pill('Aktif', 'green') : pill('Sırada')}
    ${actionForm('giyotin-order-complete', hiddenField('orderKey', order.key), 'Tamamlandı',
      { primary: index === 0, disabled: readOnly || index !== 0 || Boolean(reason) })}</div></div>`).join('');
  const completedRows = completed.map(order => `<div class="tablet-row giyotin-order-row">
    ${orderDetails(order)}<div>${pill('Tamamlandı', 'green')}
    <p class="tablet-muted">${esc(order.operator)} · <time datetime="${esc(order.completedAt)}">${esc(new Date(order.completedAt).toLocaleString('tr-TR', { timeZone: 'Europe/Istanbul' }))}</time></p></div></div>`).join('');
  const startFields = device?.order ? hiddenField('orderId', device.order.id) + hiddenField('orderKey', device.order.key) : '';
  const start = actionForm('giyotin-start', startFields, 'İşe başla', {
    primary: true, disabled: readOnly || state.giyotinLinkLost || !device?.order || !device.canStart,
  });
  const review = state.protocol4?.review;
  const reviewForm = review ? actionForm('giyotin-reconcile', hiddenField('reviewId', review.id) +
    `<label>Çevrim sonucu<select name="outcome" required>${options([
      ...(review.canCredit ? [['completed', 'Tamamlandığı doğrulandı · Bir çevrim kaydet']] : []),
      ['no_credit', 'Kayıtlar doğrulandı · Sayaç değişmesin'],
    ])}</select></label>` + checkField('Fiziksel sonucu ve MES kaydını kontrol ettim', 'confirmed'), 'Uzlaştırmayı kaydet') : '';
  const stop = device?.canStop ? actionForm('giyotin-stop', '', 'Kesim izinlerini durdur', { disabled: state.giyotinLinkLost }) : '';
  const remaining = device?.remainingPermits ? `<p class="tablet-muted">İş emri onayında kalan kesim ${esc(device.remainingPermits)}</p>` : '';
  return `${panel('İş emri kesim izni', `<p role="status" data-giyotin-status>${esc(giyotinPermitStatus(state, readOnly))}</p>
    ${remaining}<div class="tablet-actions">${start}${stop}</div>`, true)}
    ${panel('İş emirleri', `${reason ? `<p role="status" class="tablet-muted">${esc(reason)}</p>` : ''}
    ${pendingRows || blank('Bekleyen Giyotin iş emri yok.')}`, true)}
    ${panel('Tamamlanan iş emirleri', completedRows || blank('Henüz tamamlanan Giyotin iş emri yok.'), true)}
    ${reviewForm ? details('Bekleyen cihaz işlemi', reviewForm, 'giyotin-device-records') : ''}`;
}

function measurementOptions(measurements) {
  return options(measurements.map(row => [JSON.stringify([row.item_id, row.measure_id]),
    `${row.measure_id} · Parça ${row.item_id} · ${COLORS[row.color]}`]), 'Ölçüm seçin');
}

function conveyorPanel(control, canCommand, orderKey) {
  const help = canCommand ? '<p class="tablet-muted">Başlat, hattı otomatik moda alır.</p>' : '';
  return panel('Konveyör kontrolü', `${conveyorControls(control, { canCommand, orderKey })}${help}`, true);
}

const isConveyorCommand = action => action === 'conveyor-start' || action === 'conveyor-stop';

function conveyor(state) {
  const handoff = state.boxes.filter(box => box.stage === 'handoff');
  const transit = state.boxes.filter(box => box.stage === 'transit');
  const exits = state.boxes.filter(box => ['exited', 'packed'].includes(box.stage));
  const routed = Boolean(state.erpOrder);
  const measurements = state.lineMeasurements || [];
  const measurementField = routed ? `<label>Hat ölçümü<select name="lineSelection" required>${measurementOptions(measurements)}</select></label>`
    : '<label>Hat ölçüm kimliği<input name="measurement" maxlength="60" required></label>';
  const waiting = routed ? [...handoff, ...transit].map(box => `<div class="tablet-row"><div><strong>${esc(box.id)}</strong>
    <span class="tablet-muted">${esc(box.orderId || state.orders[0].id)}</span></div>${colorMark(box.color)}
    ${pill(box.stage === 'handoff' ? 'Konveyöre teslim bekliyor' : 'Robot bırakma kaydı bekleniyor', 'amber')}</div>`).join('') : '';
  const log = exits.map(box => {
    const manual = box.exitEvent?.event_type_code === 'conveyor_exit_manual';
    return `<div class="tablet-row"><div><strong>${esc(box.id)}</strong>${colorMark(box.color)}</div><span>${esc(manual ? box.exitEvent.operator : box.measurement)}</span>${pill(manual ? 'Operatör kaydı' : 'Çıkış doğrulandı', 'green')}</div>`;
  }).join('');
  const manualExit = state.manualConveyor && routed ? panel('Operatör teslim kaydı', handoff.length
    ? actionForm('manual-exit', `<p class="tablet-muted">Paketleme alanına fiziksel olarak teslim ettiğiniz kutuyu kaydedin.</p>
      <label>Teslim edilen kutu<select name="box" required>${boxOptions(handoff)}</select></label>
      <label>Gözlenen renk<select name="observedColor" required>${options(colorEntries, 'Rengi seçin')}</select></label>
      <label>Elle kayıt nedeni<textarea name="reason" rows="2" maxlength="240" required></textarea></label>
      ${checkField('Kutu paketleme alanına teslim edildi', 'delivered')}`, 'Teslimi kaydet', { primary: true })
    : blank('Bantlamadan sağlam kutu bekleniyor.')) : '';
  const check = actionForm('check', `${field('Gözlenen hız', 'speed', 'number', 'min="0" step="any"')}
    ${checkField('Sensör temizliği kontrol edildi', 'sensor')}${checkField('Acil durdurma kontrolü tamamlandı', 'stop')}`,
  'Kontrolü kaydet', { primary: !state.conveyorCheck });
  return `${workRef(state)}<div class="content-grid tablet-grid">
    ${!state.conveyorCheck ? panel('Vardiya kontrolü', check) : ''}
    ${panel('Kutu ve ölçüm eşleştirme', handoff.length ? actionForm('match', `<div class="tablet-fields">
      <label>Teslim edilen kutu<select name="box" required>${boxOptions(handoff)}</select></label>
      ${measurementField}</div>${routed ? `<p class="tablet-muted" data-waiting-measurement${measurements.length ? ' hidden' : ''}>Sensör ölçümü bekleniyor.</p>` : ''}`, 'Hat girişini eşleştir',
      { primary: true, disabled: routed && !measurements.length }) : blank('Eşleşecek kutu bekleniyor.'))}
    ${manualExit}
    ${routed ? '' : panel('Hat çıkışını doğrula', transit.length ? actionForm('exit', `<label>Hat üzerindeki kutu<select name="box" required>${boxOptions(transit)}</select></label>`, 'Çıkışı doğrula', { primary: true }) : blank('Hat üzerinde kutu yok.'))}
    ${details('Hat kuyruğu ve son doğrulamalar', `${stats([['Teslim bekliyor', handoff.length], ['Hat üzerinde', transit.length], ['Doğrulanan çıkış', exits.length]])}
      <div class="tablet-list">${waiting}${log}</div>`, 'conveyor-history')}
    ${state.conveyorCheck ? details('Vardiya kontrolü', `${stats([['Son gözlenen hız', state.conveyorCheck.speed],
      ['Sensör', 'Kontrol edildi'], ['Acil durdurma', 'Kontrol edildi']])}${check}`, 'conveyor-check') : ''}
  </div>`;
}

function packing(state) {
  const order = state.orders[0];
  const boxes = readyToPack(state);
  const packed = packedTotal(state);
  const stage = state.carton.stage;
  const stageLabel = { open: 'Açık', parked: 'Ayrıldı', sealed: 'Kapatıldı' }[stage];
  const closingFields = state.erpOrder && packed === order.qty ? checkField('Koli kapanışını onaylıyorum', 'confirmed') : '';
  const delivery = state.erpDelivery?.status;
  const transferMessages = {
    pending: 'ERP dosyası hazırlanıyor.', error: 'ERP dosyası yazılamadı.',
    writing: 'ERP aktarımı kesintiye uğradı. Dosyanın ERP’ye ulaşıp ulaşmadığını doğrulayın.',
    queued: 'ERP dosyası hazır. ERP onayı bekleniyor.', unknown: 'Önceki ERP aktarımının durumu doğrulanmalı.',
    http_pending: 'Üretim kayıtları ERP’ye gönderim kuyruğunda.',
    http_delivered: 'ERP üretim kayıtlarını aldı.',
    http_attention: 'ERP aktarımı doğrulanamadı. Ayrıntılar Geçmiş ve Tanılama ekranında.',
  };
  const sealed = delivery ? `${blank(transferMessages[delivery])}${['pending', 'error'].includes(delivery)
    ? actionForm('retry-erp', '', 'ERP aktarımını tekrar dene') : ''}` : blank('Müşteri kolisi tamamlandı.');
  const cartonActions = stage === 'parked' ? `<p class="tablet-muted">${esc(state.carton.reason)}</p>${actionForm('resume', '', 'Paketlemeye devam et', { primary: true })}` :
    stage === 'sealed' ? sealed : `<div class="tablet-actions">${actionForm('seal', closingFields, 'Koliyi tamamla', { primary: true, disabled: packed !== order.qty })}</div>
      ${packed < order.qty ? actionForm('park', '<label>Eksik koli nedeni<input name="reason" maxlength="240" required></label>', 'Eksik koliyi ayır') : ''}`;
  return `${workRef(state)}<div class="content-grid tablet-grid">
    ${panel('Müşteri kolisi', `<div class="tablet-row"><div><strong>${esc(order.customer)}</strong><span class="tablet-muted">${packed} / ${order.qty} kutu</span></div>${pill(stageLabel, stage === 'sealed' ? 'green' : 'amber')}</div>
      <progress class="tablet-progress" aria-label="Koli ilerlemesi" max="${order.qty}" value="${packed}"></progress>${cartonActions}`)}
    ${panel('Paketlemeye hazır kutular', `<p class="tablet-muted">Çıkışı doğrulanan sağlam kutular.</p>${boxes.length && stage === 'open' ?
      actionForm('pack', `<div class="tablet-fields"><label>Koliye eklenecek kutu<select name="box" required>${boxOptions(boxes)}</select></label>
      ${field('Kutu boyutu', 'size')}${field('Sayılan kutu', 'count', 'number', 'min="1" max="1" value="1"')}
      ${field('Etiket kodu', 'label')}${field('Tartılan ağırlık (g)', 'weight', 'number', 'min="0.01" step="any"')}
      </div>${checkField('Koruyucu malzeme yerleştirildi', 'protected')}`, 'Kutuyu koliye ekle', { primary: true }) :
      blank(stage === 'open' ? 'Yeni kutu bekleniyor.' : 'Koliye ekleme için açık koli gerekiyor.')}`)}
  </div>`;
}

function technician(state) {
  const rows = state.faults.map(fault => {
    const idField = `<input type="hidden" name="fault" value="${esc(fault.id)}">`;
    let controls = '';
    if (fault.status === 'open') controls = actionForm('accept', idField, 'Arızayı kabul et', { primary: true });
    if (fault.status === 'accepted') controls = `<div class="tablet-fields tablet-fault-actions">${actionForm('reply', `${idField}<label>Teknik yanıt<textarea name="reply" rows="2" maxlength="240" required></textarea></label>`, 'Yanıtı kaydet', { primary: true })}${actionForm('resolve', `${idField}<div class="tablet-fields">
      ${field('Arıza türü', 'category')}${field('Yedek parça durumu', 'parts')}${field('Duruş süresi (dk)', 'downtime', 'number', 'min="0" step="1"')}
      <label>Sonuç<select name="outcome" required>${options([['repaired','Onarıldı'],['waiting','Bekliyor']])}</select></label></div>
      <label>Müdahale<textarea name="intervention" rows="2" maxlength="240" required></textarea></label>
      <label class="tablet-inline-check"><input name="tested" type="checkbox">Test tamamlandı</label>`, 'Müdahaleyi kaydet')}</div>`;
    return `<article class="tablet-record"><div class="tablet-row"><div><strong>${esc(fault.id)}</strong><span class="tablet-muted">${esc(fault.station)}</span></div>${pill(FAULT_STATUS[fault.status], fault.status === 'resolved' ? 'green' : 'amber')}</div>
      <p><strong>${fault.kind === 'help' ? 'Yardım çağrısı' : 'Arıza'}</strong> · ${esc(fault.text)}</p>${fault.reply ? `<p class="tablet-muted">Teknik yanıt · ${esc(fault.reply)}</p>` : ''}${fault.result ? `<p>${esc(fault.result.category)} · ${fault.result.downtime} dk · ${fault.result.outcome === 'repaired' ? 'Onarıldı' : 'Bekliyor'} · ${esc(fault.result.intervention)}</p>` : ''}${controls}</article>`;
  }).join('');
  return `<div class="content-grid tablet-grid">${panel('Arıza kayıtları', `<div class="tablet-list">${rows}</div>`, true)}</div>`;
}

function materialRequests(state) {
  return state.requests.map(row => `<div class="tablet-row"><div><strong>${esc(row.id)} · ${COLORS[row.color]} · ${row.quantity} adet</strong><span class="tablet-muted">${esc(row.reason)}</span></div>${pill(row.received ? 'Teslim alındı' : 'Bekliyor', row.received ? 'green' : 'amber')}</div>`).join('');
}

function quality(state) {
  const boxes = state.boxes.filter(box => box.stage === 'exited');
  const log = state.qualityLog.map(row => `<div class="tablet-row"><div><strong>${esc(row.box)}</strong><span class="tablet-muted">${esc(row.reason)}</span></div><span>${OUTCOMES[row.previous]} → ${OUTCOMES[row.outcome]}</span></div>`).join('');
  return `${workRef(state)}<div class="content-grid tablet-grid">
    ${panel('Çıkışı doğrulanan kutular', boxes.length ? `<div class="tablet-list">${boxes.map(box => `<div class="tablet-row"><div><strong>${esc(box.id)}</strong>${colorMark(box.color)}</div>${pill(OUTCOMES[box.outcome], box.outcome === 'good' ? 'green' : 'amber')}</div>`).join('')}</div>` : blank('Kontrol edilecek kutu bekleniyor.'))}
    ${panel('Kalite sınıfı düzeltme', boxes.length ? actionForm('classify', `<div class="tablet-fields">
      <label>İncelenen kutu<select name="box" required>${boxOptions(boxes)}</select></label>
      <label>Kalite kararı<select name="outcome" required>${options([['good','Uygun'],['scrap','Red'],['allowed','İzinli']])}</select></label>
      ${field('Ölçüm aleti', 'instrument')}${field('Ölçüm', 'measured', 'number', 'min="0" step="any"')}${field('Tolerans', 'tolerance')}
      <label>Görsel kontrol<select name="visual" required>${options(goodOrReject)}</select></label></div>
      <label>Düzeltme gerekçesi<textarea name="reason" rows="2" maxlength="240" required></textarea></label>`, 'Kalite sonucunu güncelle', { primary: true }) : blank('Yeni kutu bekleniyor.'))}
    ${panel('Düzeltme geçmişi', log ? `<div class="tablet-list">${log}</div>` : blank('Henüz kalite düzeltmesi yok.'), true)}
  </div>`;
}

function materials(state) {
  const rows = state.dispatches.slice(0, 12).map(row => `<div class="tablet-row"><strong>${esc(row.barcode)}</strong><span>${esc(row.location)} · ${row.quantity} kit</span></div>`).join('');
  const shipped = state.dispatches.reduce((total, row) => total + row.quantity, 0);
  const order = state.materialOrder;
  const receipt = order ? `${stats([['İş emri', order.id], ['Kullanılabilir boş kutu', order.emptyBoxesAvailable]])}
    ${actionForm('receive-empty-boxes', `<div class="tablet-fields">${field('Depo fiş numarası', 'reference')}
      ${field('Boş kutu adedi', 'quantity', 'number', 'min="1" max="10000" step="1"')}</div>`, 'Boş kutu girişini kaydet', { primary: true })}`
    : blank('Boş kutu girişi için aktif Bantlama emri bekleniyor.');
  return `<div class="content-grid tablet-grid">
    ${panel('Boş kutu girişi', receipt)}
    ${panel('Hazır bant stoku', stats(colorEntries.map(([color, label]) => [label, `${state.materials[color]} adet`])))}
    ${panel('Malzeme talebi', actionForm('request', `<div class="tablet-fields">
      <label>Talep edilen renk<select name="color" required>${options(colorEntries)}</select></label>
      <label>Talep adedi<input name="quantity" type="number" inputmode="numeric" min="1" max="10000" required></label></div>
      <label>Talep nedeni<textarea name="reason" rows="2" maxlength="240" required></textarea></label>`, 'Talep oluştur', { primary: true }))}
    ${panel('Stok ve sevk kaydı', actionForm('dispatch', `<div class="tablet-fields">
      ${field('Barkod', 'barcode')}${field('Lokasyon', 'location')}
      <label>Bant rengi<select name="color" required>${options(colorEntries)}</select></label>${field('Kit miktarı', 'quantity', 'number', 'min="1" step="1"')}
      </div>${checkField('Malzeme sevke uygun', 'condition')}`, 'Sevki kaydet', { primary: true }))}
    ${panel('Son sevkler', `${stats([['Sevk edilen kit', shipped]])}${rows ? `<div class="tablet-list">${rows}</div>` : blank('Henüz sevk kaydı yok.')}`)}
    ${panel('Malzeme talepleri', `<div class="tablet-list">${materialRequests(state)}</div>`, true)}
  </div>`;
}

const areas = {
  bantlama: { title: 'Bantlama', subtitle: 'Kutu hazırlığı, bantlama adımları ve konveyöre teslim', render: taping },
  paketleme: { title: 'Paketleme', subtitle: 'Doğrulanmış kutular, renk hedefleri ve müşteri kolisi', render: packing },
  giyotin: { title: 'Giyotin', subtitle: 'Elle kesim kaydı · Cihaz verisi henüz bağlanmadı', render: cutting },
  konveyor: { title: 'Konveyör Operatörü', subtitle: 'Teslim edilen kutuyu hat ölçümüyle eşleştir ve çıkışı doğrula', render: conveyor },
  tekniker: { title: 'Tekniker', subtitle: 'İstasyon arızalarını kabul et, yanıtla ve tamamla', render: technician },
  kalite: { title: 'Kalite Kontrol', subtitle: 'Çıkışı doğrulanmış kutuların kalite sınıfları ve düzeltmeler', render: quality },
  malzeme: { title: 'Malzeme', subtitle: 'Bant stoku ve istasyondan gelen malzeme talepleri', render: materials },
};

function publishedTemplate(state, view) {
  const template = state.template;
  if (!template) return '';
  const { design, version } = template;
  const features = design.features || {};
  const order = state.orders[0];
  const values = state.templateRecord?.version === version ? state.templateRecord.values : [];
  const fields = design.steps.map((step, index) => {
    const name = `step-${index}`;
    const value = values[index];
    const required = step.required ? ' required' : '';
    if (step.kind === 'check') return `<label class="tablet-inline-check"><input type="checkbox" name="${name}"${value ? ' checked' : ''}${required}>${esc(step.label)}</label>`;
    const control = step.kind === 'choice'
      ? `<select name="${name}"${required}><option value="">Seçin</option>${step.options.map(option => `<option${option === value ? ' selected' : ''}>${esc(option)}</option>`).join('')}</select>`
      : `<input name="${name}" type="${step.kind === 'number' ? 'number' : 'text'}" ${step.kind === 'number' ? 'step="any" min="0"' : 'maxlength="240"'} value="${esc(value ?? '')}"${required}>`;
    return `<label>${esc(step.label)}${control}</label>`;
  }).join('');
  const result = state.templateRecord?.version === version ? state.templateRecord.result : '';
  const results = design.result_options.length ? `<label>Şablon sonucu<select name="result" required><option value="">Seçin</option>${design.result_options.map(option =>
    `<option${option === result ? ' selected' : ''}>${esc(option)}</option>`).join('')}</select></label>` : '';
  const checkForm = actionForm('template-record', `<input type="hidden" name="version" value="${version}">${fields}${results}`, 'Kontrol listesini kaydet');
  const defaults = { instructions: 'Operatör talimatı', steps: 'Kontrol listesi', order: 'İş emri', wip: 'WIP', status: 'Vardiya durumu',
    material: 'Malzeme', progress: 'İlerleme', extra: 'Ek bilgi', before: 'İşe başlamadan önce', after: 'İş bitiminde' };
  const detail = {
    instructions: design.instructions, before: design.before, after: design.after,
    order: state.protocol4?.order?.id ?? (order ? orderLabel(order) : 'Aktif iş emri bekleniyor'),
    status: state.shift?.operator ?? 'Vardiya kapalı',
    wip: state.wip?.map(area => `${area.name} ${area.occupied} / ${area.capacity}`).join(' · '),
    material: state.materials && colorEntries.map(([id, name]) => `${name} ${state.materials[id]}`).join(' · '),
    timer: features.timer ? (state.shift ? `Vardiya başlangıcı ${new Date(state.shift.startedAt).toLocaleTimeString('tr-TR')}` : 'Vardiya kapalı') : '',
    result: result || 'Sonuç bekleniyor', actions: 'İşlemler vardiya açıkken kullanılabilir.',
    downtime: state.faults ? `${state.faults.filter(item => item.status !== 'resolved').length} açık bildirim` : '',
    progress: state.protocol4?.order ? `${state.protocol4.order.completed} / ${state.protocol4.order.target} çevrim` :
      order ? (state.packed ? `${packedTotal(state)} / ${order.qty} kutu` : `İş emri hedefi ${order.qty} adet`) : '',
  };
  const cards = design.cards.filter(card => card.visible
    && (!['timer', 'progress', 'result'].includes(card.kind) || features[card.kind]));
  const completedConveyor = view.station === 'konveyor'
    ? state.boxes.filter(box => ['exited', 'packed'].includes(box.stage)).length : 0;
  const cardContent = card => {
    if (card.kind === 'extra') {
      return design.sections.map(item => `<p><strong>${esc(item.title)}</strong><br>${esc(item.body)}</p>`).join('');
    }
    if (card.kind === 'progress' && card.source === 'fixed' && features.progress) {
      const count = state.protocol4?.order?.completed ?? (state.packed ? packedTotal(state) : completedConveyor);
      const { target, unit } = features.progress;
      return `<p>${esc(`${count} / ${target} ${unit}`)}</p>`;
    }
    return detail[card.kind] ? `<p>${esc(detail[card.kind])}</p>` : '';
  };
  const hasSteps = cards.some(card => card.kind === 'steps');
  const stepper = view.station === 'bantlama' && cards.some(card => card.kind === 'stepper')
    ? `<div data-bantlama-stepper>${tapingStepper(state, view)}</div>` : '';
  return `<section class="panel station-template"><div class="panel-head"><h3>${esc(design.title)}</h3>${pill(`Şablon sürümü ${version}`)}</div>
    ${design.instructions && !cards.some(card => card.kind === 'instructions') ? `<p>${esc(design.instructions)}</p>` : ''}
    <div class="station-template-grid layout-${design.layout}">${cards.map(card => `<section class="tablet-record size-${card.size}"><h4>${esc(card.title || defaults[card.kind] || card.kind)}</h4>
      ${card.body ? `<p>${esc(card.body)}</p>` : ''}${card.kind === 'steps' ? checkForm : card.kind === 'stepper' ? stepper : cardContent(card)}</section>`).join('')}
    ${hasSteps || (stepper && !fields && !results) ? '' : `<section class="tablet-record size-full"><h4>Kontrol listesi</h4>${checkForm}</section>`}</div></section>`;
}

function shiftControls(state, readOnly, showStart = false) {
  if (readOnly && !state.shift) return panel('Vardiya', blank('Vardiya kapalı.'), true);
  if (!state.shift) return panel('Vardiya', actionForm('shift-start', field('Operatör adı', 'operator', 'text', 'maxlength="80"'), 'Vardiyayı başlat', { primary: true }), true);
  const started = new Date(state.shift.startedAt);
  const shiftStart = showStart && !Number.isNaN(+started) ? `<span>${esc(started.toLocaleString('tr-TR', { timeZone: 'Europe/Istanbul' }))}</span>` : '';
  return panel('Vardiya', `<div class="tablet-row"><strong>${esc(state.shift.operator)}</strong>${shiftStart}${pill('Vardiya açık', 'green')}
    ${readOnly ? '' : actionForm('shift-end', '', 'Vardiyayı bitir', { disabled: Boolean(state.activeBox) })}</div>`, true);
}

function assistance() {
  return `<div class="content-grid tablet-grid">
    ${panel('Arıza bildirimi', actionForm('fault', '<label>Arıza açıklaması<textarea name="description" rows="2" maxlength="240" required></textarea></label>', 'Arızayı bildir'))}
    ${panel('Yardım çağrısı', actionForm('help', '<label>Yardım nedeni<textarea name="description" rows="2" maxlength="240" required></textarea></label>', 'Yardım çağır'))}
  </div>`;
}

function orderStart(available) {
  if (!available) return '';
  const { priorityOrderId, orders } = available;
  const choices = options(orders.map(order => [order.id, `${order.id} · ${order.name} · ${order.quantity} adet`]), 'İş emri seçin');
  return panel('Bekleyen iş emrini aç', `<p>İlk sıradaki emir <strong>${esc(priorityOrderId)}</strong></p>
    ${actionForm('work-order-start', `<input type="hidden" name="priorityOrderId" value="${esc(priorityOrderId)}">
      <label>İş emri<select name="orderId" required>${choices}</select></label>
      <label>Gerekçe <span class="tablet-muted">(sıra dışı başlangıçta zorunlu)</span>
        <textarea name="reason" maxlength="240" rows="2"></textarea></label>`, 'İş emrini başlat', { primary: true })}`, true);
}

function conveyorSensorText(progress) {
  return `Sensörün okuduğu ${progress.sensorCount} / ${progress.target} ${progress.unit}`;
}

function renderTabletStation(station, { readOnly, state, completed }) {
  const area = areas[station];
  const giyotin = station === 'giyotin';
  const view = { station, readOnly, completed };
  const unavailable = state.orderUnavailable;
  const publishedStepper = state.template?.design.cards.some(card => card.kind === 'stepper' && card.visible);
  const waitingSteps = station === 'bantlama' && unavailable && !publishedStepper
    ? `<div class="content-grid tablet-grid">${tapingStepsPanel(state, { ...view, readOnly: true },
      'Adımları işaretlemek için rotasında Bantlama bulunan aktif bir iş emri, açık vardiya ve başlatılmış kutu gerekir.')}</div>`
    : '';
  const template = publishedTemplate(state, view);
  const templateContent = unavailable && template ? `<fieldset class="station-controls" disabled>${template}</fieldset>` : template;
  const progress = state.stationProgress;
  const step = state.stationStep;
  return `<section class="tablet-station" data-current-station="${station}" aria-labelledby="tablet-station-title">
    <header class="tablet-station-heading"><h2 id="tablet-station-title">${step ? 'İstasyon işlemi' : area.title}</h2>
      ${progress ? `<p><strong>${esc(progress.id)}</strong> · ${esc(progress.name)}</p>
        ${progress.sensorCount != null ? `<p role="status" aria-atomic="true" data-conveyor-sensor-count>${esc(conveyorSensorText(progress))}</p>
          <p>Doğrulanan çıkış ${esc(progress.completed)} / ${esc(progress.target)} ${esc(progress.unit)}</p>` :
          `<p>Gerçekleşen ${esc(progress.completed)} / ${esc(progress.target)} ${esc(progress.unit)} · Kalan ${esc(progress.remaining)} ${esc(progress.unit)}</p>`}` : ''}
      ${progress && state.erpOrder?.stationOrderId ? `<p class="tablet-muted">İstasyon emri ${esc(state.erpOrder.stationOrderId)}
        ${state.erpOrder.operationSeq == null ? '' : ` · Operasyon ${esc(state.erpOrder.operationSeq)}`}</p>` : ''}
      ${giyotin ? '' : step ? `<p class="subtitle" data-station-step>${esc(step.reason || step.label)}</p>` :
          `<p class="subtitle">${area.subtitle}</p>`}</header>
    <fieldset class="station-controls${state.template?.design?.shiftPosition === 'compact' ? ' station-shift-compact' : ''}"${readOnly ? ' disabled' : ''}>
      ${state.shift ? details(`Vardiya · ${esc(state.shift.operator)}`, shiftControls(state, readOnly, giyotin), 'shift') : shiftControls(state, readOnly)}</fieldset>
    ${!readOnly && !giyotin ? orderStart(state.workOrderStart) : ''}
    ${state.conveyorControl ? `<div data-conveyor-panel>${conveyorPanel(state.conveyorControl, !readOnly || state.staffConveyorCommands, state.erpOrder?.key)}</div>` : ''}
    ${giyotin ? `<fieldset class="station-controls" data-giyotin-panel${readOnly ? ' disabled' : ''}>${giyotinOrderPanel(state, readOnly)}</fieldset>` : ''}
    <fieldset class="station-controls station-work"${readOnly || !state.shift ? ' disabled' : ''}>
      ${giyotin || unavailable || state.erpDelivery ? waitingSteps ? details('Bantlama adımları', waitingSteps, 'waiting-steps') : '' : area.render(state, view)}
      ${giyotin ? (!state.protocol4 && state.giyotinRecords && !unavailable ?
        details('Yetkili kesim kayıtları', `${area.render(state, view)}${templateContent ?? ''}`, 'giyotin-records') : '') : templateContent}
      ${readOnly ? '' : details('Arıza bildirimi ve yardım', assistance(), 'assistance')}
    </fieldset>
    ${state.erpDelivery && !giyotin ? `<fieldset class="station-controls"${readOnly ? ' disabled' : ''}>${area.render(state, view)}</fieldset>` : ''}
  </section>`;
}

function monitoringSummary(data) {
  const { kpis } = SAMPLE_MONITOR_DATA.lineStatus;
  const actual = packedTotal(data) + data.boxes.filter(box => box.stage === 'exited' && box.outcome === 'good').length;
  const activeFaults = data.faults.filter(fault => fault.status !== 'resolved' && fault.kind === 'fault');
  const active = data.orders.find(order => ['active', 'pending_approval'].includes(order.status));
  const figures = [['Aktif emir', active?.id || 'Yok'], ['Üretim hedefi', active?.qty ?? '—'],
    ['Doğrulanan sağlam', actual], ['Aktif arıza', activeFaults.length]];
  if (data.demo) figures.unshift(['Örnek OEE', `%${kpis.oee}`]);
  return panel('Hat özeti', `${stats(figures)}
    ${activeFaults.length ? `<ul class="monitor-faults">${activeFaults.slice(0, 5).map(item => `<li>${esc(item.station)} · ${esc(item.text)}</li>`).join('')}</ul>` : ''}`, true);
}

function monitoringRecords(data) {
  const recent = data.boxes.filter(box => ['exited', 'packed', 'rejected'].includes(box.stage))
    .sort((a, b) => (b.completedAt ?? 0) - (a.completedAt ?? 0)).slice(0, 5);
  const rows = recent.map(box => `<div class="tablet-row"><strong>${esc(box.id)}</strong>${colorMark(box.color)}${pill(OUTCOMES[box.outcome], box.outcome === 'good' ? 'green' : 'amber')}</div>`).join('');
  const statuses = { active: 'Aktif', queued: 'Sırada', completed: 'Tamamlandı', pending_approval: 'Onay bekliyor' };
  const queue = data.orders.map(order => `<div class="tablet-row"><strong>${esc(orderLabel(order))}</strong><span>${order.qty} kutu</span>${pill(statuses[order.status])}</div>`).join('');
  return `<div class="content-grid tablet-grid">${panel('Son 5 ürün · Kalite', rows ? `<div class="tablet-list">${rows}</div>` : blank('Henüz ürün kaydı yok.'))}
    ${panel('İş emirleri', queue ? `<div class="tablet-list">${queue}</div>` : blank('Henüz iş emri yok.'))}</div>`;
}

async function requestData(path, body) {
  const options = { cache: 'no-store' };
  if (body) Object.assign(options, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(typeof result.detail === 'string' ? result.detail : 'İşlem alanlarını kontrol edin.'), { status: response.status });
  return result;
}

function mountWorkspace(root, mode, lockedStation) {
  const monitoring = mode === 'monitor';
  const preview = mode === 'tablet-preview';
  const canOperate = mode === 'tablet';
  const readOnly = !canOperate;
  const initialStation = new URLSearchParams(location.search).get('istasyon');
  let current = monitoring ? (Object.hasOwn(areas, initialStation) ? initialStation : 'bantlama') : lockedStation;
  let data;
  let pending = 0;
  let reading = false;
  let dirty = false;
  let tapingProgress = 0;
  let pendingCut;
  let legacyGiyotinRecords;
  let queue = Promise.resolve();
  const path = monitoring ? '/api/workspace/monitoring' : `/api/workspace/tablet/${lockedStation}`;

  root.innerHTML = `${monitoring ? `<div class="monitor-page-nav"><a class="tab-button" href="/">MES Kontrol Paneli</a><a class="tab-button" data-designer-link href="/atolye-onizleme">Kiosk Tasarımcı</a></div><div id="monitor-summary"></div>` : ''}
    <div class="station-toolbar">${monitoring ? `<label class="station-picker" for="station-select">İstasyon
      <select id="station-select">${Object.entries(areas).map(([id, area]) => `<option value="${id}"${id === current ? ' selected' : ''}>${area.title}</option>`).join('')}</select></label>` : ''}
      ${preview ? '<span class="badge gray">Önizleme</span>' : ''}<p class="station-sample-note"><strong>Deneme ortamı</strong> · Örnek iş emirleri ve operatör girişleri</p></div>
    <p class="tablet-feedback" role="status" aria-live="polite" tabindex="-1"></p>
    <div id="tablet-container"><p class="station-loading" role="status">İstasyon verisi yükleniyor…</p></div>${monitoring ? '<div id="monitor-records"></div>' : ''}`;
  const outlet = root.querySelector('#tablet-container');
  const feedback = root.querySelector('.tablet-feedback');
  const picker = root.querySelector('#station-select');
  const stationState = () => monitoring ? data?.stations[current] : data;

  function paint() {
    const board = stationState();
    if (!board) return;
    const sampleNote = root.querySelector('.station-sample-note');
    sampleNote.hidden = !board.demo || (Boolean(board.protocol4 || board.erpOrder) && !readOnly);
    if (current === 'bantlama') {
      tapingProgress = readOnly ? completedTapingSteps(board.activeBox) : restoreTapingProgress(board);
    }
    const expanded = new Set([...outlet.querySelectorAll('details[open]')].map(item => item.dataset.details));
    outlet.innerHTML = renderTabletStation(current, { readOnly, state: board, completed: tapingProgress });
    outlet.querySelectorAll('details').forEach(item => { if (expanded.has(item.dataset.details)) item.open = true; });
    if (monitoring) {
      root.querySelector('#monitor-summary').innerHTML = monitoringSummary(data);
      root.querySelector('#monitor-records').innerHTML = monitoringRecords(data);
    }
  }

  function notify(message, tone) {
    feedback.dataset.tone = tone;
    feedback.textContent = message;
  }

  async function refresh() {
    const currentBoard = stationState();
    if (reading || pending) return;
    reading = true;
    try {
      const next = await requestData(preview ? `${path}?preview=1` : path);
      if (!monitoring && next.canOperate !== canOperate) {
        location.reload();
        return;
      }
      const nextBoard = monitoring ? next.stations[current] : next;
      if (!readOnly && current === 'giyotin' && nextBoard.giyotinRecords === undefined
          && location.port === '18780' && ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)) {
        legacyGiyotinRecords ??= requestData('/api/workspace/line').then(line => line.pcMode === true, () => false);
        nextBoard.giyotinRecords = await legacyGiyotinRecords;
      }
      const giyotinChanged = current === 'giyotin' && (currentBoard?.giyotinLinkLost ||
        ['giyotinOrders', 'protocol4'].some(key =>
          JSON.stringify(nextBoard?.[key]) !== JSON.stringify(currentBoard?.[key])));
      const orderChanged = JSON.stringify(nextBoard?.erpOrder) !== JSON.stringify(stationState()?.erpOrder);
      const startOptionsChanged = JSON.stringify(nextBoard?.workOrderStart) !== JSON.stringify(currentBoard?.workOrderStart);
      const measurementsChanged = JSON.stringify(nextBoard?.lineMeasurements) !== JSON.stringify(stationState()?.lineMeasurements);
      const progress = nextBoard?.stationProgress;
      if (current === 'konveyor' && progress?.sensorCount != null && progress.id === currentBoard?.stationProgress?.id) {
        const sensorCount = outlet.querySelector('[data-conveyor-sensor-count]');
        const text = conveyorSensorText(progress);
        if (sensorCount && sensorCount.textContent !== text) sensorCount.textContent = text;
        currentBoard.stationProgress.sensorCount = progress.sensorCount;
      }
      if (!pending && currentBoard?.conveyorControl && nextBoard.conveyorControl
          && (orderChanged || nextBoard.staffConveyorCommands !== currentBoard.staffConveyorCommands
            || JSON.stringify(nextBoard.conveyorControl) !== JSON.stringify(currentBoard.conveyorControl))) {
        currentBoard.staffConveyorCommands = nextBoard.staffConveyorCommands;
        updateConveyor(nextBoard.conveyorControl, nextBoard.erpOrder?.key);
      }
      if (!pending && !dirty && (!data || next.revision !== data.revision || orderChanged || measurementsChanged || startOptionsChanged
        || JSON.stringify(nextBoard?.stationStep) !== JSON.stringify(currentBoard?.stationStep)
        || JSON.stringify(nextBoard?.stationProgress) !== JSON.stringify(currentBoard?.stationProgress)
        || nextBoard?.emptyBoxesAvailable !== currentBoard?.emptyBoxesAvailable
        || nextBoard?.erpDelivery?.status !== currentBoard?.erpDelivery?.status
        || JSON.stringify(nextBoard?.materialOrder) !== JSON.stringify(currentBoard?.materialOrder)
        || (monitoring && JSON.stringify(next.orders) !== JSON.stringify(data.orders))
        || nextBoard?.orderUnavailable?.code !== currentBoard?.orderUnavailable?.code)) {
        data = next;
        paint();
      } else if (!pending && measurementsChanged && !orderChanged && nextBoard?.lineMeasurements) {
        const form = outlet.querySelector('[data-task="match"]');
        const select = form?.elements.lineSelection;
        if (select) {
          const previous = select.value;
          select.innerHTML = measurementOptions(nextBoard.lineMeasurements);
          if ([...select.options].some(option => option.value === previous)) select.value = previous;
          form.querySelector('button').disabled = nextBoard.lineMeasurements.length === 0;
          form.querySelector('[data-waiting-measurement]').hidden = nextBoard.lineMeasurements.length > 0;
          data.lineMeasurements = nextBoard.lineMeasurements;
        }
      } else if (!pending && giyotinChanged) {
        const panel = outlet.querySelector('[data-giyotin-panel]');
        if (!panel) return;
        const focused = panel.contains(document.activeElement) ? document.activeElement : null;
        const task = focused?.closest('form')?.dataset.task;
        if (task === 'giyotin-reconcile' && nextBoard.protocol4?.review?.id === focused.form.elements.reviewId.value) return;
        const recordsOpen = panel.querySelector('[data-details="giyotin-device-records"]')?.open;
        if (monitoring) data.stations[current] = nextBoard;
        else data = next;
        panel.innerHTML = giyotinOrderPanel(nextBoard, readOnly);
        const records = panel.querySelector('[data-details="giyotin-device-records"]');
        if (recordsOpen && records) records.open = true;
        if (task) panel.querySelector(`[data-task="${task}"] button:enabled`)?.focus({ preventScroll: true });
      }
    } catch (error) {
      if ([401, 403].includes(error.status)) {
        data = undefined;
        dirty = false;
        outlet.replaceChildren();
        notify(error.message, 'error');
      }
      else if (!data) notify(error.message, 'error');
      else if (!monitoring && !pending && current === 'giyotin' && !currentBoard?.giyotinLinkLost) {
        currentBoard.giyotinLinkLost = true;
        const cutPanel = outlet.querySelector('[data-giyotin-panel]');
        if (cutPanel) cutPanel.innerHTML = giyotinOrderPanel(currentBoard, readOnly);
      }
      else if (!pending && currentBoard?.conveyorControl) {
        updateConveyor({ enabled: false, startReason: 'MES bağlantısı kesildi.' });
      }
    } finally {
      reading = false;
    }
  }

  function updateConveyor(control, orderKey) {
    const board = stationState();
    const section = outlet.querySelector('[data-conveyor-panel]');
    if (!section || !board?.conveyorControl) return;
    const task = section.contains(document.activeElement) ? document.activeElement.closest('form')?.dataset.task : null;
    board.conveyorControl = control;
    section.innerHTML = conveyorPanel(control, !readOnly || board.staffConveyorCommands, orderKey);
    if (task) section.querySelector(`[data-task="${task}"] button:enabled`)?.focus({ preventScroll: true });
  }

  picker?.addEventListener('change', () => {
    current = picker.value;
    const url = new URL(location.href);
    url.searchParams.set('istasyon', current);
    history.replaceState(null, '', url);
    paint();
  });

  function updateTapingControls() {
    const form = outlet.querySelector('[data-task="finish"]');
    const box = stationState()?.activeBox;
    if (!form || !box || box.paused) return;
    const good = form.elements.outcome.value === 'good';
    form.querySelector('[data-outcome-reason]').hidden = good;
    form.elements.reason.disabled = good;
    form.elements.reason.required = !good;
    const button = form.querySelector('button');
    button.hidden = good && tapingProgress < BANTLAMA_STEPS.length;
    button.textContent = good ? 'İş Tamamlandı' : 'Kalite sonucunu kaydet';
    return form;
  }

  function submit(action, fields, form) {
    const button = form?.querySelector('button');
    const lineCommand = isConveyorCommand(action);
    if (button?.disabled || button?.hidden || (pending && ['step', 'finish', 'cut', 'giyotin-order-complete', 'giyotin-start'].includes(action))) return;
    if (stationState()?.erpOrder && ['cut', 'start', 'step', 'pause', 'resume', 'finish', 'match', 'manual-exit', 'pack', 'park', 'seal', 'retry-erp'].includes(action)) {
      fields.orderKey = stationState().erpOrder.key;
    }
    if (action === 'receive-empty-boxes') fields.orderKey = stationState().materialOrder.key;
    if (action === 'match' && fields.lineSelection) {
      [fields.lineItemId, fields.measurement] = JSON.parse(fields.lineSelection);
      delete fields.lineSelection;
    }
    if (action === 'cut') {
      fields.orderId = stationState().orders[0].id;
      const payload = JSON.stringify(fields);
      if (pendingCut?.payload !== payload) {
        const random = crypto.getRandomValues(new Uint8Array(16));
        const requestId = Array.from(random, byte => byte.toString(16).padStart(2, '0')).join('');
        pendingCut = { payload, requestId };
      }
      fields.requestId = pendingCut.requestId;
    }
    const checkbox = action === 'step' ? form.querySelector('[data-taping-step]:enabled') : null;
    const stepFocus = document.activeElement === checkbox ? '[data-taping-step]:enabled' :
      document.activeElement === button ? '[data-action="stepper-advance"]' : null;
    if (button) button.disabled = true;
    if (checkbox) checkbox.disabled = true;
    const permitStatus = action === 'giyotin-start' ? outlet.querySelector('[data-giyotin-status]') : null;
    if (permitStatus) {
      permitStatus.textContent = giyotinModes.awaiting_permit;
      notify('', 'success');
    }
    pending += 1;
    queue = queue.then(async () => {
      try {
        if (lineCommand && stationState()?.staffConveyorCommands) {
          const next = await requestStaffConveyorCommand(action.slice('conveyor-'.length), fields.orderKey);
          updateConveyor(next.conveyor.control, next.conveyor.orderKey);
          notify(next.conveyor.control.pending ? '' : next.message, 'success');
          return;
        }
        const next = await requestData(`${path}/actions`, { action, fields });
        if (action === 'cut') pendingCut = undefined;
        if (lineCommand) {
          updateConveyor(next.board.conveyorControl, next.board.erpOrder?.key);
          notify(next.board.conveyorControl.pending ? '' : next.message, 'success');
          return;
        }
        if (current === 'giyotin') next.board.giyotinRecords ??= stationState()?.giyotinRecords;
        data = next.board;
        if (action === 'step') {
          tapingProgress = restoreTapingProgress(data);
          const stepper = outlet.querySelector('[data-bantlama-stepper]');
          stepper.innerHTML = tapingStepper(data, { readOnly, completed: tapingProgress });
          const resultForm = updateTapingControls();
          if (tapingProgress === BANTLAMA_STEPS.length) {
            notify('Tüm adımlar tamamlandı. Kontrol sonucunu kaydedin.', 'success');
            if (stepFocus) resultForm?.querySelector('button').focus();
          } else {
            if (stepFocus) stepper.querySelector(stepFocus)?.focus({ preventScroll: true });
            notify(next.message, 'success');
          }
        } else {
          dirty = false;
          paint();
          const message = action === 'finish' && fields.outcome === 'good' ? `İş Tamamlandı · ${next.message}` : next.message;
          notify(permitStatus ? '' : message, 'success');
        }
      } catch (error) {
        notify(error.message, 'error');
        if (permitStatus?.isConnected) permitStatus.textContent = giyotinPermitStatus(stationState(), readOnly);
        if (['seal', 'retry-erp', 'work-order-start'].includes(action)) dirty = false;
        if (button?.isConnected) button.disabled = false;
        if (checkbox?.isConnected) checkbox.disabled = false;
      } finally {
        pending -= 1;
        if (permitStatus && !pending && permitStatus.isConnected) void refresh();
      }
    });
  }

  if (!readOnly) {
    outlet.addEventListener('input', event => {
      if (!event.target.matches('[data-taping-step]')) dirty = true;
    });
    outlet.addEventListener('change', event => {
      const input = event.target;
      if (input.matches('[data-taping-step]') && input.checked) {
        input.checked = false;
        input.form.requestSubmit();
      }
      if (input.matches('[name="outcome"]') && current === 'bantlama') updateTapingControls();
      if (input.matches('[data-task="work-order-start"] select')) {
        input.form.elements.reason.required = input.value !== input.form.elements.priorityOrderId.value;
      }
    });
  }
  outlet.addEventListener('submit', event => {
    const form = event.target.closest('form[data-task]');
    if (!form) return;
    event.preventDefault();
    const action = form.dataset.task;
    if (readOnly && !(isConveyorCommand(action) && stationState()?.staffConveyorCommands)) return;
    const fields = Object.fromEntries(new FormData(form));
    if (current === 'bantlama' && stationState()?.activeBox) fields.activeBoxId = stationState().activeBox.id;
    if (action === 'step') {
      fields.index = tapingProgress;
      fields.checked = true;
    }
    submit(action, fields, form);
  });

  setInterval(() => {
    const clock = outlet.querySelector('[data-taping-clock]');
    const box = stationState()?.activeBox;
    if (clock && box) clock.textContent = duration(elapsedTaping(box, Date.now()));
  }, 500);
  setInterval(refresh, ['giyotin', 'konveyor'].includes(current) && !monitoring ? 1000 : 3000);
  void refresh();
}

const stationRoot = document.getElementById('station-workspace');
if (stationRoot) mountWorkspace(stationRoot, document.body.dataset.mode, document.body.dataset.station);
