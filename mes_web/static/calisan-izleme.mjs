import { esc } from './atolye-onizleme-core.js?v=5';
import { conveyorControls, conveyorLineState, requestStaffConveyorCommand } from './conveyor-controls.mjs?v=3';

const builtInStations = {
  konveyor: { name: 'Konveyör' },
  bantlama: { name: 'Bantlama', count: 'Bantlanan kutu', unit: 'kutu', chart: 'Saatlik bantlama', output: 'Üretim ve kalite' },
  paketleme: { name: 'Paketleme', count: 'Koliye alınan kutu', unit: 'kutu', chart: 'Saatlik koliye alınan kutu', output: 'Paketleme kayıtları' },
  tekniker: { name: 'Tekniker', count: 'Tamamlanan teknik işlem', unit: 'işlem', chart: 'Saatlik tamamlanan teknik işlem', output: 'Teknik işlemler' },
  giyotin: { name: 'Giyotin', count: 'Kesilen bant', unit: 'bant', chart: 'Saatlik kesim adedi', output: 'Kesim ve kalite' },
};
let stations = builtInStations;
const statusLabel = {
  running: 'Çalışıyor', stopped: 'Durdu', paused: 'Duraklatıldı', idle: 'Boşta', maintenance: 'Bakımda',
  unmeasured: 'Vardiya açık · çalışma ölçümü yok',
  unknown: 'Hat durumu bilinmiyor',
};
const number = new Intl.NumberFormat('tr-TR');
const percent = new Intl.NumberFormat('tr-TR', { style: 'percent', maximumFractionDigits: 1 });
const clock = new Intl.DateTimeFormat('tr-TR', { timeZone: 'Europe/Istanbul', hour: '2-digit', minute: '2-digit' });
const date = new Intl.DateTimeFormat('tr-TR', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' });
const unavailable = 'Veri yok';
const amount = value => value == null ? unavailable : number.format(value);
const rate = (value, total) => value == null || !total ? unavailable : percent.format(value / total);

function duration(ms) {
  if (ms == null) return unavailable;
  if (ms > 0 && ms < 60_000) return '<1 dk';
  const minutes = Math.floor(ms / 60_000);
  return `${Math.floor(minutes / 60)} sa ${String(minutes % 60).padStart(2, '0')} dk`;
}

function led(status) {
  return `<span class="watch-status" data-state="${status}"><i aria-hidden="true"></i>${statusLabel[status]}</span>`;
}

function control(id, expanded = false) {
  const label = esc(`${stations[id].name} ayrıntısını ${expanded ? 'küçült' : 'büyüt'}`);
  return `<button type="button" class="watch-expand" data-open="${expanded ? '' : id}" aria-label="${label}" title="${label}" aria-expanded="${expanded}"><i aria-hidden="true"></i></button>`;
}

function metrics(rows) {
  return `<dl class="watch-metrics">${rows.map(([label, value, tone]) => `<div><dt>${esc(label)}</dt><dd${tone ? ` class="watch-${tone}"` : ''}>${esc(value)}</dd></div>`).join('')}</dl>`;
}

function orderMetrics(progress, unit) {
  if (!progress) return [['İş emri', 'Aktif iş emri yok']];
  return [
    ['İş emri', [progress.id, progress.name].filter(Boolean).join(' · ')],
    ...(progress.sensorCount == null ? [] : [['Sensörün okuduğu / Hedef', `${amount(progress.sensorCount)} / ${amount(progress.target)} ${unit}`]]),
    [progress.sensorCount == null ? 'Tamamlanan / Hedef' : 'Doğrulanan çıkış / Hedef', `${amount(progress.completed)} / ${amount(progress.target)} ${unit}`],
  ];
}

function tabletLink(id) {
  const url = esc(new URL(stations[id].path || `/operations/${id}`, location.origin).href);
  return `<a class="watch-tablet-link" href="${url}" target="_blank" rel="noopener"
    aria-label="${esc(stations[id].name)} tablet ekranını aç (yeni sekme)">${url}</a>`;
}

function section(title, content, wide = false) {
  return `<section class="watch-section${wide ? ' watch-wide' : ''}"><h3>${esc(title)}</h3>${content}</section>`;
}

function employees(rows, unit) {
  if (!rows.length) return '<p>Bugün için vardiya kaydı yok.</p>';
  const headings = ['Çalışan', 'Vardiya başlangıcı', 'Vardiya bitişi', 'Aktif süre', `Kayıtlı ${unit}`, 'Durum'];
  return `<div class="watch-table-wrap" role="region" aria-label="Çalışan vardiyaları" tabindex="0"><table>
    <thead><tr>${headings.map(label => `<th scope="col">${esc(label)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row => `<tr${row.end == null ? ' class="watch-current"' : ''}>
      <th scope="row">${esc(row.operator)}</th><td>${clock.format(row.start)}</td><td>${row.end == null ? '—' : clock.format(row.end)}</td>
      <td>${esc(duration(row.activeMs))}</td><td>${amount(row.count)}</td><td>${row.end == null ? 'Görevde' : 'Vardiya bitti'}</td>
    </tr>`).join('')}</tbody></table></div>`;
}

function tasks(rows) {
  if (!rows.length) return '<p>Bugün için teknik işlem kaydı yok.</p>';
  return `<ul class="watch-tasks">${rows.map(row => {
    const state = row.status === 'resolved' ? 'Tamamlandı' : row.active ? 'Müdahalede' : row.status === 'accepted' ? 'Bekliyor' : 'Açık';
    return `<li><div><strong>${esc(row.station)} · ${esc(row.text)}</strong><span>${esc(row.id)} · ${row.kind === 'fault' ? 'Arıza' : 'Yardım'}</span></div><div><strong>${state}</strong><span>${esc(duration(row.activeMs))}</span></div></li>`;
  }).join('')}</ul>`;
}

function chart(hourly, hour, unit) {
  if (!hourly.some(Boolean)) return '<p>Bugün için grafiğe alınacak işlem kaydı yok.</p>';
  const max = Math.max(...hourly);
  const description = hourly.flatMap((value, index) => value ? [`${index}:00, ${value} ${unit}`] : []).join(' · ');
  return `<div class="watch-chart" role="img" aria-label="${esc(description)}"><div class="watch-bars" aria-hidden="true">${hourly.map((value, index) => {
    const time = `${String(index).padStart(2, '0')}:00`;
    return `<span class="watch-bar${index > hour ? ' watch-future' : ''}" title="${time} · ${value} ${unit}"><i style="--bar: ${value / max * 100}%"></i></span>`;
  }).join('')}</div><div class="watch-chart-axis" aria-hidden="true"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span></div></div>`;
}

function detailBody(id, data, hour) {
  const station = stations[id];
  const { activeMs, stoppedMs, idleMs, maintenanceMs, stopCount, reasons } = data.work;
  const { total, quality } = data;
  const output = [[station.count, amount(total)]];
  if (id === 'tekniker') {
    output.push(['Başlatılan müdahale', amount(data.interventions)], ['Devam eden görev', amount(data.ongoing)]);
  } else {
    output.push(['Günlük hedef', unavailable], ['Hedef gerçekleşmesi', unavailable]);
  }
  if (id === 'bantlama' || id === 'giyotin') {
    output.push(['Sağlam', amount(quality.good), 'good'], ['Hurda', amount(quality.scrap), 'scrap'], ['Hurda oranı', rate(quality.scrap, total), 'scrap']);
  }
  if (id === 'bantlama') output.push(['Yeniden işlem', amount(quality.rework), 'rework'], ['Yeniden işlem oranı', rate(quality.rework, total), 'rework']);
  if (quality.allowed) output.push(['İzinli geçiş', amount(quality.allowed)]);
  if (id === 'paketleme') output.push(['Hatalı paket', unavailable]);

  const performance = id === 'giyotin'
    ? [['OEE', unavailable], ['Kullanılabilirlik', unavailable], ['Performans', unavailable], ['Kalite oranı', rate(quality.good, total)]]
    : id === 'bantlama' ? [['Kalite oranı', rate(quality.good, total)]] : [];
  const reasonList = reasons.length ? `<div class="watch-reasons"><h4>Duruş ve bakım nedenleri</h4><ul>${reasons.map(reason => `<li>${esc(reason)}</li>`).join('')}</ul></div>` : '';

  return `<div class="watch-detail-grid">
    ${performance.length ? section('Performans', metrics(performance), id === 'giyotin') : ''}
    ${section('Çalışma ve duruş', metrics([['Çalışma', duration(activeMs)], ['Duruş', duration(stoppedMs)],
      ['Boşta', duration(idleMs)], ['Bakım', duration(maintenanceMs)], ['Planlanan süre', unavailable], ['Duruş sayısı', amount(stopCount)]]) + reasonList)}
    ${section(station.output, metrics(output), id === 'bantlama')}
    ${section('Çalışanlar', employees(data.workers, station.unit), true)}
    ${id === 'tekniker' ? section('Teknik müdahaleler', tasks(data.tasks), true) : ''}
    ${section(station.chart, chart(data.hourly, hour, station.unit), true)}
  </div>`;
}

function customDetail(station, hour) {
  return `<div class="watch-detail-grid">
    ${section('Vardiya', metrics([['Vardiya', station.shift || 'Kapalı'], ['Operatör', station.operator || '—']]))}
    ${section('İstasyon kayıtları', metrics([['Tamamlanan iş', amount(station.total)],
      ['Toplam çalışma', duration(station.activeMs)], ['Tablet sürümü', amount(station.version)]]))}
    ${section('Çalışanlar', employees(station.workers, 'iş'), true)}
    ${section('Saatlik tamamlanan iş', chart(station.hourly, hour, 'iş'), true)}
  </div>`;
}

const grid = document.querySelector('[data-watch-grid]');
const detail = document.querySelector('[data-watch-detail]');
const notice = document.querySelector('[data-watch-notice]');
const dateLabel = document.querySelector('[data-watch-date]');
let current = new URLSearchParams(location.search).get('istasyon');
let snapshot;
let fetching = false;
let connected = false;
let conveyorSending = false;
let conveyorFeedback = '';
let commandSequence = 0;
let lastDetailContent;
let lastCards;
const conveyorContent = new WeakMap();

grid.hidden = true;

function syncCards() {
  const custom = Object.fromEntries((snapshot.customStations || []).map(station => [station.id, station]));
  stations = { ...builtInStations, ...custom };
  const cards = Object.entries(stations).map(([id, station]) => `<article class="watch-card" aria-labelledby="watch-title-${id}" data-station-card="${id}">
    <header><h2 id="watch-title-${id}">${esc(station.name)}</h2><div class="watch-actions"><span data-led></span>${control(id)}</div></header>
    <div data-summary></div><footer>${tabletLink(id)}</footer></article>`).join('');
  if (cards === lastCards) return;
  const focusedCard = grid.contains(document.activeElement) ? document.activeElement.closest('[data-station-card]') : null;
  const focusSelector = document.activeElement?.matches('a') ? 'a' : 'button';
  grid.innerHTML = cards;
  if (focusedCard) grid.querySelector(`[data-station-card="${focusedCard.dataset.stationCard}"] ${focusSelector}`)?.focus({ preventScroll: true });
  lastCards = cards;
}

function renderConveyor(region, data, expanded = false) {
  const lineStatus = connected ? conveyorLineState(data.control) : 'unknown';
  region.querySelector('[data-led]').innerHTML = led(lineStatus);
  const body = region.querySelector('[data-summary], [data-detail-body]');
  const content = metrics([
    ...orderMetrics(data.stationProgress, 'kutu'),
    ['Vardiya', data.operator || 'Vardiya kapalı'],
  ]) + conveyorControls(data.control, {
    canCommand: true, orderKey: data.orderKey, sending: conveyorSending,
    feedback: conveyorFeedback, connected, showReadings: expanded,
  });
  if (conveyorContent.get(body) === content) return;
  const focusedForm = body.contains(document.activeElement) ? document.activeElement.closest('[data-task]') : null;
  body.innerHTML = content;
  conveyorContent.set(body, content);
  if (focusedForm) body.querySelector(`[data-task="${focusedForm.dataset.task}"] button:enabled`)?.focus({ preventScroll: true });
}

function render() {
  if (!snapshot) return;
  syncCards();
  if (!Object.hasOwn(stations, current)) current = null;
  dateLabel.textContent = date.format(new Date(`${snapshot.date}T00:00:00Z`));
  grid.hidden = Boolean(current);
  detail.hidden = !current;
  if (!current) {
    for (const [id, station] of Object.entries(stations)) {
      const data = snapshot.stations[id] || station;
      const card = grid.querySelector(`[data-station-card="${id}"]`);
      if (id === 'konveyor') {
        renderConveyor(card, data);
        continue;
      }
      card.querySelector('[data-led]').innerHTML = led(data.status);
      const orderRows = Object.hasOwn(data, 'stationProgress') ? orderMetrics(data.stationProgress, station.unit) : [];
      card.querySelector('[data-summary]').innerHTML = metrics([...orderRows,
        [`Bugün · ${station.count || 'Tamamlanan iş'}`, amount(data.total)],
        ['Bugünkü çalışma', duration(data.work?.activeMs ?? data.activeMs)]]);
    }
    return;
  }

  const station = stations[current];
  if (detail.dataset.station !== current || detail.querySelector('h2')?.textContent !== station.name) {
    detail.dataset.station = current;
    detail.innerHTML = `<header><h2 id="watch-detail-title">${esc(station.name)}</h2><div class="watch-actions"><span data-led></span>${control(current, true)}</div></header>
      <div data-detail-body></div>
      <footer class="watch-detail-footer">${tabletLink(current)}</footer>`;
    lastDetailContent = undefined;
  }
  const data = snapshot.stations[current] || station;
  if (current === 'konveyor') {
    renderConveyor(detail, data, true);
    return;
  }
  detail.querySelector('[data-led]').innerHTML = led(data.status);
  const content = data === station ? customDetail(station, snapshot.hour) : detailBody(current, data, snapshot.hour);
  if (content !== lastDetailContent) {
    const body = detail.querySelector('[data-detail-body]');
    const table = body.querySelector('.watch-table-wrap');
    const scroll = table?.scrollLeft;
    const focused = document.activeElement === table;
    body.innerHTML = content;
    const nextTable = body.querySelector('.watch-table-wrap');
    if (nextTable && scroll) nextTable.scrollLeft = scroll;
    if (focused) nextTable?.focus({ preventScroll: true });
    lastDetailContent = content;
  }
}

function selectStation(id) {
  const previous = current;
  current = id || null;
  const url = new URL(location.href);
  if (current) url.searchParams.set('istasyon', current);
  else url.searchParams.delete('istasyon');
  history.replaceState(null, '', url);
  render();
  const target = current ? detail.querySelector('button') : grid.querySelector(`[data-open="${previous}"]`);
  target?.focus();
  if (current) window.scrollTo({ top: 0, behavior: 'instant' });
}

document.querySelector('.watch-shell').addEventListener('click', event => {
  const button = event.target.closest('button[data-open]');
  if (button) selectStation(button.dataset.open);
});
document.querySelector('.watch-shell').addEventListener('submit', event => {
  const form = event.target.closest('form[data-task]');
  const action = { 'conveyor-start': 'start', 'conveyor-stop': 'stop' }[form?.dataset.task];
  if (!action) return;
  event.preventDefault();
  if (!connected || conveyorSending || form.querySelector('button').disabled) return;
  void sendConveyorCommand(action, new FormData(form).get('orderKey'));
});

async function sendConveyorCommand(action, orderKey) {
  conveyorSending = true;
  conveyorFeedback = '';
  commandSequence += 1;
  render();
  let refreshNeeded = false;
  try {
    const response = await requestStaffConveyorCommand(action, orderKey);
    snapshot.stations.konveyor = response.conveyor;
    if (!response.conveyor.control.pending) conveyorFeedback = response.message;
  } catch (error) {
    conveyorFeedback = error.status ? error.message : 'Komut sonucu MES’ten alınamadı.';
    if (!error.status) connected = false;
    refreshNeeded = true;
  } finally {
    conveyorSending = false;
    render();
    if (refreshNeeded) void refresh();
  }
}

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && current && snapshot) selectStation(null);
});

async function refresh() {
  if (fetching || conveyorSending) return;
  fetching = true;
  const sequence = commandSequence;
  try {
    const response = await fetch('/api/workspace/monitoring/dashboard', { cache: 'no-store', signal: AbortSignal.timeout(9000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const next = await response.json();
    if (sequence !== commandSequence) return;
    const previousResult = snapshot?.stations.konveyor.control.result;
    snapshot = next;
    connected = true;
    const nextControl = next.stations.konveyor.control;
    if (nextControl.pending || JSON.stringify(nextControl.result) !== JSON.stringify(previousResult)) conveyorFeedback = '';
    notice.hidden = true;
    render();
  } catch {
    if (sequence !== commandSequence) return;
    connected = false;
    notice.hidden = false;
    notice.textContent = snapshot ? 'Bağlantı kesildi. Son alınan istasyon kayıtları gösteriliyor.' : 'İstasyon kayıtlarına ulaşılamıyor.';
    render();
  } finally {
    fetching = false;
  }
}

setInterval(refresh, 3000);
void refresh();
