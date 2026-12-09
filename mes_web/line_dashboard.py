"""Read models for the physical line, station queues and settings."""

import json
from datetime import timedelta

from .cutting_workflow import TAPES_PER_BOX
from .erp_contract import delivery_summary
from .manual_coating import manual_coating_order_key
from .station_access import LAN_TABLET_STATIONS, STATIONS, STATION_PORTS
from .store import parse_iso_text
from .tablet_production import boxes_per_package, has_packing_route, panel_activation_reason


LINE_STATIONS = {
    'giyotin': 'Giyotin', 'bantlama': 'Kaplama (Bantlama)',
    'konveyor': 'Konveyör / Renk', 'paketleme': 'Paketleme',
}


def queued_orders(runtime):
    work = runtime['workOrders']
    return [work['ordersById'][key] for key in work['orderSequence'] if work['ordersById'][key]['status'] == 'queued']


def order_identity(order):
    return {'id': order['orderId'], 'name': order['stockName'] or order['stockCode'],
            'target': order['quantity'], 'remaining': order['remainingQty'], 'status': order['status']}


def station_progress(station, board, order):
    if not order or station not in order.get('stationOrders', {}) or not board.get('erpOrder'):
        return None
    target = order['stationOrders'][station]['target_qty']
    boxes = board.get('boxes', [])
    if station == 'giyotin':
        done = board['erpOrder']['cutTapes']
        target = board['erpOrder']['cutTapesTarget']
    elif station == 'bantlama':
        done = sum(box['outcome'] == 'good' for box in boxes)
    elif station == 'konveyor':
        done = sum(box['stage'] in {'exited', 'packed'} for box in boxes)
    else:
        done = sum(box['stage'] == 'packed' for box in boxes) // boxes_per_package(order)
    progress = {'id': order['orderId'], 'name': order['stockName'] or order['stockCode'], 'target': target, 'completed': done,
                'remaining': max(0, target - done), 'unit': order['stationOrders'][station]['unit']}
    if station == 'konveyor':
        progress['sensorCount'] = board.get('sensorCount', 0)
    return progress


def station_step(station, board, progress):
    if not progress:
        return 'waiting', 'Emir bekliyor', (board.get('orderUnavailable') or {}).get('message') or 'Aktif iş emri yok.'
    if not progress['remaining'] and station != 'paketleme':
        return 'done', 'Tamamlandı', ''
    if not board.get('shift'):
        return 'blocked', 'Vardiya kapalı', 'Vardiyayı açın.'
    if station == 'paketleme' and board.get('carton', {}).get('stage') == 'parked':
        return 'blocked', 'Beklemeye alındı', board['carton'].get('reason') or 'Paketlemeye devam edin.'
    if station == 'paketleme' and not progress['remaining']:
        return 'ready', 'Koli kapanışı', 'Koli kapanışını onaylayın.'
    if station == 'giyotin':
        device = board.get('protocol4')
        if device:
            if device['mode'] == 'running':
                return 'running', 'Çevrim sürüyor', ''
            if device['mode'] == 'permitted':
                return 'ready', 'Çevrim izni hazır', 'Operatörün çevrimi başlatması bekleniyor.'
            if device['mode'] == 'review':
                return 'blocked', 'Uzlaştırma bekliyor', 'Son çevrimi inceleyin.'
            if device['mode'] == 'offline':
                return 'blocked', 'Bağlantı bekliyor', 'ESP32 ve Nano bağlantısı bekleniyor.'
            if not device['canStart']:
                return 'waiting', 'Cihaz bekleniyor', 'Nano’dan güncel çevrim durumu bekleniyor.'
        return 'ready', 'Kesime hazır', 'Giyotin çevrimini başlatın.' if device else 'Kesim kaydını girin.'
    if station == 'bantlama':
        if box := board.get('activeBox'):
            if box.get('paused'):
                return 'blocked', 'Beklemeye alındı', box.get('pauseReason') or 'Bantlamaya devam edin.'
            return 'running', 'Bantlanıyor', 'Kutunun sıradaki bantlama adımını tamamlayın.'
        if not board.get('emptyBoxesAvailable'):
            return 'waiting', 'Boş kutu bekliyor', 'Malzeme kioskunda boş kutu girişi bekleniyor.'
        if sum(board.get('cut', {}).values()) - sum(board.get('used', {}).values()) < TAPES_PER_BOX:
            return 'waiting', 'Kesim bekliyor', 'Giyotinden iki doğrulanmış bant parçası bekleniyor.'
        return 'ready', 'Bantlamaya hazır', 'Kutuyu başlatın.'
    stages = {box['stage'] for box in board.get('boxes', [])}
    if station == 'konveyor':
        control = board.get('conveyorControl') or {}
        if control.get('motor') == 'run':
            reason = ('Ölçümü bantlanmış kutuyla eşleştirin.' if stages & {'handoff', 'transit'}
                      else 'Bant çalışıyor · Bantlamadan kutu bekleniyor.')
            return 'running', 'Bant çalışıyor', reason
        if 'handoff' not in stages:
            if 'transit' in stages:
                return 'waiting', 'Hat çıkışı bekliyor', 'Konveyördeki kutunun robot bırakma kaydı bekleniyor.'
            return 'waiting', 'Kutu bekliyor', 'Bantlamadan kutu bekleniyor.'
        if board.get('lineMeasurements'):
            return 'ready', 'Ölçüm hazır', 'Ölçümü kutuyla eşleştirin.'
        if board.get('manualConveyor'):
            return 'ready', 'Operatör teslimi', 'Kutunun paketlemeye fiziksel teslimini kaydedin.'
        reason = control.get('startReason')
        return 'blocked', 'Bant duruyor', reason or 'Konveyörü başlatın ve renk ölçümünü bekleyin.'
    if 'exited' in stages:
        return 'ready', 'Paketlemeye hazır', 'Kutuyu paketleyin.'
    return 'waiting', 'Kutu bekliyor', 'Konveyörden doğrulanmış kutu çıkışı bekleniyor.'


