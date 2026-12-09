const colorNames = new Map([
  ['red', 'Kırmızı'], ['yellow', 'Sarı'], ['blue', 'Mavi'], ['uncertain', 'Belirsiz'],
]);
const zone = 'Europe/Istanbul';
const dateFormat = new Intl.DateTimeFormat('tr-TR', { timeZone: zone, day: '2-digit', month: '2-digit', year: 'numeric' });
const timeFormat = new Intl.DateTimeFormat('tr-TR', { timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });

export function mountConveyorColors(workspace, feedback) {
  workspace.innerHTML = `<section class="card" aria-label="Konveyör renk ölçümleri">
    <p data-color-empty role="status">Renk kayıtları yükleniyor…</p>
    <table class="conveyor-color-table" aria-label="Konveyör renk kayıtları" hidden>
      <thead><tr><th scope="col">Tarih</th><th scope="col">Saat</th><th scope="col">Renk</th></tr></thead>
      <tbody></tbody>
    </table>
    <div class="actions conveyor-color-pages" data-color-pages hidden>
      <button type="button" data-color-previous>Önceki</button><span data-color-page role="status"></span>
      <button type="button" data-color-next>Sonraki</button>
    </div>
  </section>`;
  const table = workspace.querySelector('table');
  const empty = workspace.querySelector('[data-color-empty]');
  const pages = workspace.querySelector('[data-color-pages]');
  const pageLabel = pages.querySelector('[data-color-page]');
  const previous = pages.querySelector('[data-color-previous]');
  const next = pages.querySelector('[data-color-next]');
  let currentPage = 1;
  let reading = false;
  let lastData;

  async function load(page) {
    if (reading) return;
    reading = true;
    try {
      const response = await fetch(`/api/workspace/conveyor-colors?page=${page}`, {
        cache: 'no-store', signal: AbortSignal.timeout(9000),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      const version = JSON.stringify(data);
      if (lastData !== version) {
        const rows = data.items.map(item => {
          const row = document.createElement('tr');
          const stamp = new Date(item.at);
          for (const value of [dateFormat.format(stamp), timeFormat.format(stamp), colorNames.get(item.color) ?? 'Belirsiz']) {
            row.insertCell().textContent = value;
          }
          return row;
        });
        table.tBodies[0].replaceChildren(...rows);
        empty.textContent = 'Henüz Konveyör renk kaydı yok.';
        empty.hidden = !!rows.length;
        table.hidden = !rows.length;
        pages.hidden = data.pages === 1;
        pageLabel.textContent = `Sayfa ${data.page} / ${data.pages}`;
        previous.disabled = data.page === 1;
        next.disabled = data.page === data.pages;
        currentPage = data.page;
        lastData = version;
      }
      feedback.textContent = '';
      feedback.removeAttribute('data-error');
    } catch {
      if (!lastData) empty.hidden = true;
      feedback.textContent = lastData ? 'Bağlantı kesildi. Son alınan renk kayıtları gösteriliyor.' : 'Konveyör renk kayıtlarına ulaşılamıyor.';
      feedback.setAttribute('data-error', '');
    } finally {
      reading = false;
    }
  }

  previous.addEventListener('click', () => void load(currentPage - 1));
  next.addEventListener('click', () => void load(currentPage + 1));
  void load(1);
  setInterval(() => { if (currentPage === 1) void load(1); }, 4000);
}
