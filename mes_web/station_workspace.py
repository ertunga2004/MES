"""Routes for the station-bound kiosk, staff dashboard and template designer."""

from contextlib import nullcontext
import os
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .anylogic_gateway import AnyLogicSession
from .anylogic_mqtt import AnyLogicMqttClient, mqtt_anylogic_enabled
from .anylogic_runner import SimulationError
from .conveyor_control import ConveyorCommandError
from .cutting_workflow import TAPES_PER_BOX
from .giyotin_runtime import GiyotinError, GiyotinRuntime
from .kiosk_designer import Section, Step, _clean_design, Design
from .line_dashboard import LINE_STATIONS, line_snapshot, queued_orders, station_progress, station_step
from .oee_state import WorkOrderTransitionReasonRequired
from .station_access import LOOPBACK, STATIONS, WorkspaceBoundary, listener_station
from .station_workflow import StationWorkflow, require, text
from .station_monitoring import monitoring_snapshot
from .tablet_production import (TABLET_ACTIONS, board_for_order, can_start_tablet_order, completed_giyotin_order,
                                giyotin_order_queue, material_order, production_monitoring, unavailable_order)
from .store import utc_now_text


HEADERS = {'Cache-Control': 'no-store', 'Content-Security-Policy': "frame-ancestors 'none'"}
CONVEYOR_PREVIEW_REASON = 'Bu ekran önizleme modunda. Fiziksel konveyör kontrolü kapalı.'
GIYOTIN_ACTIONS = {
    'giyotin-start': 'Kesim izni isteniyor.',
    'giyotin-pause': 'İzin kaldırma işlemi başlatıldı.',
    'giyotin-stop': 'İzin kaldırma işlemi başlatıldı.',
    'giyotin-reconcile': 'Çevrim uzlaştırması kaydedildi.',
    'giyotin-calibrate': 'Kalibrasyon onayı bekleniyor.',
    'giyotin-ping': 'Bağlantı sorgusu gönderildi.',
    'giyotin-status': 'Durum sorgusu gönderildi.',
}
GIYOTIN_ERRORS = {
    'offline': 'Canlı ESP32 ve Nano bağlantısını bekleyin.',
    'not_ready': 'Nano yeni işlem için hazır değil.',
    'blocked': 'Açık çevrim, komut veya uzlaştırma tamamlanmalı.',
    'order_or_shift_ended': 'Giyotin vardiyasını açın ve MES’te bir iş emri başlatın.',
    'order_changed': 'Aktif iş emri değişti. Ekranı yenileyin.',
    'target_unavailable': 'Bu iş emri yeni çevrim için uygun değil.',
    'invalid_permit_quantity': 'İzin adedi 1 ile iş emrinde kalan kesim adedi arasında bir tam sayı olmalı.',
    'invalid_calibration': 'Kalibrasyon değerleri geçersiz.',
    'invalid_resolution': 'Uzlaştırma seçimi geçersiz veya kayıt değişti.',
    'publish_failed': 'MQTT isteği doğrulanamadı. Cihaz durumunu kontrol edin.',
}


class StationAction(BaseModel):
    action: str = Field(min_length=1, max_length=32)
    fields: dict[str, Any] = Field(default_factory=dict, max_length=48)


class StaffConveyorCommand(BaseModel):
    action: Literal['start', 'stop']
    orderKey: str | None = Field(default=None, max_length=160)


class StaffQueueChange(BaseModel):
    expected: list[str]
    orderIds: list[str]


