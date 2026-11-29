import assert from 'node:assert/strict';
import test from 'node:test';
import { renderSimulationSummary } from '../mes_web/static/simulation-mes.mjs';
import { bindAnyLogic } from '../mes_web/static/anylogic-panel.mjs';

test('shows the operations layout before a simulation starts', () => {
  const html = renderSimulationSummary({ state: 'ready', run: null }, 'operations');
  for (const heading of ['Anlık üretim özeti', 'Üretim akışı', 'Darboğaz ve kayıplar',
    'Operasyonel uyarılar', 'İş emri takibi', 'Renk sayaçları', 'Komut paneli']) {
    assert.ok(html.includes(heading), heading);
  }
  assert.match(html, /Hat girişi<\/span><strong>—<\/strong>/);
  assert.match(html, /Kırmızı deposu<\/span><strong>—<\/strong>/);
  assert.doesNotMatch(html, /Bant duruyor|<strong>0 kutu<\/strong>/);
});

test('keeps OEE sections visible with unavailable metrics as blanks', () => {
  const html = renderSimulationSummary({ state: 'ready', run: null }, 'oee');
  for (const heading of ['OEE özeti', 'Vardiya bilgileri', 'Üretim özeti', 'Ekipman performansı',
    'Arıza ve duruşlar', 'Kalite kayıtları', 'Renk performansı', 'Son üretim hareketleri']) {
    assert.ok(html.includes(heading), heading);
  }
  assert.match(html, /OEE<\/span><strong>—<\/strong>/);
  assert.match(html, /Depolama hareketi bekleniyor/);
});

test('populates both layouts from the simulation while leaving unreported OEE inputs blank', () => {
  const snapshot = {
    state: 'completed', run: { id: 'test-run', mode: 'TEST', scenario: 'T07' }, modelTime: 80, target: 3,
    metrics: {
      counters: { entered: 3, completed: 3 },
      inventory: { red: { count: 1, capacity: 20 } },
      events: [{ at: 38, message: 'DEPOLANDI;T07-01;kirmizi;' }],
    },
  };
  const operations = renderSimulationSummary(snapshot, 'operations');
  const oee = renderSimulationSummary(snapshot, 'oee');
  for (const html of [operations, oee]) {
    assert.match(html, /Depolanan<\/span><strong>3 kutu<\/strong>/);
    assert.match(html, /Kırmızı deposu<\/span><strong>1 \/ 20<\/strong>/);
  }
  assert.match(oee, /<td>38 sn<\/td><td>T07-01<\/td><td>Kırmızı<\/td>/);
  assert.match(oee, /Kalite<\/span><strong>—<\/strong>/);
});

test('adopts a desktop run with the AnyLogic tab closed and controls its native speed', async t => {
  const elements = new Map();
  const element = dataset => ({ dataset, addEventListener() {}, setAttribute() {} });
  const actions = ['start', 'pause', 'resume', 'stop'].map(simAction => element({ simAction }));
  const speeds = ['1', '5'].map(simSpeed => element({ simSpeed }));
  let refresh;
  let click;
  let command;
  let starts = 0;
  let snapshot = {
    available: true, can_control: true, state: 'running', speed: 3.5,
    run: { id: 'desktop-run', origin: 'desktop', mode: 'SUREKLI', scenario: 'T07' },
  };
  const panel = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, element({}));
      return elements.get(selector);
    },
    querySelectorAll: selector => selector === '[data-sim-speed]' ? speeds : actions,
    addEventListener: (_event, handler) => { click = handler; },
  };
  const document = globalThis.document;
  globalThis.document = { hidden: false };
  t.after(() => { globalThis.document = document; });
  t.mock.method(globalThis, 'setInterval', handler => { refresh = handler; });
  t.mock.method(globalThis, 'fetch', async (_path, options) => {
    if (options.body) {
      command = JSON.parse(options.body);
      snapshot = command.action === 'speed' ? { ...snapshot, speed: command.speed }
        : { ...snapshot, state: 'paused' };
    }
    return { ok: true, json: async () => snapshot };
  });
  const settled = () => new Promise(resolve => setImmediate(resolve));
  bindAnyLogic(panel, () => { starts += 1; });
  refresh();
  await settled();
  refresh();
  await settled();
  assert.equal(starts, 1);
  assert.match(elements.get('#anylogic-run').textContent, /AnyLogic masaüstü.*3,5×/);
  assert.equal(actions[0].disabled, true);
  assert.equal(actions[3].disabled, false);

  click({ target: { closest: selector => selector.includes('sim-action') ? actions[1] : null } });
  await settled();
  assert.equal(command.action, 'pause');
  assert.equal(command.run_id, 'desktop-run');
  assert.equal(command.speed, null);
  click({ target: { closest: selector => selector.includes('sim-speed') ? speeds[1] : null } });
  await settled();
  assert.equal(command.action, 'speed');
  assert.equal(command.speed, 5);
  assert.match(elements.get('#anylogic-run').textContent, /5×/);
});