def line_snapshot(runtime, state, boards, equipment, url, giyotin, *, tablet_ipv4=None):
    work = runtime['workOrders']
    orders = work['ordersById']
    active = orders.get(work['activeOrderId'])
    queue = queued_orders(runtime)
    integration = runtime['erpIntegration']
    error_details = []
    events_by_order = {}
    for event in integration['events'].values():
        events_by_order.setdefault(event['work_order_no'], []).append(event)

    def order_view(order):
        order_id = order['orderId']
        run = runtime['cuttingWorkflow']['tabletRuns'].get(manual_coating_order_key(order), {})
        boxes = run.get('boxes', [])
        route = order_id in integration['routes']
        delivery, errors = delivery_summary(events_by_order.get(order_id, [])) if route else ('unavailable', [])
        for row in errors:
            body = json.loads(row['body'])
            error_details.append({'order': order_id, 'operation': body.get('mes_job_id'), 'sequence': body.get('operation_seq'),
                                  'status': row.get('outcome'), 'attempts': row['attempts'],
                                  'at': row.get('last_attempt_at') or row.get('received_at')})
        view = order_identity(order)
        good = order['completedQty']
        bad = None
        if has_packing_route(order):
            good = sum(row['stage'] == 'packed' for row in boxes) // boxes_per_package(order)
            bad = sum(row['stage'] == 'rejected' for row in boxes)
            view['remaining'] = max(0, view['target'] - good)
        return {**view, 'good': good, 'bad': bad, 'erp': delivery, 'activationReason': panel_activation_reason(order),
                'ferp': (run.get('erpDelivery') or {}).get('status') if not route else None}

    current = order_view(active) if active else None
    waiting = [order_view(order) for order in queue]
    completed = [order_view(order) for order in sorted(orders.values(), key=lambda row: row['completedAt'], reverse=True)
                 if order['status'] == 'completed']
    stations = []
    faults = {row['station']: row for row in reversed(state['faults'])
              if row['kind'] == 'fault' and row['status'] != 'resolved'}
    for key, label in LINE_STATIONS.items():
        step = boards[key]['stationStep']
        if fault := faults.get(STATIONS[key]):
            step = {'tone': 'blocked', 'label': 'Arıza bildirildi', 'reason': fault['text']}
        stations.append({'id': key, 'name': label, 'tone': step['tone'], 'status': step['label'], 'reason': step['reason']})
    fault = next((row for row in state['faults'] if row['kind'] == 'fault' and row['status'] != 'resolved'), None)
    if fault:
        reason = f"{fault['station']} · {fault['text']}"
    elif not active:
        reason = 'Sıradaki emrin başlatılması bekleniyor.' if waiting else 'ERP’den iş emri bekleniyor.'
    elif active['status'] == 'pending_approval':
        reason = 'Açık iş emrinin kapanış onayı bekleniyor.'
    else:
        station = next((item for item in stations if item['tone'] == 'running'), None)
        station = station or next((item for item in stations if item['tone'] != 'done'), stations[0])
        reason = f"{station['name']} · {station['reason'] or station['status']}"

    connections = equipment['connection']
    links = [{'id': key, 'name': title, 'url': str(url.replace(
        scheme='http', hostname=str(tablet_ipv4.ip) if tablet_ipv4 and key in LAN_TABLET_STATIONS else url.hostname,
        port=STATION_PORTS[key], path='/', query='')),
              'preview': f'/operations/{key}?preview=1'} for key, title in STATIONS.items()]
    return {'active': current, 'queue': waiting, 'completed': completed, 'reason': reason, 'flow': stations,
            'stations': links, 'parameters': parameter_cards(equipment, giyotin), 'erpErrors': error_details,
            'history': work['transitionLog'], 'logs': equipment['recent_logs'],
            'connections': {'mqtt': connections['mqtt'], 'esp32': connections['bridge'],
                            'mega': connections['mega_status'], 'giyotin': {'last_seen_at': (giyotin or {}).get('last_seen_at'),
                                                                             'state': 'online' if (giyotin or {}).get('online') else 'offline'}}}


def parameter_cards(equipment, giyotin):
    connection, readings = equipment['connection'], equipment['parameter_readings']
    mega_online = connection['mega_status']['state'] == 'online'
    online_at = parse_iso_text(connection['mqtt']['last_online_at'])
    now = parse_iso_text(equipment['timestamps']['snapshot_at'])
    timeout = timedelta(seconds=connection['mega_heartbeat']['timeout_sec'])
    devices = {'giyotin': giyotin or {'online': False}}
    for key in ('konveyor', 'robot', 'color'):
        reading = readings.get(key, {})
        field_at = reading.get('field_at', dict.fromkeys(reading.get('values', {}), reading.get('at')))
        field_fresh = {}
        for field, stamp in field_at.items():
            at = parse_iso_text(stamp)
            field_fresh[field] = bool(mega_online and at and online_at and online_at <= at <= now and now - at <= timeout)
        devices[key] = {**reading, 'field_at': field_at, 'field_fresh': field_fresh,
                        'online': mega_online, 'fresh': any(field_fresh.values())}
    return devices