class LocalOrder(BaseModel):
    orderId: str = Field(min_length=1, max_length=60, pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
    stockCode: str = Field(min_length=1, max_length=60)
    stockName: str = Field(min_length=1, max_length=120)
    color: Literal['red', 'yellow', 'blue']
    quantity: int = Field(ge=1, le=10000)


class AnyLogicCommand(BaseModel):
    action: Literal['start', 'pause', 'resume', 'stop', 'reset', 'speed']
    run_id: UUID | None = None
    mode: Literal['TEST', 'SUREKLI'] = 'TEST'
    scenario: str = Field(default='T07', pattern=r'^T(?:0[1-9]|1[0-4])$')
    speed: Literal[1, 2, 5, 10] | None = None


class TemplateCard(BaseModel):
    kind: Literal['order', 'instructions', 'steps', 'stepper', 'timer', 'progress', 'result', 'status', 'wip', 'downtime', 'actions', 'material', 'before', 'after', 'extra']
    size: Literal['small', 'medium', 'large', 'full'] = 'full'
    source: Literal['fixed', 'station', 'order'] = 'fixed'
    visible: bool = True
    title: str = Field(default='', max_length=80)
    body: str = Field(default='', max_length=1500)


class TemplateProgress(BaseModel):
    target: int = Field(ge=1, le=1_000_000)
    unit: str = Field(min_length=1, max_length=32)


class TemplateFeatures(BaseModel):
    timer: bool = False
    progress: TemplateProgress | None = None
    result: list[str] | None = Field(default=None, max_length=12)


class TemplateDraft(BaseModel):
    title: str = Field(min_length=1, max_length=60)
    layout: Literal['single', 'double', 'sidebar'] = 'single'
    shiftPosition: Literal['top', 'compact'] = 'top'
    instructions: str = Field(default='', max_length=1500)
    before: str = Field(default='', max_length=1500)
    after: str = Field(default='', max_length=1500)
    cards: list[TemplateCard] = Field(default_factory=list, max_length=14)
    steps: list[Step] = Field(default_factory=list, max_length=30)
    sections: list[Section] = Field(default_factory=list, max_length=20)
    features: TemplateFeatures = Field(default_factory=TemplateFeatures)


class TemplateChange(BaseModel):
    revision: int = Field(ge=0)
    design: TemplateDraft


class TemplatePublish(BaseModel):
    revision: int = Field(ge=0)


def json_write(request: Request):
    if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'JSON istek gerekli.')
    origin = request.headers.get('origin')
    if origin is not None and origin != f'{request.url.scheme}://{request.url.netloc}':
        raise HTTPException(403, 'İstek aynı MES adresinden gelmeli.')


