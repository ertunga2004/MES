import { esc } from './atolye-onizleme-core.js?v=6';

const endpoint = '/api/workspace/monitoring/conveyor/commands';

export function conveyorLineState(control) {
  if (!control.megaOnline) return 'unknown';
  return control.motor === 'run' ? 'running' : 'stopped';
}

export function conveyorControls(control, {
  canCommand, orderKey, sending = false, connected = true, feedback = '', showReadings = true,
} = {}) {
  const link = online => !connected ? 'Bilinmiyor' : online ? 'Bağlı' : 'Çevrimdışı';
  const lineState = connected ? conveyorLineState(control) : 'unknown';
  const motor = { unknown: 'Bilinmiyor', running: 'Çalışıyor', stopped: 'Duruyor' }[lineState];
  const mode = connected && control.megaOnline ? ({ auto: 'Otomatik', manual: 'Manuel' }[control.mode] || 'Bilinmiyor') : 'Bilinmiyor';
  const result = control.result;
  const message = sending ? 'Komut gönderiliyor…'
    : control.pending ? 'Cihaz yanıtı bekleniyor.'
    : result?.state === 'unconfirmed' ? 'Cihaz yanıtı doğrulanamadı.'
    : result?.state === 'confirmed' && control.megaOnline
      ? (result.command === 'start' ? 'Mega otomatik modu onayladı.' : 'Mega bandın durduğunu bildirdi.') : '';
  const reason = !connected ? 'MES bağlantısı kesildi.'
    : control.startReason || (control.megaOnline && control.mode === 'auto' ? 'Konveyör otomatik modda.' : '');
  const status = feedback || (connected ? message || reason : reason);
  const button = (command, label, enabled) => `<form data-task="conveyor-${command}">
    ${command === 'start' ? `<input type="hidden" name="orderKey" value="${esc(orderKey || '')}">` : ''}
    <button type="submit" class="preset-button"${sending || !connected || !enabled ? ' disabled' : ''}>${label}</button>
  </form>`;

  const readings = showReadings ? `<dl class="conveyor-readings">${[
    ['MQTT broker', link(control.brokerOnline)], ['ESP32', link(control.esp32Online)],
    ['Mega', link(control.megaOnline)], ['Bant durumu (Mega)', motor], ['Mod (Mega)', mode],
  ].map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>` : '';
  return `${readings}
  ${canCommand ? `<div class="conveyor-buttons">
    ${button('start', 'Başlat', control.canStart && Boolean(orderKey))}
    ${button('stop', 'Durdur', control.canStop)}
  </div>` : ''}
  <p class="conveyor-feedback" role="status">${esc(status)}</p>
  ${control.startReason && reason !== status && connected ? `<p class="conveyor-feedback">${esc(reason)}</p>` : ''}`;
}

export async function requestStaffConveyorCommand(action, orderKey) {
  const response = await fetch(endpoint, {
    method: 'POST',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(action === 'start' ? { action, orderKey } : { action }),
    signal: AbortSignal.timeout(9000),
  });
  const payload = await response.json();
  if (!response.ok) {
    const message = typeof payload.detail === 'string' ? payload.detail : 'Konveyör komutu gönderilemedi.';
    throw Object.assign(new Error(message), { status: response.status });
  }
  return payload;
}
