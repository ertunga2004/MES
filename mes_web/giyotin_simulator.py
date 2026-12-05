"""In-process Giyotin kiosk demonstration. No hardware or transport adapter."""

from threading import RLock
from time import monotonic


class GiyotinCutSimulator:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.connected = True
        self.ready = True
        self.auto_complete = True
        self.requests = set()
        self.events = set()
        self.counts = {}
        self.cycle = None

    def receive(self, kind, request_id, event_id=None):
        with self.lock:
            cycle = self.cycle
            if not cycle or cycle['id'] != request_id or cycle['state'] not in {'requested', 'running'}:
                return False
            if not self.connected or self.clock() - cycle['sent'] >= 15:
                cycle['state'] = 'review'
                return False
            if kind == 'CUT_START':
                cycle['state'] = 'running'
            elif kind == 'CUT_DONE' and event_id and event_id not in self.events:
                self.events.add(event_id)
                order_key = cycle['order']
                self.counts[order_key] = self.counts.get(order_key, 0) + 1
                cycle['state'] = 'complete'
                return True
            return False

    def set_device(self, *, connected=True, ready=True, auto_complete=True):
        with self.lock:
            self.connected, self.ready, self.auto_complete = connected, ready, auto_complete
            if not connected:
                self._advance(None, False)

    def _advance(self, key, shift_open):
        cycle = self.cycle
        if not cycle or cycle['state'] not in {'requested', 'running'}:
            return
        elapsed = self.clock() - cycle['sent']
        if not self.connected or not shift_open or key != cycle['order'] or elapsed >= 15:
            cycle['state'] = 'review'
        elif self.auto_complete:
            if elapsed >= 4:
                self.receive('CUT_DONE', cycle['id'], f"done-{cycle['id']}")
            elif elapsed >= 1:
                self.receive('CUT_START', cycle['id'])

    def board(self, order, shift):
        with self.lock:
            key = order['key'] if order and order['open'] else None
            self._advance(key, bool(shift))
            state = self.cycle['state'] if self.cycle else 'idle'
            count = self.counts.get(order['key'], 0) if order else 0
            target = order['cutTapesTarget'] if order else 0
            reason = {
                'review': 'Sonucu doğrulayın. Yeni istek gönderilmedi.',
                'requested': 'Cihazın çevrime başlaması bekleniyor.',
                'running': 'Doğrulanmış çevrim sonucu bekleniyor.',
            }.get(state)
            if not reason:
                if not key:
                    reason = 'Giyotin adımı olan aktif bir iş emri gerekli.'
                elif not shift:
                    reason = 'Giyotin vardiyasını açın.'
                elif not self.connected:
                    reason = 'Sahte cihaz bağlantısı yok.'
                elif not self.ready:
                    reason = 'Sahte cihaz hazır değil.'
                elif count >= target:
                    reason = 'İş emri hedefi tamamlandı.'
            return {'simulated': True, 'state': state, 'count': count, 'target': target,
                    'canCut': not reason, 'reason': reason}

    def submit(self, order, shift, order_key, request_id):
        with self.lock:
            if request_id in self.requests:
                raise ValueError('Bu kesim isteği zaten işlendi.')
            board = self.board(order, shift)
            if not board['canCut']:
                raise ValueError(board['reason'])
            if order['key'] != order_key:
                raise ValueError('Aktif iş emri değişti. Ekranı yenileyin.')
            self.requests.add(request_id)
            self.cycle = {'id': request_id, 'order': order_key, 'state': 'requested', 'sent': self.clock()}