class StationWorkspace:
    def __init__(self, app, static_dir, config, oee_manager, publish_giyotin, on_production, on_packing_closure,
                 *, conveyor=None, equipment_snapshot, on_order_changed):
        self.static_dir = static_dir
        self.pc_mode = os.environ.get('MES_WEB_WORKSPACE_PC_MODE') == '1'
        self.preview = os.environ.get('MES_WEB_WORKSPACE_LOCAL_PREVIEW') == '1'
        self.app = app
        self.workflow = StationWorkflow(oee_manager, demo=os.environ.get('MES_WEB_WORKSPACE_DEMO_DATA') == '1')
        self.oee_manager = oee_manager
        self.conveyor = conveyor if not (self.workflow.demo or self.preview) else None
        self.manual_conveyor = self.pc_mode and bool(self.conveyor is not None and not self.conveyor.enabled)
        self.giyotin = (
            GiyotinRuntime(config, oee_manager, self.giyotin_shift, publish_giyotin, on_production=on_production)
            if config.giyotin_protocol4_enabled else None
        )
        if self.preview and not config.mqtt_host:
            app.state.preview_giyotin_runtime = self.giyotin
        self.anylogic = runner = (
            AnyLogicMqttClient(config.root_dir) if mqtt_anylogic_enabled()
            else AnyLogicSession(config.root_dir, previous_state_path=config.oee_runtime_state_path)
        )
        app.state.anylogic = runner
        app.add_middleware(WorkspaceBoundary)
        router = APIRouter()

        @router.get('/tablet-eslestir')
        def former_pair_page(request: Request):
            if listener_station(request):
                return RedirectResponse('/', status_code=303, headers=HEADERS)
            raise HTTPException(404, 'Tablet ekranını kendi istasyon portundan açın.')

        @router.get('/bantlama', response_class=HTMLResponse)
        @router.get('/paketleme', response_class=HTMLResponse)
        @router.get('/konveyor', response_class=HTMLResponse)
        def short_tablet(request: Request):
            return self.tablet_page(request, request.url.path[1:])

        @router.get('/operations/{station}', response_class=HTMLResponse)
        def direct_tablet(station: str, request: Request):
            return self.tablet_page(request, station)

        @router.get('/monitoring', response_class=HTMLResponse)
        def direct_monitor(request: Request):
            return self.monitor_page(request)

        @router.get('/designer')
        def direct_designer(request: Request):
            return self.designer_redirect(request)

        @router.get('/api/workspace/tablet/{station}')
        def tablet_data(station: str, request: Request):
            self.check_station(request, station)
            runtime = self.oee_manager.read_state()
            state = self.workflow.read() if self.workflow.demo else self.workflow.view(runtime)
            board = self.board(state, station, runtime)
            preview = request.query_params.get('preview') == '1'
            board['canOperate'] = not preview
            if station == 'giyotin':
                board['giyotinRecords'] = not preview and self.pc_request(request) and self.cut_simulator() is None
                if preview and 'protocol4' in board:
                    board['protocol4'].update(canStart=False, canStop=False)
            if not preview and self.can_start_at_tablet(request, station):
                board['workOrderStart'] = self.tablet_order_start_options(runtime, board)
            if station == 'konveyor':
                board['staffConveyorCommands'] = not preview and listener_station(request) is None
                board['manualConveyor'] = self.manual_conveyor and not preview and self.pc_request(request)
                if preview:
                    board['conveyorControl'].update(canStart=False, canStop=False, startReason=CONVEYOR_PREVIEW_REASON)
            return JSONResponse(board, headers=HEADERS)

        @router.post('/api/workspace/tablet/{station}/actions', dependencies=[Depends(json_write)])
        def tablet_action(station: str, payload: StationAction, request: Request):
            require(request.query_params.get('preview') != '1', 'Bu ekran salt okunur.', 403)
            self.check_station(request, station)
            if payload.action == 'giyotin-order-complete':
                require(station == 'giyotin' and self.can_start_at_tablet(request, station),
                        'Tamamlama yalnızca Giyotin ekranından yapılabilir.', 403)
                key = text(payload.fields, 'orderKey', 'Güncel iş emrini', 160)
                try:
                    state, runtime = self.complete_giyotin_order(key)
                except OSError as error:
                    raise HTTPException(503, 'Giyotin tamamlama kaydı yazılamadı.') from error
                board = self.board(state, station, runtime)
                board['giyotinRecords'] = self.pc_request(request) and self.cut_simulator() is None
                return JSONResponse({'message': 'Giyotin iş emri tamamlandı.', 'board': board}, headers=HEADERS)
            if payload.action == 'giyotin-simulate-cut':
                simulator = self.cut_simulator()
                require(station == 'giyotin' and simulator is not None and self.pc_request(request),
                        'Kes yalnızca izole sahte Giyotin ekranında kullanılabilir.', 403)
                order_key = text(payload.fields, 'orderKey', 'İş emrini', 160)
                request_id = text(payload.fields, 'requestId', 'İstek kimliğini', 80)

                def submit(runtime):
                    state = self.workflow.view(runtime)
                    board = self.board(state, station, runtime)
                    try:
                        simulator.submit(board.get('erpOrder'), board.get('shift'), order_key, request_id)
                    except ValueError as error:
                        raise HTTPException(409, str(error)) from error
                    board['giyotinCut'] = simulator.board(board.get('erpOrder'), board.get('shift'))
                    return board

                board = self.oee_manager.with_locked_state(submit)
                return JSONResponse({'message': 'İstek gönderildi.', 'board': board}, headers=HEADERS)
            if payload.action == 'work-order-start':
                require(self.can_start_at_tablet(request, station), 'Emri üretim kioskundan veya Atölye MES başlatıcısıyla bu PC’de başlatın.', 403)
                order_id = text(payload.fields, 'orderId', 'İş emrini', 160)
                priority = text(payload.fields, 'priorityOrderId', 'Sıradaki iş emrini', 160)
                reason = payload.fields.get('reason', '')
                require(isinstance(reason, str) and len(reason.strip()) <= 240, 'Gerekçe en fazla 240 karakter olabilir.', 422)
                try:
                    result = self.oee_manager.start_work_order(order_id, transition_reason=reason,
                                                               kiosk_station=station, kiosk_priority=priority)
                except WorkOrderTransitionReasonRequired as error:
                    raise HTTPException(409, 'Emirler arasındaki bekleme için gerekçe girin.') from error
                except ValueError as error:
                    message = ('Önce açık iş emrini kapatın.' if str(error) == 'ACTIVE_WORK_ORDER_EXISTS'
                               else 'Seçilen iş emri artık başlatılamıyor.')
                    raise HTTPException(409, message) from error
                except OSError as error:
                    raise HTTPException(503, 'İş emri kaydedilemedi.') from error
                on_order_changed()
                runtime = result['state']
                board = self.board(self.workflow.view(runtime), station, runtime)
                board['workOrderStart'] = None
                return JSONResponse({'message': f'{order_id} iş emri başlatıldı.', 'board': board}, headers=HEADERS)
            if station == 'konveyor' and payload.action in {'conveyor-start', 'conveyor-stop'}:
                command = payload.action.removeprefix('conveyor-')
                order_key = payload.fields.get('orderKey')
                if command == 'start':
                    require(isinstance(order_key, str) and order_key, 'Güncel iş emrini seçin.', 422)
                message, _ = self.conveyor_action(request, command, order_key=order_key)
                return JSONResponse({'message': message, 'board': self.board(self.workflow.read(), station)}, headers=HEADERS)
            if station == 'konveyor' and payload.action == 'manual-exit':
                require(self.manual_conveyor and self.pc_request(request),
                        'Elle çıkış kaydı Atölye MES başlatıcısıyla bu PC’de kullanılabilir.', 403)
            if station == 'malzeme' and payload.action == 'receive-empty-boxes':
                state = self.workflow.read()
                message = self.oee_manager.receive_tablet_boxes(
                    payload.fields, state['shifts'].get(station), workspace_shift=not self.workflow.demo
                )
                return JSONResponse({'message': message, 'board': self.board(state, station)}, headers=HEADERS)
            if station == 'paketleme' and payload.action == 'retry-erp':
                order_key = payload.fields.get('orderKey')
                require(isinstance(order_key, str) and order_key, 'Koli kapanışının iş emrini seçin.', 422)
                on_packing_closure(order_key)
                return JSONResponse({'message': 'ERP aktarım dosyası hazır.', 'board': self.board(self.workflow.read(), station)},
                                    headers=HEADERS)
            if not self.workflow.demo and station in TABLET_ACTIONS and (
                payload.action in TABLET_ACTIONS[station] or payload.action in {'giyotin-start', 'template-record'}
            ):
                runtime = self.oee_manager.read_state()
                if not self.production_board(runtime, station):
                    raise HTTPException(409, unavailable_order(runtime, station)['message'])
            if station == 'giyotin' and self.giyotin is not None:
                message, state = self.giyotin_action(payload)
            else:
                message = None
                if station in TABLET_ACTIONS:
                    state = self.workflow.read()
                    if station == 'bantlama' and payload.action == 'shift-end':
                        require(not self.board(state, station)['activeBox'], 'Vardiya kapanmadan önce açık kutuyu tamamlayın.')
                    if payload.action in TABLET_ACTIONS[station]:
                        try:
                            message = self.oee_manager.edit_tablet_production(
                                station, payload.action, payload.fields, state['shifts'].get(station),
                                workspace_shift=not self.workflow.demo)
                        except OSError as error:
                            raise HTTPException(500, 'ERP istasyon kaydı yazılamadı.') from error
                        if message is not None and payload.action in {'cut', 'start', 'finish', 'match', 'manual-exit', 'seal'}:
                            on_production(utc_now_text())
                            if payload.action == 'seal':
                                on_packing_closure(payload.fields['orderKey'])
                        if not self.workflow.demo:
                            require(message is not None, 'Aktif ERP iş emri değişti. Ekranı yenileyin.')
                if message is None:
                    message, state = self.workflow.action(station, payload.action, payload.fields)
            return JSONResponse({'message': message, 'board': self.board(state, station)}, headers=HEADERS)

        @router.get('/api/workspace/line')
        def line_data(request: Request):
            runtime = self.oee_manager.read_state(strict=True)
            state = self.workflow.view(runtime)
            boards = {station: self.board(state, station, runtime) for station in LINE_STATIONS}
            snapshot = line_snapshot(runtime, state, boards, equipment_snapshot(), request.url,
                                     self.giyotin.reported_settings() if self.giyotin is not None else None,
                                     tablet_ipv4=config.tablet_ipv4)
            pc_mode = self.pc_request(request)
            active = snapshot['active']
            can_rollback = bool(pc_mode and active and active['id'] not in runtime['erpIntegration']['routes'])
            return JSONResponse({'pcMode': pc_mode, 'canRollbackActive': can_rollback,
                                 'orderActivationModule': config.module_id if pc_mode else None, **snapshot}, headers=HEADERS)

        @router.post('/api/workspace/line/local-order', dependencies=[Depends(json_write)])
        def local_order(request: Request, payload: LocalOrder):
            require(self.pc_request(request), 'Yerel iş emri bu PC’de oluşturulabilir.', 403)
            order = {
                'order_id': payload.orderId, 'stock_code': text({'value': payload.stockCode}, 'value', 'Stok kodunu', 60),
                'stock_name': text({'value': payload.stockName}, 'value', 'Ürün adını', 120),
                'quantity': payload.quantity, 'unit': 'adet', 'product_color': payload.color,
                'station_orders': [
                    {'station_code': station, 'station_order_id': f'{payload.orderId}-{station}',
                     'target_qty': payload.quantity * (TAPES_PER_BOX if station == 'giyotin' else 1), 'unit': 'adet'}
                    for station in TABLET_ACTIONS
                ],
            }
            try:
                self.oee_manager.import_work_orders([order], replace_existing=False, require_new=True)
            except ValueError as error:
                raise HTTPException(409, 'Bu iş emri numarası kullanımda veya rota kaydedilemedi.') from error
            except OSError as error:
                raise HTTPException(503, 'Yerel iş emri kaydedilemedi.') from error
            on_order_changed()
            return JSONResponse({'message': f'{payload.orderId} kuyruğa eklendi.'}, status_code=201, headers=HEADERS)

        @router.post('/api/workspace/line/queue', dependencies=[Depends(json_write)])
        def line_reorder(request: Request, payload: StaffQueueChange):
            try:
                self.oee_manager.reorder_work_orders(payload.orderIds, expected_ids=payload.expected)
            except ValueError as error:
                raise HTTPException(409, 'Kuyruk değişti. Güncel sırayı kontrol edin.') from error
            except OSError as error:
                raise HTTPException(503, 'Yeni kuyruk sırası kaydedilemedi.') from error
            on_order_changed()
            return JSONResponse({'message': 'Kuyruk sırası kaydedildi.'}, headers=HEADERS)

        @router.get('/api/workspace/monitoring')
        def monitor_data(request: Request):
            runtime = self.oee_manager.read_state()
            station_state = self.workflow.read() if self.workflow.demo else self.workflow.view(runtime)
            state = self.monitoring_state(station_state, runtime)
            return JSONResponse({'demo': self.workflow.demo,
                                 'revision': state['revision'], 'orders': state['orders'],
                                 'boxes': state['boxes'], 'faults': state['faults'], 'packed': state['packed'],
                                 'stations': {station: self.board(station_state, station, runtime) for station in STATIONS}},
                                headers=HEADERS)

        @router.get('/api/workspace/monitoring/dashboard')
        def monitor_dashboard(request: Request):
            runtime = self.oee_manager.read_state()
            station_state = self.workflow.read() if self.workflow.demo else self.workflow.view(runtime)
            state = self.monitoring_state(station_state, runtime)
            if self.giyotin is not None:
                state['cutLog'].extend(self.giyotin.production_records())
            dashboard = monitoring_snapshot(state, kiosks=runtime['stationKiosks'])
            dashboard['stations']['konveyor'] = self.conveyor_status(station_state, runtime)
            for station in ('bantlama', 'giyotin', 'paketleme'):
                board = self.board(station_state, station, runtime)
                dashboard['stations'][station]['stationProgress'] = board.get('stationProgress')
            return JSONResponse(dashboard, headers=HEADERS)

        @router.post('/api/workspace/monitoring/conveyor/commands', dependencies=[Depends(json_write)])
        def staff_conveyor_command(payload: StaffConveyorCommand, request: Request):
            if payload.action == 'start':
                require(bool(payload.orderKey and payload.orderKey.strip()), 'Güncel iş emrini seçin.', 422)
            message, _ = self._dispatch_conveyor(payload.action, order_key=payload.orderKey)
            runtime = self.oee_manager.read_state()
            state = self.workflow.read() if self.workflow.demo else self.workflow.view(runtime)
            return JSONResponse({'message': message, 'conveyor': self.conveyor_status(state, runtime)}, headers=HEADERS)

        @router.get('/api/workspace/giyotin/cycle')
        def giyotin_cycle(request: Request):
            active = self.giyotin.cycle_active() if self.giyotin is not None else None
            return JSONResponse({'active': active}, headers=HEADERS)

        @router.get('/api/workspace/anylogic')
        def anylogic_status(request: Request):
            return JSONResponse({**runner.status(), 'can_control': True}, headers=HEADERS)

        @router.get('/api/workspace/anylogic/frame')
        def anylogic_frame(request: Request):
            return JSONResponse(runner.frame(), headers=HEADERS)

        @router.post('/api/workspace/anylogic/command', dependencies=[Depends(json_write)])
        def anylogic_command(request: Request, payload: AnyLogicCommand):
            try:
                state = runner.command(payload.action, run_id=payload.run_id.hex if payload.run_id else None,
                                       mode=payload.mode, scenario=payload.scenario, speed=payload.speed)
            except SimulationError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            return JSONResponse({**state, 'can_control': True}, headers=HEADERS)

        @router.get('/api/workspace/anylogic/{run_id}/report')
        def anylogic_report(request: Request, run_id: UUID):
            path = runner.report(run_id)
            if path is None:
                raise HTTPException(404, 'Koşuya ait olay raporu bulunamadı.')
            return FileResponse(path, media_type='text/csv', filename=f'anylogic-{run_id.hex[:8]}.csv', headers=HEADERS)

        @router.get('/api/workspace/templates')
        def templates(request: Request):
            templates = self.workflow.read()['templates']
            return JSONResponse({station: row for station, row in templates.items() if station in STATIONS}, headers=HEADERS)

        @router.put('/api/workspace/templates/{station}', dependencies=[Depends(json_write)])
        def save_template(station: str, payload: TemplateChange, request: Request):
            require(station in STATIONS, 'İstasyon bulunamadı.', 404)
            require(len({card.kind for card in payload.design.cards}) == len(payload.design.cards), 'Kart türleri benzersiz olmalı.', 422)
            require(all(card.kind != 'stepper' or (station == 'bantlama' and card.size == 'full' and card.source == 'fixed')
                        for card in payload.design.cards), 'İş Adımları kartı Bantlama için sabit ve tam genişlikte olmalı.', 422)
            validated = _clean_design(Design(title=payload.design.title, instructions=payload.design.instructions,
                                             timer=payload.design.features.timer, result_options=payload.design.features.result or [],
                                             steps=payload.design.steps, sections=payload.design.sections))
            design = {**payload.design.model_dump(), **validated, 'station': station, 'slug': station}
            design['features']['result'] = validated['result_options'] or None

            def update(state):
                row = state['templates'].setdefault(station, {'revision': 0, 'draft': None, 'published': None})
                require(row['revision'] == payload.revision, 'Taslak değişti. Güncel sürümü açın.')
                row['revision'] += 1
                row['draft'] = design
                return row

            row, _ = self.workflow.edit(update)
            return JSONResponse(row, headers=HEADERS)

        @router.post('/api/workspace/templates/{station}/publish', dependencies=[Depends(json_write)])
        def publish_template(station: str, payload: TemplatePublish, request: Request):
            require(station in STATIONS, 'İstasyon bulunamadı.', 404)

            def update(state):
                row = state['templates'].get(station)
                require(row and row['revision'] == payload.revision, 'Güncel taslağı kaydedin.')
                require(row['draft']['steps'] or any(card['kind'] == 'stepper' and card['visible'] for card in row['draft']['cards']),
                        'Yayınlamak için en az bir adım ekleyin.', 422)
                row['published'] = {'version': row['revision'], 'design': row['draft']}
                return row

            row, _ = self.workflow.edit(update)
            return JSONResponse(row, headers=HEADERS)

        app.include_router(router)

    def giyotin_shift(self):
        return self.workflow.read()['shifts'].get('giyotin')

    def monitoring_state(self, state, runtime):
        if self.workflow.demo:
            return state
        production = production_monitoring(runtime)
        return {**state, **production, 'revision': state['revision'] + production['revision']}

    def production_board(self, runtime, station):
        orders = runtime['workOrders']
        active = orders['ordersById'].get(orders['activeOrderId'])
        if not self.workflow.demo and active and active.get('stationOrders', {}).keys() != TABLET_ACTIONS.keys():
            return {}
        return board_for_order(runtime, station)

    def pc_request(self, request):
        return bool(self.pc_mode and listener_station(request) is None and request.client
                    and request.client.host in LOOPBACK and request.url.hostname in LOOPBACK)

    def check_order_activation_devices(self):
        if self.giyotin is not None and self.giyotin.blocks_order_change():
            raise ValueError('Giyotin çevrimi veya cihaz izni sonuçlanmadan iş emri değiştirilemez.')
        if self.conveyor is not None:
            conveyor = self.conveyor.board()
            if conveyor['pending'] or conveyor['motor'] == 'run':
                raise ValueError('Konveyör durmadan ve bekleyen komut sonuçlanmadan iş emri değiştirilemez.')

    @staticmethod
    def check_station(request, station):
        require(station in STATIONS, 'İstasyon bulunamadı.', 404)
        port_station = listener_station(request)
        require(port_station is None or port_station == station, 'Bu port yalnız kendi istasyonuna hizmet verir.', 403)

    def can_start_at_tablet(self, request, station):
        return not self.workflow.demo and station in TABLET_ACTIONS and (
            listener_station(request) == station or self.pc_request(request)
        )

    @staticmethod
    def tablet_order_start_options(runtime, board):
        work_orders = runtime['workOrders']
        if not board['shift'] or work_orders['activeOrderId']:
            return None
        queue = queued_orders(runtime)
        candidates = [order for order in queue if can_start_tablet_order(order)]
        if not candidates:
            return None
        return {'priorityOrderId': queue[0]['orderId'],
                'orders': [{'id': order['orderId'], 'name': order['stockName'], 'quantity': order['quantity']}
                           for order in candidates]}

    def cut_simulator(self):
        if self.preview and self.giyotin is None:
            return getattr(self.app.state, 'giyotin_cut_simulator', None)
        return None

    def giyotin_completion_block(self, runtime):
        protocol = runtime['cuttingWorkflow']['protocol4']
        if protocol.get('pending') or protocol.get('review') or (self.giyotin and self.giyotin.blocks_order_change()):
            return 'Bekleyen Giyotin izni veya çevrim sonucu doğrulanmalı.'
        return None

    def complete_giyotin_order(self, key):
        def record(runtime):
            state = self.workflow.view(runtime)
            shift = state['shifts'].get('giyotin')
            require(shift and shift.get('operator'), 'Önce Giyotin vardiyasını açın.')
            reason = self.giyotin_completion_block(runtime)
            require(not reason, reason)
            completions = state['giyotinCompletions']
            queue = giyotin_order_queue(runtime, completions)['pending']
            require(queue and queue[0]['key'] == key, 'Giyotin iş emri sırası değişti. Güncel emri kontrol edin.')
            completions[key] = {**queue[0], 'operator': shift['operator'], 'completedAt': utc_now_text()}
            state['revision'] += 1
            runtime['stationWorkspace'] = state
            return state, runtime

        with self.giyotin.lock if self.giyotin is not None else nullcontext():
            return self.oee_manager.edit_station_workspace(record)

    def board(self, state, station, runtime=None):
        board = self.workflow.station_board(state, station)
        board['demo'] = self.workflow.demo
        if station in TABLET_ACTIONS:
            runtime = self.oee_manager.read_state() if runtime is None else runtime
            order_board = self.production_board(runtime, station)
            board.update(order_board)
            if not order_board and not self.workflow.demo:
                board['orderUnavailable'] = unavailable_order(runtime, station)
        if station == 'malzeme':
            runtime = self.oee_manager.read_state() if runtime is None else runtime
            board['materialOrder'] = material_order(runtime) if self.production_board(runtime, 'bantlama') else None
        if station == 'giyotin' and self.giyotin is not None:
            board['protocol4'] = self.giyotin.board(board['shift'])
            board['protocol4']['permitEnabled'] = self.giyotin.config.giyotin_publish_allowed
            if self.preview and getattr(self.app.state, 'preview_giyotin_controls', False):
                board['protocol4']['previewControls'] = True
            if 'orderUnavailable' in board:
                board['protocol4']['canStart'] = False
        if station == 'giyotin':
            simulator = self.cut_simulator()
            order = board.get('erpOrder')
            board['giyotinOrders'] = giyotin_order_queue(runtime, state.get('giyotinCompletions', {}))
            board['giyotinOrders']['blockReason'] = self.giyotin_completion_block(runtime)
            if not order and not self.workflow.demo:
                board['giyotinCompletedOrder'] = completed_giyotin_order(runtime)
            board['giyotinCut'] = simulator.board(order, board.get('shift')) if simulator else {
                'simulated': False, 'state': 'idle', 'canCut': False,
                'reason': 'Fiziksel kesim izinleri kapalı.',
                'count': order['cutTapes'] if order else 0, 'target': order['cutTapesTarget'] if order else 0,
            }
        if station == 'konveyor':
            board['manualConveyor'] = self.manual_conveyor
            board['conveyorControl'] = self.conveyor.board(self.conveyor_start_block(state, board.get('erpOrder'))) if self.conveyor else {
                'enabled': False, 'canStart': False, 'canStop': False,
                'startReason': CONVEYOR_PREVIEW_REASON if self.preview or self.workflow.demo else 'Fiziksel konveyör kontrolü kapalı.',
            }
        if station in TABLET_ACTIONS and not self.workflow.demo:
            work = runtime['workOrders']
            active = work['ordersById'].get(work['activeOrderId'])
            board['stationProgress'] = progress = station_progress(station, board, active)
            tone, label, reason = station_step(station, board, progress)
            board['stationStep'] = {'tone': tone, 'label': label, 'reason': reason}
        return board

    @staticmethod
    def conveyor_start_block(state, order):
        shift = state['shifts'].get('konveyor')
        if not shift:
            return 'Konveyör vardiyasını açın.'
        check = state.get('conveyorCheck') or {}
        if check.get('shiftStartedAt') != shift['startedAt'] or not (check.get('sensor') and check.get('stop')):
            return 'Bu vardiya için sensör ve acil durdurma kontrolünü kaydedin.'
        if not order or not order['open']:
            return 'Konveyör adımı olan aktif bir iş emri başlatın.'
        return None

    def conveyor_action(self, request, command, *, order_key=None):
        self.check_station(request, 'konveyor')
        return self._dispatch_conveyor(command, order_key=order_key)

    def conveyor_status(self, state, runtime):
        board = self.board(state, 'konveyor', runtime)
        order = board.get('erpOrder')
        return {
            'control': board['conveyorControl'],
            'stationProgress': board.get('stationProgress'),
            'orderKey': order['key'] if order else None,
            'orderId': board['orders'][0]['id'] if order and board['orders'] else None,
            'operator': board['shift']['operator'] if board['shift'] else None,
        }

    def _dispatch_conveyor(self, command, *, order_key=None):
        require(self.conveyor is not None, 'Fiziksel konveyör kontrolü kapalı.')

        def start(runtime):
            order = self.production_board(runtime, 'konveyor').get('erpOrder')
            start_block = self.conveyor_start_block(self.workflow.view(runtime), order)
            if start_block is None and order_key is not None and order_key != order['key']:
                raise HTTPException(409, 'Aktif iş emri değişti. Ekranı yenileyin.')
            return self.conveyor.command('start', start_block=start_block)

        try:
            dispatch = self.oee_manager.with_locked_state(start) if command == 'start' else self.conveyor.command(command)
        except ConveyorCommandError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, 'Konveyör komutu için çalışma durumu doğrulanamadı.') from exc
        if dispatch == 'already_applied':
            return ('Hat zaten otomatik modda.' if command == 'start' else 'Konveyör zaten duruyor.'), dispatch
        return 'Cihaz yanıtı bekleniyor.', dispatch

    def giyotin_action(self, payload):
        action, fields = payload.action, payload.fields
        require(action != 'cut', 'Kesim adedi Nano çevrim olaylarından kaydedilir.')
        with self.giyotin.lock:
            if action not in GIYOTIN_ACTIONS:
                message, state = self.workflow.action('giyotin', action, fields)
                if action == 'shift-end':
                    self.giyotin.tick()
                return message, state
            if action == 'giyotin-calibrate':
                raise HTTPException(409, 'Giyotin ayarları saha doğrulamasına kadar salt okunur.')
            try:
                self.giyotin.control(action, fields)
            except GiyotinError as exc:
                code = str(exc)
                status = 503 if code in ('offline', 'publish_failed') else 422 if code.startswith('invalid_') else 409
                raise HTTPException(status, GIYOTIN_ERRORS[code]) from exc
            except OSError as exc:
                raise HTTPException(503, GIYOTIN_ERRORS['publish_failed']) from exc
            return GIYOTIN_ACTIONS[action], self.workflow.read()

    def html(self, filename, values):
        content = (self.static_dir.parent / 'templates' / filename).read_text(encoding='utf-8')
        for key, value in values.items():
            content = content.replace('{{' + key + '}}', value)
        return HTMLResponse(content, headers=HEADERS)

    def tablet_page(self, request, station) -> Response:
        self.check_station(request, station)
        mode = 'tablet-preview' if request.query_params.get('preview') == '1' else 'tablet'
        return self.html('atolye-istasyon.html', {'title': STATIONS[station], 'mode': mode, 'station': station})

    def monitor_page(self, request) -> Response:
        return self.html('calisan-izleme.html', {})

    def designer_redirect(self, request):
        return RedirectResponse('/atolye-onizleme', status_code=307, headers=HEADERS)
