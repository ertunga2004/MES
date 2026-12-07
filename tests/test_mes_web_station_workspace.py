import json
import os
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Interface
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from mes_web import app as app_module
from mes_web.anylogic_gateway import AnyLogicSession
from mes_web.anylogic_runner import AnyLogicRunner
from mes_web.config import AppConfig
from mes_web.conveyor_control import ConveyorControl
from mes_web.excel_runtime import ExcelRuntimeSink
from mes_web.giyotin_simulator import GiyotinCutSimulator
from mes_web.mqtt_runtime import MqttIngestClient
from mes_web.oee_state import OeeRuntimeStateManager, build_work_order_snapshot
from mes_web.parsers import parse_bridge_status_line
from mes_web.station_access import STATION_PORTS
from mes_web.station_listeners import StationListeners


class StationWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.tablet_ips = {station: f'192.0.2.{80 + index}' for index, station in enumerate(STATION_PORTS)}
        env = patch.dict(os.environ, {
            'MES_WEB_WORKSPACE_STATE_PATH': str(Path(self.folder.name) / 'stations.sqlite'),
            'MES_WEB_WORKSPACE_DEMO_DATA': '0',
            'MES_WEB_OEE_RUNTIME_STATE_PATH': str(Path(self.folder.name) / 'workspace.json'),
        })
        env.start()
        self.addCleanup(env.stop)
        config = patch.object(app_module, 'config', AppConfig.from_env())
        config.start()
        self.addCleanup(config.stop)
        self.manager = OeeRuntimeStateManager(app_module.config.oee_runtime_state_path)
        self.enterContext(patch.object(app_module, 'oee_state_manager', self.manager))
        self.enterContext(patch('mes_web.station_workspace.AnyLogicSession', side_effect=lambda workspace, **kwargs:
                                AnyLogicSession(workspace, directory=Path(self.folder.name) / 'anylogic', **kwargs)))
        self.app = app_module.create_app()
        self.admin = self.client()

    def use_demo(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_DEMO_DATA': '1'}))
        self.app = app_module.create_app()
        self.admin = self.client()

    def client(self, address='192.0.2.10', *, station=None):
        port = f':{STATION_PORTS[station]}' if station else ''
        client = TestClient(StationListeners(self.app), base_url=f'https://mes.example{port}', client=(address, 50000))
        self.addCleanup(client.close)
        return client

    def station_client(self, station):
        return self.client(self.tablet_ips[station], station=station)

    def action(self, client, station, action, expected=200, **fields):
        response = client.post(f'/api/workspace/tablet/{station}/actions', json={'action': action, 'fields': fields})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def test_station_lock_and_legacy_control_panel_boundary(self):
        anonymous = self.client()
        self.assertEqual(anonymous.get('/', follow_redirects=False).status_code, 200)
        self.assertEqual(anonymous.get('/operations/bantlama', follow_redirects=False).status_code, 200)
        self.assertEqual(anonymous.get('/api/workspace/tablet/bantlama').status_code, 200)
        tablet = self.station_client('bantlama')
        page = tablet.get('/', follow_redirects=False)
        self.assertEqual(page.status_code, 200)
        self.assertIn('data-station="bantlama"', page.text)
        self.assertIn('data-mode="tablet"', page.text)
        self.assertNotIn('set-cookie', page.headers)
        self.assertNotIn('href="/"', page.text)
        self.assertEqual(tablet.get('/static/atolye-tablets.mjs').status_code, 200)
        self.assertEqual(tablet.get('/operations/bantlama').status_code, 200)
        for path in ('/?tab=monitoring', '/?tab=operations/giyotin', '/atolye-onizleme',
                     '/api/modules/konveyor_main/dashboard', '/api/workspace/tablet/paketleme', '/mes-oturum'):
            self.assertEqual(tablet.get(path, follow_redirects=False).status_code, 403, path)
        self.action(tablet, 'paketleme', 'shift-start', 403, operator='Test')
        self.action(tablet, 'bantlama', 'start', 409, box='KUTU-TEST', color='blue')
        main_from_tablet = self.client(self.tablet_ips['bantlama'])
        self.assertEqual(main_from_tablet.get('/', follow_redirects=False).status_code, 200)
        self.action(main_from_tablet, 'bantlama', 'shift-start', operator='Test')

    def test_workshop_pc_operates_without_an_account(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1'}))
        self.app = app_module.create_app()
        local = TestClient(self.app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        payload = {'orderId': 'LOCAL-1', 'stockName': 'Kutu', 'stockCode': 'KUTU-MAVI', 'color': 'blue', 'quantity': 1}
        url = '/api/workspace/line/local-order'
        self.assertEqual(local.get('/operations/konveyor', follow_redirects=False).status_code, 200)
        self.assertEqual(local.get('/mes-oturum').status_code, 404)
        self.assertEqual(self.client().post(url, json=payload).status_code, 403)
        self.assertEqual(local.post(url, json=payload).status_code, 201)
        self.assertEqual(local.post(url, json=payload).status_code, 409)
        self.assertTrue(local.get('/api/workspace/tablet/konveyor').json()['manualConveyor'])
        self.assertFalse(local.get('/api/workspace/tablet/konveyor?preview=1').json()['manualConveyor'])
        self.action(local, 'giyotin', 'shift-start', operator='Kesim')
        self.action(local, 'giyotin', 'work-order-start', orderId='LOCAL-1', priorityOrderId='LOCAL-1')
        self.assertEqual(local.get('/api/workspace/tablet/giyotin').json()['erpOrder']['cutTapesTarget'], 2)

    def test_workspaces_open_without_accounts_and_reject_cross_origin_writes(self):
        self.assertEqual(self.client().get('/designer', follow_redirects=False).headers['location'], '/atolye-onizleme')
        for path in ('/atolye-onizleme', '/api/workspace/templates', '/?tab=management', '/api/workspace/monitoring'):
            self.assertEqual(self.client().get(path).status_code, 200, path)
        for station in STATION_PORTS:
            self.assertIn('data-mode="tablet"', self.client().get(f'/operations/{station}').text)
        rejected = self.admin.post('/api/workspace/tablet/bantlama/actions', json={
            'action': 'shift-start', 'fields': {'operator': 'Test'},
        }, headers={'Origin': 'https://other.example'})
        self.assertEqual(rejected.status_code, 403)

    def test_giyotin_keeps_completed_order_readable_on_main_and_station_ports(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1',
                                                'MES_WEB_GIYOTIN_PROTOCOL4_ENABLED': '0'}))
        self.app = app_module.create_app()
        local = TestClient(self.app, base_url='http://127.0.0.1:18780', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        tablet = self.station_client('giyotin')
        order_id = 'CLOSED-CUT-1'
        self.assertEqual(local.post('/api/workspace/line/local-order', json={
            'orderId': order_id, 'stockName': 'Test Kutusu', 'stockCode': 'KUTU-MAVI',
            'color': 'blue', 'quantity': 1,
        }).status_code, 201)
        self.manager.start_work_order(order_id)
        url = '/api/workspace/tablet/giyotin'
        active = local.get(url).json()
        self.assertEqual(active['erpOrder']['cutTapesTarget'], 2)
        self.assertTrue(active['giyotinRecords'])
        self.assertFalse(active['giyotinCut']['canCut'])
        self.assertFalse(tablet.get(url).json()['giyotinRecords'])

        runtime = self.manager.read_state()
        work = runtime['workOrders']
        work['ordersById'][order_id]['status'] = 'completed'
        work['activeOrderId'] = ''
        work['lastCompletedOrderId'] = order_id
        runtime['cuttingWorkflow']['batches'][order_id] = {active['erpOrder']['key']: {'cut_tapes': 2}}
        self.manager.write_state(runtime)
        for client in (local, tablet):
            closed = client.get(url).json()
            self.assertNotIn('erpOrder', closed)
            self.assertEqual(closed['giyotinCompletedOrder'], {
                'id': order_id, 'name': 'Test Kutusu', 'stationOrderId': f'{order_id}-giyotin',
                'completed': 2, 'target': 2, 'closed': True,
            })
            self.assertFalse(closed['giyotinCut']['canCut'])

    def test_giyotin_completion_advances_only_station_queue_in_manager_order(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1',
                                                'MES_WEB_GIYOTIN_PROTOCOL4_ENABLED': '0'}))
        self.app = app_module.create_app()
        local = TestClient(self.app, base_url='http://127.0.0.1:18780', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        tablet = self.station_client('giyotin')
        line = '/api/workspace/line'
        for order_id in ('CUT-A', 'CUT-B', 'CUT-C'):
            self.assertEqual(local.post(f'{line}/local-order', json={
                'orderId': order_id, 'stockName': 'Test Kutusu', 'stockCode': 'KUTU-MAVI',
                'color': 'blue', 'quantity': 1,
            }).status_code, 201)
        self.manager.start_work_order('CUT-A')
        self.assertEqual(local.post(f'{line}/queue', json={
            'expected': ['CUT-B', 'CUT-C'], 'orderIds': ['CUT-C', 'CUT-B'],
        }).status_code, 200)
        url = '/api/workspace/tablet/giyotin'
        initial = tablet.get(url).json()['giyotinOrders']
        self.assertEqual([row['id'] for row in initial['pending']], ['CUT-A', 'CUT-C', 'CUT-B'])
        first, second, third = initial['pending']
        self.action(tablet, 'giyotin', 'giyotin-order-complete', 409, orderKey=first['key'])
        self.action(tablet, 'giyotin', 'shift-start', operator='Deneme operatörü')
        self.action(tablet, 'giyotin', 'giyotin-order-complete', 409, orderKey=second['key'])
        for expected, order in enumerate((first, second, third), start=1):
            result = self.action(tablet, 'giyotin', 'giyotin-order-complete', orderKey=order['key'])['board']['giyotinOrders']
            self.assertEqual(len(result['pending']), 3 - expected)
            self.assertEqual(result['completed'][0]['id'], order['id'])
            self.assertEqual(result['completed'][0]['operator'], 'Deneme operatörü')
            self.assertTrue(result['completed'][0]['completedAt'])
        self.action(tablet, 'giyotin', 'giyotin-order-complete', 409, orderKey=first['key'])
        self.assertEqual(local.get(line).json()['active']['id'], 'CUT-A')
        self.assertEqual(tablet.get(url).json()['erpOrder']['cutTapes'], 0)
        for station in ('bantlama', 'konveyor', 'paketleme'):
            board = self.station_client(station).get(f'/api/workspace/tablet/{station}').json()
            self.assertEqual(board['erpOrder']['stationOrderId'], f'CUT-A-{station}')

    def test_workshop_can_return_only_the_confirmed_active_order_to_the_queue(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1'}))
        self.app = app_module.create_app()
        self.manager.import_work_orders([
            {'order_id': 'ACTIVE-1', 'stock_code': 'BOX', 'quantity': 2},
            {'order_id': 'WAITING-1', 'stock_code': 'BOX', 'quantity': 1},
        ], replace_existing=False)
        self.manager.start_work_order('ACTIVE-1')

        local = TestClient(self.app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        line = '/api/workspace/line'
        rollback = f'{line}/rollback-active'
        self.assertIn('/static/hat-paneli.mjs', local.get('/?tab=work-orders').text)
        self.assertTrue(local.get(line).json()['canRollbackActive'])
        self.assertEqual(self.client().post(rollback, json={'orderId': 'ACTIVE-1'}).status_code, 403)
        self.assertEqual(local.post(rollback, json={'orderId': 'WAITING-1'}).status_code, 409)
        self.assertEqual(local.get(line).json()['active']['id'], 'ACTIVE-1')

        response = local.post(rollback, json={'orderId': 'ACTIVE-1'})
        self.assertEqual(response.status_code, 200, response.text)
        state = local.get(line).json()
        self.assertIsNone(state['active'])
        self.assertFalse(state['canRollbackActive'])
        self.assertCountEqual([order['id'] for order in state['queue']], ['ACTIVE-1', 'WAITING-1'])

    def test_single_cut_is_only_routed_to_an_explicitly_isolated_simulator(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1',
                                                'MES_WEB_WORKSPACE_LOCAL_PREVIEW': '0',
                                                'MES_WEB_GIYOTIN_PROTOCOL4_ENABLED': '0'}))
        url = '/api/workspace/tablet/giyotin'
        sandbox_order = 'SIM-CUT-1'
        payload = {'action': 'giyotin-simulate-cut', 'fields': {'requestId': 'req-1', 'orderKey': 'stale'}}
        normal = app_module.create_app()
        normal.state.giyotin_cut_simulator = GiyotinCutSimulator()
        local = TestClient(normal, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        self.assertFalse(local.get(url).json()['giyotinCut']['canCut'])
        self.assertEqual(local.post(f'{url}/actions', json=payload).status_code, 403)

        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_LOCAL_PREVIEW': '1'}))
        preview = app_module.create_app()
        simulator = GiyotinCutSimulator()
        simulator.set_device(auto_complete=False)
        preview.state.giyotin_cut_simulator = simulator
        kiosk = TestClient(preview, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
        self.addCleanup(kiosk.close)
        self.assertEqual(kiosk.post('/api/workspace/line/local-order', json={
            'orderId': sandbox_order, 'stockName': 'Test Kutusu', 'stockCode': 'KUTU-MAVI',
            'color': 'blue', 'quantity': 1,
        }).status_code, 201)
        self.action(kiosk, 'giyotin', 'shift-start', operator='Test')
        self.action(kiosk, 'giyotin', 'work-order-start', orderId=sandbox_order, priorityOrderId=sandbox_order)
        board = kiosk.get(url).json()
        payload['fields']['orderKey'] = board['erpOrder']['key']
        self.assertTrue(board['giyotinCut']['canCut'])
        self.assertEqual(kiosk.post(f'{url}/actions?preview=1', json=payload).status_code, 403)
        first = kiosk.post(f'{url}/actions', json=payload)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()['board']['giyotinCut']['state'], 'requested')
        self.assertEqual(kiosk.post(f'{url}/actions', json={**payload, 'fields': {**payload['fields'], 'requestId': 'req-2'}}).status_code, 409)
        self.assertTrue(simulator.receive('CUT_DONE', 'req-1', 'event-1'))
        self.assertEqual(kiosk.get(url).json()['giyotinCut']['count'], 1)

    def test_main_panel_switch_preserves_progress_and_updates_all_four_tablets(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1',
                                                'MES_WEB_GIYOTIN_PROTOCOL4_ENABLED': '1'}))
        self.app = app_module.create_app()
        local = TestClient(self.app, base_url='http://127.0.0.1:18780', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        line = '/api/workspace/line'
        dashboard = '/api/workspace/monitoring/dashboard'
        production_stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        first, second = 'SWITCH-OLD', 'SWITCH-NEW'
        for order_id in (first, second):
            self.assertEqual(local.post(f'{line}/local-order', json={
                'orderId': order_id, 'stockName': 'Kutu', 'stockCode': 'KUTU-MAVI', 'color': 'blue', 'quantity': 2,
            }).status_code, 201)
        idle_stations = local.get(dashboard).json()['stations']
        for station in production_stations:
            self.assertIsNone(idle_stations[station]['stationProgress'])
        self.manager.start_work_order(first)
        order_key = local.get('/api/workspace/tablet/giyotin').json()['erpOrder']['key']
        runtime = self.manager.read_state()
        runtime['cuttingWorkflow']['batches'][first] = {order_key: {'cut_tapes': 1}}
        self.manager.write_state(runtime)
        before = local.get(dashboard).json()['stations']['giyotin']['stationProgress']
        self.assertEqual((before['id'], before['completed'], before['target']), (first, 1, 4))

        snapshot = local.get(line).json()
        self.assertEqual(snapshot['active']['id'], first)
        self.assertIsNone(snapshot['queue'][0]['activationReason'])
        endpoint = f"/api/modules/{snapshot['orderActivationModule']}/work-orders/start"
        selected = {'orderId': second, 'expectedActiveOrderId': first}
        self.assertEqual(self.station_client('giyotin').post(endpoint, json=selected).status_code, 403)
        self.assertEqual(self.client().post(endpoint, json=selected).status_code, 403)
        self.assertEqual(local.post(endpoint, json={**selected, 'expectedActiveOrderId': 'STALE'}).status_code, 409)

        with patch.object(MqttIngestClient, 'publish_giyotin') as giyotin_publish, \
                patch.object(MqttIngestClient, 'publish_command') as conveyor_publish:
            response = local.post(endpoint, json=selected)
            self.assertEqual(response.status_code, 200, response.text)
            monitoring = local.get(dashboard).json()['stations']
            for station in production_stations:
                board = self.station_client(station).get(f'/api/workspace/tablet/{station}').json()
                self.assertEqual(board['erpOrder']['stationOrderId'], f'{second}-{station}')
                progress = monitoring[station]['stationProgress']
                self.assertEqual(progress, board['stationProgress'])
                self.assertEqual((progress['id'], progress['completed'], progress['target']),
                                 (second, 0, 4 if station == 'giyotin' else 2))
            updated = self.manager.read_state()
            self.assertEqual(updated['workOrders']['ordersById'][first]['status'], 'queued')
            self.assertEqual(updated['workOrders']['ordersById'][first]['startedAt'],
                             runtime['workOrders']['ordersById'][first]['startedAt'])
            self.assertEqual(updated['cuttingWorkflow']['batches'][first][order_key]['cut_tapes'], 1)
            self.assertEqual(local.post(endpoint, json={'orderId': first, 'expectedActiveOrderId': second}).status_code, 200)
            old_order = local.get('/api/workspace/tablet/giyotin').json()['erpOrder']
            self.assertEqual((old_order['key'], old_order['cutTapes']), (order_key, 1))
            giyotin_publish.assert_not_called()
            conveyor_publish.assert_not_called()

    def test_main_panel_rejects_pending_permit_and_ineligible_order_without_writing(self):
        self.enterContext(patch.dict(os.environ, {'MES_WEB_WORKSPACE_PC_MODE': '1',
                                                'MES_WEB_GIYOTIN_PROTOCOL4_ENABLED': '0'}))
        self.app = app_module.create_app()
        local = TestClient(self.app, base_url='http://127.0.0.1:18780', client=('127.0.0.1', 50000))
        self.addCleanup(local.close)
        line = '/api/workspace/line'
        for order_id in ('BLOCK-A', 'BLOCK-B', 'BLOCK-DONE'):
            self.assertEqual(local.post(f'{line}/local-order', json={
                'orderId': order_id, 'stockName': 'Kutu', 'stockCode': 'KUTU-MAVI', 'color': 'blue', 'quantity': 1,
            }).status_code, 201)
        self.manager.import_work_orders([{'orderId': 'NO-ROUTE', 'stockCode': 'BOX', 'quantity': 1}], replace_existing=False)
        self.manager.start_work_order('BLOCK-A')
        runtime = self.manager.read_state()
        runtime['workOrders']['ordersById']['BLOCK-DONE']['status'] = 'completed'
        runtime['cuttingWorkflow']['protocol4']['pending'] = 'fake:1'
        self.manager.write_state(runtime)
        snapshot = local.get(line).json()
        endpoint = f"/api/modules/{snapshot['orderActivationModule']}/work-orders/start"
        for selected, message in (('BLOCK-DONE', 'Tamamlanmış'), ('NO-ROUTE', 'Dört istasyonlu'), ('BLOCK-B', 'Giyotin çevrimi')):
            with self.subTest(selected=selected):
                prior = self.manager.path.read_bytes()
                response = local.post(endpoint, json={'orderId': selected, 'expectedActiveOrderId': 'BLOCK-A'})
                self.assertEqual(response.status_code, 409, response.text)
                self.assertIn(message, response.json()['detail'])
                self.assertEqual(self.manager.path.read_bytes(), prior)
                self.assertEqual(local.get(line).json()['active']['id'], 'BLOCK-A')

    def test_resumed_work_order_timing_excludes_time_spent_on_another_order(self):
        stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        self.manager.import_work_orders([{
            'orderId': key, 'stockCode': 'KUTU-MAVI', 'productColor': 'blue', 'quantity': 1,
            'station_orders': [{'station_code': station, 'station_order_id': f'{key}-{station}',
                                'target_qty': 2 if station == 'giyotin' else 1, 'unit': 'adet'} for station in stations],
        } for key in ('TIME-A', 'TIME-B')], replace_existing=False)
        start = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
        self.manager.start_work_order('TIME-A', now=start)
        self.manager.start_work_order('TIME-B', expected_active_order_id='TIME-A', now=start + timedelta(minutes=1))
        self.manager.start_work_order('TIME-A', expected_active_order_id='TIME-B', now=start + timedelta(minutes=3))
        state = self.manager.read_state()
        row = state['workOrders']['ordersById']['TIME-A']
        snapshot = build_work_order_snapshot(state, row, now=start + timedelta(minutes=4))
        self.assertEqual(snapshot['runtimeMs'], 120_000)

    def test_anylogic_routes_keep_simulation_controls_in_staff_workspace(self):
        url = '/api/workspace/anylogic'
        supervisor = self.client()
        tablet = self.station_client('bantlama')
        self.assertEqual(tablet.get(url).status_code, 403)
        self.assertEqual(tablet.get(f'{url}/frame').status_code, 403)
        self.assertEqual(self.client().get(f'{url}/frame').status_code, 200)
        frame_response = supervisor.get(f'{url}/frame')
        self.assertEqual(frame_response.status_code, 200)
        self.assertEqual(frame_response.headers['cache-control'], 'no-store')
        self.assertIsNone(frame_response.json()['frame'])
        self.assertTrue(supervisor.get(url).json()['can_control'])
        self.assertEqual(self.admin.post(f'{url}/command', json={'action': 'start', 'scenario': 'T15'}).status_code, 422)
        self.assertEqual(self.admin.post(f'{url}/command', json={'action': 'start', 'speed': 3}).status_code, 422)
        self.assertEqual(self.admin.post(f'{url}/command', json={'action': 'speed'}).status_code, 422)
        self.assertEqual(self.admin.post(f'{url}/command', json={'action': 'speed', 'speed': 10}).status_code, 409)
        foreign = self.admin.post(f'{url}/command', json={'action': 'start'}, headers={'Origin': 'https://other.example'})
        self.assertEqual(foreign.status_code, 403)

    def test_twin_giyotin_cycle_is_a_read_only_staff_status(self):
        url = '/api/workspace/giyotin/cycle'
        tablet = self.station_client('giyotin')
        self.assertEqual(tablet.get(url).status_code, 403)
        self.assertEqual(self.client().get(url).status_code, 200)
        supervisor = self.client()
        result = supervisor.get(url)
        self.assertEqual(result.json(), {'active': None})
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertEqual(supervisor.post(url, json={'active': True}).status_code, 405)

    def test_anylogic_frame_uses_active_engine_run_and_never_replays_a_retired_run(self):
        folder = Path(self.folder.name)
        runner = AnyLogicRunner(folder, folder / 'runtime.json')
        runner.process = SimpleNamespace(poll=lambda: None)
        runner.active = {'id': 'app-run'}
        runner.engine_run_id = 'current-engine-run'
        runner.engine_state = 'paused'
        runner.engine_speed = 5
        live = runner.runs / 'app-run' / 'live'
        live.mkdir(parents=True)
        frame = {'schemaVersion': 1, 'type': 'anylogic-state', 'runId': 'old-engine-run', 'seq': 4, 'simTime': 2}
        path = live / 'live-state.json'
        path.write_text(json.dumps(frame), encoding='utf-8')
        self.assertIsNone(runner.frame()['frame'])
        frame['runId'] = runner.engine_run_id
        path.write_text(json.dumps(frame), encoding='utf-8')
        self.assertEqual(runner.frame(), {'run': runner.active, 'state': 'paused', 'speed': 5, 'frame': {'seq': 4, 'simTime': 2}})
        self.assertEqual(runner._snapshot({'state': 'paused', 'modelTime': 3})['modelTime'], 2)
        path.write_text('{', encoding='utf-8')
        self.assertEqual(runner.frame()['frame']['seq'], 4)
        runner.engine_run_id = 'new-engine-run'
        self.assertIsNone(runner.frame()['frame'])
        runner.process = None
        self.assertIsNone(runner.frame()['frame'])

    def test_tablet_queue_start_requires_station_reason_and_an_idle_line(self):
        stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        order_ids = ['ORDER-A', 'ORDER-B', 'ORDER-C']
        self.manager.import_work_orders([
            {'order_id': order_id, 'quantity': 1, 'product_color': 'blue', 'unit': 'adet',
             'station_orders': [{'station_code': station, 'station_order_id': f'{order_id}-{station}',
                                 'target_qty': 2 if station == 'giyotin' else 1, 'unit': 'adet'}
                                for station in stations]}
            for order_id in order_ids
        ])
        line = '/api/workspace/line'
        self.assertEqual(self.client().get(line).status_code, 200)
        self.assertEqual(self.admin.post(f'{line}/queue', json={
            'expected': order_ids, 'orderIds': ['ORDER-C', 'ORDER-A', 'ORDER-B']}).status_code, 200)
        self.assertEqual(self.admin.post(f'{line}/queue', json={
            'expected': order_ids, 'orderIds': order_ids[::-1]}).status_code, 409)
        self.assertEqual([row['id'] for row in self.admin.get(line).json()['queue']], ['ORDER-C', 'ORDER-A', 'ORDER-B'])

        giyotin, bantlama = (self.station_client(station) for station in stations[:2])
        self.action(giyotin, 'giyotin', 'shift-start', operator='Ayşe')
        self.action(bantlama, 'bantlama', 'shift-start', operator='Deniz')
        board_path = '/api/workspace/tablet/giyotin'
        fields = {'orderId': 'ORDER-A', 'priorityOrderId': 'ORDER-C'}
        preview = self.admin.get(board_path + '?preview=1').json()
        self.assertFalse(preview['canOperate'])
        self.assertNotIn('workOrderStart', preview)
        self.assertIn('data-mode="tablet-preview"', self.admin.get('/operations/giyotin?preview=1').text)
        self.assertEqual(self.admin.post(board_path + '/actions?preview=1', json={
            'action': 'shift-end'}).status_code, 403)
        self.action(self.admin, 'giyotin', 'work-order-start', expected=403, **fields)
        self.action(bantlama, 'giyotin', 'work-order-start', expected=403, **fields)
        self.assertEqual(giyotin.get(board_path).json()['workOrderStart']['priorityOrderId'], 'ORDER-C')
        self.action(giyotin, 'giyotin', 'work-order-start', expected=422, **fields, reason='  ')
        self.action(giyotin, 'giyotin', 'work-order-start', expected=409, **{**fields, 'priorityOrderId': 'ORDER-B'}, reason='Acil')
        self.assertIsNone(self.admin.get(line).json()['active'])

        def start(client, station):
            return client.post(f'/api/workspace/tablet/{station}/actions', json={
                'action': 'work-order-start', 'fields': {**fields, 'reason': 'Acil numune', 'operator': 'Sahte'}}).status_code

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = [workers.submit(start, giyotin, 'giyotin'), workers.submit(start, bantlama, 'bantlama')]
            self.assertEqual(sorted(result.result() for result in results), [200, 409])
        snapshot = self.admin.get(line).json()
        self.assertEqual(snapshot['active']['id'], 'ORDER-A')
        self.assertEqual([row['id'] for row in snapshot['queue']], ['ORDER-C', 'ORDER-B'])
        self.assertEqual(len(snapshot['history']), 1)
        log = snapshot['history'][0]
        self.assertTrue(log['outOfOrder'])
        self.assertEqual((log['orderId'], log['priorityOrderId'], log['note']), ('ORDER-A', 'ORDER-C', 'Acil numune'))
        self.assertEqual(log['startedByName'], {'giyotin': 'Ayşe', 'bantlama': 'Deniz'}[log['station']])
        self.assertTrue(log['time'])
        self.assertIsNone(giyotin.get(board_path).json()['workOrderStart'])
        state = self.manager.read_state()
        order = state['workOrders']['ordersById']['ORDER-A']
        order.update(status='pending_approval', completedQty=order['quantity'])
        for requirement in order['requirements']:
            requirement['completedQty'] = requirement['quantity']
        self.manager.write_state(state)
        self.action(giyotin, 'giyotin', 'work-order-start', expected=409, orderId='ORDER-C', priorityOrderId='ORDER-C')
        self.assertIn('kapanış onayı', self.admin.get(line).json()['reason'])

    def test_station_ports_open_only_their_assigned_station(self):
        root = self.admin.get('/')
        self.assertNotIn('tablet-workspace-link', root.text)
        self.assertNotIn('href="/operations/', root.text)
        self.assertNotIn('tab=operations/', root.text)
        for station, port in STATION_PORTS.items():
            address = f'https://mes.example:{port}'
            view = self.admin.get(address + '/', follow_redirects=False)
            self.assertEqual(view.status_code, 200, address)
            self.assertIn(f'data-station="{station}"', view.text)
            self.assertEqual(self.admin.get(address + '/?tab=monitoring').status_code, 403)
            self.assertEqual(self.admin.get(address + '/atolye-onizleme').status_code, 403)
            self.assertNotIn('href="/"', view.text)

        bantlama = 'https://mes.example:18781'
        paketleme = 'https://mes.example:18782'
        spoofed = self.admin.get(paketleme + '/', headers={'Host': 'mes.example:18781'})
        self.assertIn('data-station="paketleme"', spoofed.text)
        self.assertEqual(self.admin.get(paketleme + '/?tab=operations/bantlama').status_code, 403)
        self.assertEqual(self.admin.get(paketleme + '/api/workspace/tablet/bantlama').status_code, 403)

        tablet = self.station_client('bantlama')
        self.assertEqual(tablet.get('/tablet-eslestir', follow_redirects=False).headers['location'], '/')
        self.assertIn('data-station="bantlama"', tablet.get(bantlama + '/').text)
        self.assertIn('data-station="paketleme"', tablet.get(paketleme + '/').text)
        action = tablet.post(bantlama + '/api/workspace/tablet/bantlama/actions', json={
            'action': 'shift-start', 'fields': {'operator': 'Örnek Operatör'},
        })
        self.assertEqual(action.status_code, 200, action.text)
        snapshot = self.admin.get('/api/workspace/monitoring').json()
        self.assertEqual(snapshot['stations']['bantlama']['shift']['operator'], 'Örnek Operatör')

    def test_unregistered_tablet_can_use_its_station_without_pairing(self):
        tablet = self.client('192.0.2.142', station='konveyor')
        self.assertIn('data-mode="tablet"', tablet.get('/').text)
        self.assertTrue(tablet.get('/api/workspace/tablet/konveyor').json()['canOperate'])
        self.action(tablet, 'konveyor', 'shift-start', operator='Test')

    def test_workshop_lan_publishes_only_its_tablet_links_and_checks_the_peer_subnet(self):
        address = IPv4Interface('192.0.2.10/24')
        config = AppConfig(tablet_ipv4=address)
        with patch.object(app_module, 'config', config):
            self.app = app_module.create_app()
        panel = self.client()
        links = {row['id']: row['url'] for row in panel.get('/api/workspace/line').json()['stations']}
        self.assertEqual({station for station, url in links.items() if '192.0.2.10' in url},
                         {'bantlama', 'paketleme', 'giyotin', 'konveyor'})

        listener = StationListeners(self.app, address)
        url = 'http://192.0.2.10:18783'
        local = TestClient(listener, base_url=url, client=('192.0.2.50', 50000))
        outside = TestClient(listener, base_url=url, client=('198.51.100.50', 50000))
        self.addCleanup(local.close)
        self.addCleanup(outside.close)
        self.assertIn('data-station="giyotin"', local.get('/').text)
        self.assertEqual(local.get('/api/workspace/tablet/bantlama').status_code, 403)
        self.assertEqual(outside.get('/', headers={'X-Forwarded-For': '192.0.2.50'}).status_code, 403)

    def test_production_without_complete_route_has_no_demo_and_shift_survives_without_sqlite(self):
        tools = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        station_url = '/api/workspace/tablet/{}'
        for station in tools:
            data = self.admin.get(station_url.format(station)).json()
            self.assertEqual(data['orders'], [])
            self.assertEqual(data['orderUnavailable']['code'], 'no_order')
        self.assertEqual(self.admin.get('/api/workspace/monitoring').json()['boxes'], [])
        self.assertEqual(self.admin.get('/api/workspace/monitoring').json()['packed'], {'blue': 0, 'red': 0, 'yellow': 0})
        self.assertEqual(self.admin.get('/bantlama').status_code, 200)
        self.assertEqual(self.admin.get('/paketleme').status_code, 200)
        self.action(self.admin, 'bantlama', 'shift-start', operator='Gerçek Operatör')
        self.action(self.admin, 'bantlama', 'start', 409, color='blue', box='KUTU-1')

        route = [dict(station_code=station, station_order_id=f'LOCAL-{station}', target_qty=2 if station == 'giyotin' else 1,
                      unit='adet') for station in tools[:2]]
        self.manager.import_work_orders([dict(order_id='LOCAL-1', quantity=1, unit='adet', product_color='blue', station_orders=route)])
        self.manager.start_work_order('LOCAL-1')
        self.assertEqual(self.admin.get(station_url.format('bantlama')).json()['orderUnavailable']['code'], 'incomplete_route')
        self.assertEqual(self.admin.get(station_url.format('konveyor')).json()['orderUnavailable']['code'], 'station_missing')
        self.action(self.admin, 'giyotin', 'cut', 409)

        self.app = app_module.create_app()
        board = self.client().get(station_url.format('bantlama')).json()
        self.assertEqual(board['shift']['operator'], 'Gerçek Operatör')
        self.assertFalse((Path(self.folder.name) / 'stations.sqlite').exists())

    def test_removed_station_is_unavailable_and_its_old_records_are_preserved(self):
        history = {
            'templates': {'kaplama': {'revision': 1}},
            'coating': {'records': [{'batch': 'ARCHIVED'}]},
        }
        self.manager.edit_station_workspace(lambda state: state.update(stationWorkspace=history))
        self.assertNotIn('kaplama', self.admin.get('/api/workspace/templates').json())
        self.action(self.admin, 'malzeme', 'shift-start', operator='Depo')
        saved = self.manager.read_state()['stationWorkspace']
        self.assertEqual(saved['templates'], history['templates'])
        self.assertEqual(saved['coating'], history['coating'])
        self.assertNotIn(18784, STATION_PORTS.values())

        for demo in (False, True):
            if demo:
                self.use_demo()
            for path in ('/operations/kaplama', '/?tab=operations/kaplama', '/api/workspace/tablet/kaplama'):
                self.assertEqual(self.admin.get(path).status_code, 404, path)
            self.action(self.admin, 'kaplama', 'coat', 404)
            self.assertNotIn('kaplama', self.admin.get('/api/workspace/monitoring').json()['stations'])
            self.assertIn('bantlama', self.admin.get('/api/workspace/monitoring').json()['stations'])

    def test_import_rejects_removed_station_in_new_routes(self):
        order = {'order_id': 'ERP-INVALID', 'quantity': 1, 'unit': 'adet', 'product_color': 'blue',
                 'station_orders': [{'station_code': 'kaplama', 'station_order_id': 'ERP-KAP',
                                     'target_qty': 1, 'unit': 'adet'}]}
        response = self.admin.post('/api/modules/konveyor_main/work-orders/import', json={'orders': [order]})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()['detail'], 'STATION_ORDER_USE_BANTLAMA')
        self.assertNotIn('ERP-INVALID', self.manager.read_state()['workOrders']['ordersById'])

    def test_sample_chain_and_observer_uses_other_browser_updates(self):
        self.use_demo()
        giyotin = self.station_client('giyotin')
        bantlama = self.station_client('bantlama')
        konveyor = self.station_client('konveyor')
        paketleme = self.station_client('paketleme')
        kalite = self.station_client('kalite')
        for tablet, station in ((giyotin, 'giyotin'), (bantlama, 'bantlama'), (konveyor, 'konveyor'),
                                (paketleme, 'paketleme'), (kalite, 'kalite')):
            self.action(tablet, station, 'shift-start', operator='Örnek Operatör')
        cut = dict(color='blue', count=2, lot='KESIM-TEST', length=100, result='good',
                   orderId='WO-2026-0456', requestId='sample-chain-cut')
        self.action(giyotin, 'giyotin', 'cut', 422, **cut)
        self.action(giyotin, 'giyotin', 'cut', **cut, shield=True)
        self.action(bantlama, 'bantlama', 'start', box='KUTU-TEST', color='blue')
        self.action(bantlama, 'bantlama', 'shift-end', 409)
        self.action(bantlama, 'bantlama', 'finish', 409, activeBoxId='KUTU-TEST', outcome='good')
        self.action(bantlama, 'bantlama', 'step', 409, activeBoxId='KUTU-TEST', index=1, checked=True)
        self.action(bantlama, 'bantlama', 'step', 422, activeBoxId='KUTU-TEST', index=0, checked=False)
        for index in range(5):
            board = self.action(bantlama, 'bantlama', 'step', activeBoxId='KUTU-TEST', index=index, checked=True)['board']
            self.assertEqual(board['activeBox']['steps'], [True] * (index + 1) + [False] * (4 - index))
            if index == 3:
                self.action(bantlama, 'bantlama', 'finish', 409, activeBoxId='KUTU-TEST', outcome='good')
        reloaded = bantlama.get('/api/workspace/tablet/bantlama').json()
        self.assertEqual(reloaded['activeBox']['steps'], [True] * 5)
        board = self.action(bantlama, 'bantlama', 'finish', activeBoxId='KUTU-TEST', outcome='good')['board']
        finished = next(box for box in board['boxes'] if box['id'] == 'KUTU-TEST')
        self.assertEqual(finished['stage'], 'handoff')
        self.assertIsNone(finished['length'])
        self.action(bantlama, 'bantlama', 'help', description='Örnek kontrol')
        self.action(bantlama, 'bantlama', 'shift-end')
        self.action(konveyor, 'konveyor', 'match', box='KUTU-TEST', measurement='OLC-TEST')
        fields = dict(box='KUTU-TEST', size='M', label='ETK-TEST', weight=120, count=1, protected=True)
        self.action(paketleme, 'paketleme', 'pack', 409, **fields)
        self.action(konveyor, 'konveyor', 'exit', box='KUTU-TEST')
        review = dict(box='KUTU-TEST', instrument='Ölçüm', measured=12, tolerance='1', visual='good', reason='Tekrar kontrol')
        self.action(kalite, 'kalite', 'classify', outcome='scrap', **review)
        dashboard_path = '/api/workspace/monitoring/dashboard'
        after_review = self.admin.get(dashboard_path).json()['stations']['bantlama']
        self.assertEqual((after_review['total'], after_review['quality']['scrap']), (1, 1))
        self.action(kalite, 'kalite', 'classify', outcome='good', **review)
        self.action(paketleme, 'paketleme', 'pack', **fields)
        monitor = self.client().get('/api/workspace/monitoring').json()
        self.assertEqual(set(monitor['stations']), set(STATION_PORTS))
        self.assertEqual(monitor['stations']['paketleme']['packed']['blue'], 11)
        self.assertEqual(monitor['stations']['tekniker']['faults'][0]['kind'], 'help')
        self.assertIsNone(monitor['stations']['bantlama']['shift'])
        self.assertEqual(bantlama.get(dashboard_path).status_code, 403)
        self.assertEqual(self.client().get(dashboard_path).status_code, 200)
        daily = self.client().get(dashboard_path).json()['stations']
        self.assertEqual(set(daily), {'bantlama', 'paketleme', 'giyotin', 'tekniker', 'konveyor'})
        self.assertFalse(daily['konveyor']['control']['enabled'])
        self.assertEqual(daily['bantlama']['total'], 1)
        self.assertEqual(daily['bantlama']['quality']['good'], 1)
        self.assertEqual(daily['paketleme']['total'], 1)
        self.assertEqual(daily['giyotin']['total'], 2)
        self.assertEqual(daily['giyotin']['workers'][0]['count'], 2)
        self.assertIsNone(daily['paketleme']['work']['activeMs'])
        self.assertNotIn('Örnek Operatör', {row['operator'] for row in daily['tekniker']['workers']})

    def test_erp_cut_and_taping_tablets_share_the_order_and_excel_trace(self):
        self.use_demo()
        folder = Path(self.folder.name)
        workbook_path = folder / 'tablets.xlsx'
        with patch.dict(os.environ, {'MES_WEB_EXCEL_WORKBOOK_PATH': str(workbook_path)}):
            sink = ExcelRuntimeSink(AppConfig(excel_flush_interval_sec=0.01))
            sink.start()
            self.addCleanup(sink.stop)
            manager = OeeRuntimeStateManager(folder / 'production.json')
            manager.import_work_orders([{
                'order_id': 'TABLET-1', 'quantity': 1, 'product_color': 'blue', 'unit': 'adet',
                'station_orders': [
                    {'station_code': 'giyotin', 'station_order_id': 'KES-1', 'target_qty': 2, 'unit': 'adet'},
                    {'station_code': 'bantlama', 'station_order_id': 'BNT-1', 'target_qty': 1, 'unit': 'adet'},
                ],
            }])
            manager.start_work_order('TABLET-1')
            service = SimpleNamespace(excel_sink=sink)
            with patch.object(app_module, 'oee_state_manager', manager), patch.object(app_module, 'runtime_service', service):
                self.app = app_module.create_app()
                self.admin = self.client()
                giyotin = self.station_client('giyotin')
                bantlama = self.station_client('bantlama')
                cut_board = self.action(giyotin, 'giyotin', 'shift-start', operator='Kesim')['board']
                tape_board = self.action(bantlama, 'bantlama', 'shift-start', operator='Bantlama')['board']
                key = cut_board['erpOrder']['key']
                self.action(self.admin, 'malzeme', 'shift-start', operator='Depo')
                self.action(self.admin, 'malzeme', 'receive-empty-boxes', orderKey=key, reference='FIS-01', quantity=1)
                self.assertEqual(cut_board['erpOrder']['stationOrderId'], 'KES-1')
                self.assertEqual(tape_board['erpOrder']['stationOrderId'], 'BNT-1')
                self.assertEqual(cut_board['cut']['blue'], 0)
                start = dict(orderKey=key, color='blue', box='KUTU-1')
                cut = dict(orderKey=key, orderId='TABLET-1', color='blue', count=1, length=100,
                           lot='BANT-1', result='good', shield=True)
                self.action(giyotin, 'giyotin', 'cut', **cut, requestId='cut-1')
                self.action(giyotin, 'giyotin', 'cut', **cut, requestId='cut-1')
                self.action(bantlama, 'bantlama', 'start', 409, **start)
                self.action(giyotin, 'giyotin', 'cut', **cut, requestId='cut-2')
                board = bantlama.get('/api/workspace/tablet/bantlama').json()
                self.assertEqual(board['cut']['blue'], 2)
                self.action(bantlama, 'bantlama', 'start', **start)
                box = dict(orderKey=key, activeBoxId='KUTU-1')
                self.action(bantlama, 'bantlama', 'finish', 409, **box, outcome='good')
                for index in range(5):
                    self.action(bantlama, 'bantlama', 'step', **box, index=index, checked=True)
                board = self.action(bantlama, 'bantlama', 'finish', **box, outcome='good')['board']
                self.assertEqual([(row['id'], row['stage']) for row in board['boxes']], [('KUTU-1', 'handoff')])
                self.action(bantlama, 'bantlama', 'finish', 409, **box, outcome='good')
            sink.stop()
        workbook = load_workbook(workbook_path, read_only=True)
        try:
            headers, *values = workbook['1_Olay_Logu'].values
            rows = [dict(zip(headers, row)) for row in values if row[headers.index('event_uid')]]
            self.assertEqual([(row['station_order_id'], row['station_code'], row['quantity']) for row in rows],
                             [('KES-1', 'giyotin', 1), ('KES-1', 'giyotin', 1),
                              ('BNT-1', 'bantlama', 1), ('BNT-1', 'bantlama', 1)])
            self.assertEqual(rows[-1]['item_id'], 'KUTU-1')
        finally:
            workbook.close()

    def test_routed_box_waits_for_exact_release_and_closes_once_in_excel_and_ferp(self):
        folder = Path(self.folder.name)
        workbook_path = folder / 'flow.xlsx'
        pending = folder / 'ferp-pending'
        self.enterContext(patch.dict(os.environ, {'MES_WEB_EXCEL_WORKBOOK_PATH': str(workbook_path),
                                                  'MES_WEB_FERP_EXPORT_PENDING_DIR': str(pending)}))
        config = AppConfig.from_env()
        manager = OeeRuntimeStateManager(folder / 'flow.json')
        order_id, box_id = 'PILOT-1', 'KUTU-PILOT-1'
        stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        route = [dict(station_code=station, station_order_id=f'PILOT-1-{station.upper()}',
                      target_qty=2 if station == 'giyotin' else 1, unit='adet') for station in stations]
        manager.import_work_orders([dict(order_id=order_id, quantity=1, product_color='blue', unit='adet', station_orders=route)])
        manager.start_work_order(order_id)
        sink = ExcelRuntimeSink(config)
        sink.start()
        self.addCleanup(sink.stop)
        service = SimpleNamespace(excel_sink=sink)
        store = self.enterContext(patch.object(app_module, 'store'))
        mqtt = MqttIngestClient(config, store, excel_sink=sink, oee_state_manager=manager)

        def mega(payload, *, retain=False):
            mqtt._on_message(None, None, SimpleNamespace(topic=config.topics['logs'], payload=payload, retain=retain))

        def measurement(item, measure, color):
            return f'MEGA|TCS3200|STATE=MEASURING|ITEM_ID={item}|MEASURE_ID={measure}|FINAL={color}'

        def release(item, measure):
            return f'MEGA|ROBOT|EVENT=RELEASED|ITEM_ID={item}|MEASURE_ID={measure}'

        with (patch.object(app_module, 'oee_state_manager', manager), patch.object(app_module, 'runtime_service', service),
              patch.object(app_module, 'config', config)):
            self.app = app_module.create_app()
            self.admin = self.client()
            tablets = {station: self.station_client(station) for station in stations}

            def board(station):
                response = tablets[station].get(f'/api/workspace/tablet/{station}')
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            order_key = board('giyotin')['erpOrder']['key']

            def action(station, name, expected=200, **fields):
                return self.action(tablets[station], station, name, expected, orderKey=order_key, **fields)

            for station in stations:
                self.assertIn(f'data-station="{station}"', tablets[station].get(f'/operations/{station}').text)
                action(station, 'shift-start', operator=station)
            self.action(self.admin, 'malzeme', 'shift-start', operator='Depo')
            cut = dict(orderId=order_id, color='blue', count=1, length=100, lot='BANT-1', result='good', shield=True)
            action('giyotin', 'cut', requestId='pilot-cut-1', **cut)
            action('bantlama', 'start', 409, box=box_id, color='blue')
            action('giyotin', 'cut', 409, requestId='wrong-color-cut', **{**cut, 'color': 'red'})
            action('giyotin', 'cut', requestId='pilot-cut-2', **cut)
            action('giyotin', 'cut', requestId='pilot-cut-2', **cut)
            self.assertEqual(board('bantlama')['emptyBoxesAvailable'], 0)
            action('bantlama', 'start', 409, box=box_id, color='blue')
            receipt = dict(orderKey=order_key, reference='DEPO-001', quantity=1)
            self.action(self.admin, 'malzeme', 'receive-empty-boxes', **receipt)
            self.action(self.admin, 'malzeme', 'receive-empty-boxes', **receipt)
            self.assertEqual(board('bantlama')['emptyBoxesAvailable'], 1)
            action('bantlama', 'start', box=box_id, color='blue')
            self.assertEqual(board('bantlama')['emptyBoxesAvailable'], 0)
            for index in range(2):
                action('bantlama', 'step', activeBoxId=box_id, index=index, checked=True)
            self.app = app_module.create_app()
            self.admin = self.client()
            tablets = {station: self.station_client(station) for station in stations}
            after_restart = board('bantlama')
            self.assertEqual(after_restart['activeBox']['steps'], [True, True, False, False, False])
            self.assertEqual(after_restart['shift']['operator'], 'bantlama')
            self.assertEqual(after_restart['emptyBoxesAvailable'], 0)
            self.assertFalse((folder / 'stations.sqlite').exists())
            for index in range(2, 5):
                action('bantlama', 'step', activeBoxId=box_id, index=index, checked=True)
            action('bantlama', 'finish', activeBoxId=box_id, outcome='good')
            conveyor = board('konveyor')
            self.assertEqual(conveyor['erpOrder']['stationOrderId'], 'PILOT-1-KONVEYOR')
            handed_off, = conveyor['boxes']
            self.assertEqual((handed_off['id'], handed_off['orderId'], handed_off['stage']), (box_id, order_id, 'handoff'))
            self.assertNotIn('exitEvent', handed_off)
            observer = self.client().get('/api/workspace/monitoring').json()
            self.assertEqual([item['id'] for item in observer['orders']], [order_id])
            self.assertEqual([box['id'] for box in observer['boxes']], [box_id])
            self.assertEqual(sum(observer['packed'].values()), 0)

            pack_fields = dict(box=box_id, size='S', count=1, label='ETK-1', weight=80, protected=True)
            action('paketleme', 'pack', 409, **pack_fields)
            action('konveyor', 'match', 409, box=box_id, lineItemId='91', measurement='801')
            mega(measurement('91', '801', 'RED'))
            mega(release('91', '801'))
            action('konveyor', 'match', 409, box=box_id, lineItemId='91', measurement='801')
            self.assertEqual(board('paketleme')['boxes'][0]['stage'], 'handoff')
            self.assertEqual(manager.read_state()['workOrders']['ordersById'][order_id]['productionQty'], 0)

            right = measurement('92', '802', 'BLUE')
            mega(right, retain=True)
            action('konveyor', 'match', 409, box=box_id, lineItemId='92', measurement='802')
            mega(right)
            mega('MEGA|AUTO|QUEUE=ENQ|ITEM_ID=92|MEASURE_ID=802|COLOR=BLUE|TRAVEL_MS=50')
            self.assertEqual(board('konveyor')['lineMeasurements'][-1], {'item_id': '92', 'measure_id': '802', 'color': 'blue'})
            match = dict(box=box_id, lineItemId='92', measurement='802')
            action('konveyor', 'match', **match)
            action('konveyor', 'match', **match)
            mega(release('92', '999'))
            mega('MEGA|ROBOT|EVENT=RELEASED|ITEM_ID=92')
            mega('MEGA|AUTO|EVENT=PICKPLACE_DONE|ITEM_ID=92|MEASURE_ID=802')
            action('konveyor', 'exit', 409, box=box_id)
            action('paketleme', 'pack', 409, **pack_fields)
            self.assertEqual(board('paketleme')['boxes'][0]['stage'], 'transit')

            mega(release('92', '802'))
            mega(release('92', '802'))
            ready, = board('paketleme')['boxes']
            self.assertEqual((ready['id'], ready['orderId'], ready['stage']), (box_id, order_id, 'exited'))
            action('paketleme', 'pack', **pack_fields)
            action('paketleme', 'pack', 409, **pack_fields)
            action('paketleme', 'seal', 422)
            self.assertFalse(pending.exists())
            with patch.object(app_module, 'write_packing_closure', side_effect=OSError('test disk failure')):
                action('paketleme', 'seal', 503, confirmed=True)
            self.assertEqual(board('paketleme')['carton']['stage'], 'sealed')
            self.assertEqual(board('paketleme')['erpDelivery']['status'], 'error')
            self.assertEqual(manager.read_state()['workOrders']['ordersById'][order_id]['status'], 'completed')
            action('paketleme', 'retry-erp')
            self.assertEqual(board('paketleme')['erpDelivery']['status'], 'queued')
            action('paketleme', 'seal', confirmed=True)
            mega(right)
            mega(release('92', '802'))
            state = manager.read_state()
            self.assertEqual(state['workOrders']['ordersById'][order_id]['productionQty'], 1)
            self.assertEqual(len(state['workOrders']['completionLog']), 1)
            self.assertEqual(state['workOrders']['inventoryByProduct'], {})
            self.assertEqual(state['itemsById']['92']['work_order_id'], order_id)

        export_path, = pending.glob('*.json')
        export = json.loads(export_path.read_text(encoding='utf-8'))
        export_path.rename(folder / 'accepted-by-test-consumer.json')
        self.assertEqual(manager.queue_packing_export(order_key, lambda _: self.fail('Kuyruğa yeniden eklenmemeli.')), 'queued')
        self.assertFalse(list(pending.glob('*.json')))
        self.assertEqual(export['schema'], 'ferp_mes_export.v1')
        self.assertEqual(export['work_order']['ferp_labels']['lblMMFB0_NUMBER'], order_id)
        event, = export['station_flow']
        self.assertEqual((event['item_id'], event['station_order_id'], event['measure_id'], event['operator']),
                         (box_id, 'PILOT-1-PAKETLEME', '802', 'paketleme'))

        sink.stop()
        restarted = ExcelRuntimeSink(config)
        restarted.start()
        try:
            restarted.record_work_order_state(state, datetime.now(timezone.utc).isoformat())
        finally:
            restarted.stop()
        workbook = load_workbook(workbook_path, read_only=True)
        try:
            headers, *values = workbook['1_Olay_Logu'].values
            rows = [dict(zip(headers, row)) for row in values if row[headers.index('event_uid')]]
            self.assertEqual(len(rows), 7)
            self.assertEqual(len({row['event_uid'] for row in rows}), 7)
            self.assertEqual({(row['production_order_id'], row['item_id']) for row in rows}, {(order_id, box_id)})
            self.assertCountEqual([row['event_type_code'] for row in rows],
                                  ['manual_cut_recorded', 'manual_cut_recorded', 'empty_box_consumed', 'taping_completed',
                                   'conveyor_matched', 'conveyor_exit_verified', 'packing_closed'])
            closed, = [row for row in rows if row['event_type_code'] == 'packing_closed']
            self.assertEqual(closed['event_uid'], event['event_uid'])
            self.assertEqual(closed['station_order_id'], event['station_order_id'])
        finally:
            workbook.close()

    def test_monitoring_clips_day_and_excludes_overlapping_downtime_from_work(self):
        self.use_demo()
        supervisor = self.client()
        bantlama = self.station_client('bantlama')
        technician = self.station_client('tekniker')
        url = '/api/workspace/monitoring/dashboard'
        midnight = datetime(2026, 11, 26, 21, tzinfo=timezone.utc).timestamp()
        minute = -10

        def clock():
            return midnight + minute * 60

        def board():
            return supervisor.get(url).json()['stations']

        with patch('mes_web.station_workflow.time', SimpleNamespace(time=clock)), patch('mes_web.station_monitoring.time', clock):
            self.action(bantlama, 'bantlama', 'shift-start', operator='Bantlama Operatörü')
            self.assertEqual(board()['bantlama']['status'], 'idle')
            box = 'KUTU-IZLEME'
            self.action(bantlama, 'bantlama', 'start', box=box, color='blue')
            minute = 5
            self.assertEqual(board()['bantlama']['status'], 'running')
            self.assertEqual(board()['bantlama']['work']['activeMs'], 300_000)
            self.action(bantlama, 'bantlama', 'pause', activeBoxId=box, reason='Besleme bekliyor')
            self.assertEqual(board()['bantlama']['status'], 'paused')
            self.action(bantlama, 'bantlama', 'fault', description='Merdane kontrolü')

            minute = 7
            self.action(technician, 'tekniker', 'shift-start', operator='Bakım Teknikeri')
            issue = self.admin.get('/api/workspace/monitoring').json()['faults'][0]['id']
            self.action(technician, 'tekniker', 'accept', fault=issue)
            self.assertEqual(board()['bantlama']['status'], 'maintenance')
            self.assertEqual(board()['tekniker']['status'], 'running')
            minute = 10
            self.action(bantlama, 'bantlama', 'resume', activeBoxId=box)
            minute = 12
            self.action(technician, 'tekniker', 'resolve', fault=issue, category='Merdane', parts='Yok',
                        intervention='Kontrol edildi', downtime=5, outcome='repaired', tested=True)
            self.assertEqual(board()['bantlama']['status'], 'running')
            minute = 15
            self.action(bantlama, 'bantlama', 'finish', activeBoxId=box, outcome='rework', reason='Kontrol gerekli')
            self.action(bantlama, 'bantlama', 'finish', 409, activeBoxId=box, outcome='rework', reason='Tekrar')
            minute = 16
            self.action(bantlama, 'bantlama', 'shift-end')
            self.assertEqual(supervisor.get(url).json()['date'], '2026-11-27')
            daily = board()
            taping = daily['bantlama']
            self.assertEqual((taping['total'], taping['quality']['rework'], taping['hourly'][0]), (1, 1, 1))
            self.assertEqual(taping['status'], 'stopped')
            self.assertEqual(taping['work'], {'activeMs': 480_000, 'stoppedMs': 120_000, 'maintenanceMs': 300_000,
                                            'idleMs': 60_000, 'stopCount': 2, 'reasons': ['Besleme bekliyor', 'Merdane kontrolü']})
            self.assertEqual((taping['workers'][0]['count'], taping['workers'][0]['activeMs']), (1, 480_000))
            self.assertIsNotNone(taping['workers'][0]['end'])
            self.assertEqual((daily['tekniker']['total'], daily['tekniker']['work']['activeMs']), (1, 300_000))
            task = daily['tekniker']['tasks'][0]
            self.assertEqual((task['id'], task['status'], task['activeMs']), (issue, 'resolved', 300_000))

    def test_rejected_box_preserves_consumption_and_releases_replacement_cut_budget(self):
        stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        order = 'MULTI-BOX'
        route = [dict(station_code=station, station_order_id=f'{order}-{station}',
                      target_qty=4 if station == 'giyotin' else 2, unit='adet') for station in stations]
        self.manager.import_work_orders([dict(order_id=order, quantity=2, unit='adet', product_color='blue', station_orders=route)])
        self.manager.start_work_order(order)
        self.enterContext(patch.object(app_module.runtime_service.excel_sink, 'record_work_order_state'))
        for station in ('giyotin', 'bantlama', 'malzeme'):
            self.action(self.admin, station, 'shift-start', operator=station)
        key = self.admin.get('/api/workspace/tablet/bantlama').json()['erpOrder']['key']
        self.action(self.admin, 'malzeme', 'receive-empty-boxes', orderKey=key, reference='DEPO-MULTI', quantity=2)
        cut = dict(orderKey=key, orderId=order, color='blue', length=100, lot='LOT', result='good', shield=True)
        self.action(self.admin, 'giyotin', 'cut', **cut, count=4, requestId='first-cut')
        self.action(self.admin, 'bantlama', 'start', orderKey=key, color='blue', box='FIRE')
        self.action(self.admin, 'bantlama', 'finish', orderKey=key, activeBoxId='FIRE', outcome='scrap', reason='Kutu hasarlı')
        self.action(self.admin, 'giyotin', 'cut', **cut, count=2, requestId='replacement-cut')
        self.action(self.admin, 'giyotin', 'cut', 409, **cut, count=1, requestId='extra-cut')
        self.action(self.admin, 'bantlama', 'start', orderKey=key, color='blue', box='SAGLAM-1')
        run = self.manager.read_state()['cuttingWorkflow']['tabletRuns'][key]
        self.assertEqual(run['boxes'][0]['productionEvent']['event_type_code'], 'taping_scrap')
        self.assertEqual(run['boxes'][0]['emptyBoxReceipt'], 'DEPO-MULTI')
        self.assertEqual(run['activeBox']['emptyBoxReceipt'], 'DEPO-MULTI')
        self.assertEqual(self.admin.get('/api/workspace/tablet/bantlama').json()['emptyBoxesAvailable'], 0)

    def test_manual_cut_replay_preserves_quantity_and_source_across_restart(self):
        self.use_demo()
        self.action(self.admin, 'giyotin', 'shift-start', operator='Örnek Operatör')
        fields = dict(color='blue', count=2, lot='KESIM-TEST', length=100, result='good', shield=True,
                      orderId='WO-2026-0456', requestId='cut-request')
        self.action(self.admin, 'giyotin', 'cut', 409, **{**fields, 'orderId': 'WO-2026-0457'})
        first = self.action(self.admin, 'giyotin', 'cut', **fields)['board']
        self.assertEqual(first['cut']['blue'], 36)
        record = first['cutLog'][0]
        self.assertEqual((record['orderId'], record['source']), ('WO-2026-0456', 'manual'))
        self.assertTrue(record['recordedAt'].endswith('+00:00'))
        self.assertNotIn('recordedAt', first['cutLog'][-1])

        self.app = app_module.create_app()
        admin = self.client()
        replay = self.action(admin, 'giyotin', 'cut', **fields)['board']
        self.assertEqual(replay['cut'], first['cut'])
        self.assertEqual(replay['cutLog'], first['cutLog'])
        self.action(admin, 'giyotin', 'cut', 409, **{**fields, 'count': 3})
        scrap = self.action(admin, 'giyotin', 'cut', **{**fields, 'requestId': 'fire', 'result': 'scrap'})['board']
        self.assertEqual(scrap['cut'], first['cut'])
        self.assertEqual(scrap['cutLog'][0]['result'], 'scrap')

    def test_template_publication_is_shared_and_persists_across_apps(self):
        self.use_demo()
        engineer = self.client()
        template = {'title': 'Kalite kontrol listesi', 'shiftPosition': 'compact', 'cards': [{'kind': 'steps'}],
                    'steps': [{'label': 'Örnek kontrol', 'kind': 'check', 'required': True}]}
        draft = engineer.put('/api/workspace/templates/kalite', json={'revision': 0, 'design': template})
        self.assertEqual(draft.status_code, 200, draft.text)
        self.assertEqual(engineer.put('/api/workspace/templates/kalite', json={'revision': 0, 'design': template}).status_code, 409)
        tablet = self.station_client('kalite')
        self.assertIsNone(tablet.get('/api/workspace/tablet/kalite').json()['template'])
        published = engineer.post('/api/workspace/templates/kalite/publish', json={'revision': 1})
        self.assertEqual(published.status_code, 200, published.text)
        self.action(tablet, 'kalite', 'shift-start', operator='Örnek Operatör')
        self.action(tablet, 'kalite', 'template-record', 422, version='1')
        self.action(tablet, 'kalite', 'template-record', version='1', **{'step-0':'on'})
        self.app = app_module.create_app()
        copy = self.client().get('/api/workspace/monitoring').json()['stations']['kalite']
        self.assertEqual(copy['template']['design']['title'], 'Kalite kontrol listesi')
        self.assertEqual(copy['template']['design']['shiftPosition'], 'compact')
        self.assertEqual(copy['templateRecord']['values'], [True])

    def test_conveyor_start_checks_station_current_shift_and_active_order(self):
        mqtt_config = AppConfig(conveyor_control_enabled=True, mqtt_host='127.0.0.1',
                                mqtt_username='mes', mqtt_password='test')
        sent = []
        other_thread = self.enterContext(ThreadPoolExecutor(max_workers=1))

        def can_edit_runtime():
            if not self.manager._lock.acquire(blocking=False):
                return False
            self.manager._lock.release()
            return True

        def publish(command):
            # A shift closure uses this same manager lock. Try it from a distinct thread.
            self.assertEqual(other_thread.submit(can_edit_runtime).result(timeout=5), command == 'stop')
            sent.append(command)

        control = ConveyorControl(mqtt_config, publish)
        control.broker_connection(True)
        control.bridge_status(parse_bridge_status_line('ESP32|BRIDGE|QUEUE=0|UPTIME_MS=1000|WIFI=1|MQTT=1'))
        control.receive_mega('MEGA|STATUS|AUTO=0|CONVEYOR=STOP|BRIDGE_SEQ=1|BRIDGE_RX_MS=1001', status=True)
        self.enterContext(patch.object(app_module.runtime_service.mqtt_client, 'conveyor', control))
        self.app = app_module.create_app()
        self.admin = self.client()
        tablet = self.station_client('konveyor')
        wrong_tablet = self.station_client('bantlama')
        url = '/api/workspace/tablet/konveyor'
        legacy = '/api/modules/konveyor_main/commands'
        start = {'action': 'conveyor-start', 'fields': {'orderKey': 'stale-order'}}
        self.assertEqual(wrong_tablet.post(f'{url}/actions', json=start).status_code, 403)
        self.assertEqual(self.admin.post(legacy, json={'kind': 'manual', 'value': 'START'}).status_code, 409)
        self.assertEqual(self.admin.post(legacy, json={'kind': 'manual', 'value': 'status\nstart'}).status_code, 400)
        for kind, value in [('manual', 'SPEED 100'), ('manual', 'servo 10 20 30 40'),
                            ('manual', 's3 30'), ('preset', 'cal x')]:
            response = self.admin.post(legacy, json={'kind': kind, 'value': value})
            self.assertEqual((response.status_code, response.json()['detail']), (409, 'DEVICE_SETTINGS_READ_ONLY'))
        self.action(tablet, 'konveyor', 'conveyor-start', 409, orderKey='stale-order')
        self.action(tablet, 'konveyor', 'shift-start', operator='Operatör')
        self.action(tablet, 'konveyor', 'conveyor-start', 409, orderKey='stale-order')
        self.action(tablet, 'konveyor', 'check', speed=0, sensor='on', stop='on')
        self.action(tablet, 'konveyor', 'conveyor-start', 409, orderKey='stale-order')

        route = [dict(station_code=station, station_order_id=f'ORDER-{station}',
                      target_qty=2 if station == 'giyotin' else 1, unit='adet')
                 for station in ('giyotin', 'bantlama', 'konveyor', 'paketleme')]
        self.manager.import_work_orders([dict(order_id='ORDER', quantity=1, product_color='blue',
                                              unit='adet', station_orders=route)])
        self.manager.start_work_order('ORDER')
        board = tablet.get(url).json()
        self.assertTrue(board['conveyorControl']['canStart'])
        preview = self.admin.get(url + '?preview=1').json()['conveyorControl']
        self.assertFalse(preview['canStart'])
        self.assertFalse(preview['canStop'])
        self.assertIn('önizleme', preview['startReason'])
        order_key = board['erpOrder']['key']
        self.action(tablet, 'konveyor', 'conveyor-start', 409, orderKey='stale-order')
        self.assertEqual(sent, [])
        self.action(tablet, 'konveyor', 'conveyor-start', orderKey=order_key)
        self.action(tablet, 'konveyor', 'conveyor-start', orderKey=order_key)
        self.assertEqual(self.admin.post(legacy, json={'kind': 'preset', 'value': 'start'}).status_code, 200)
        self.assertEqual(sent, ['start'])
        self.action(tablet, 'konveyor', 'shift-end')
        self.action(tablet, 'konveyor', 'conveyor-stop')
        self.assertEqual(sent, ['start', 'stop'])
        self.action(tablet, 'konveyor', 'shift-start', operator='Yeni operatör')
        self.assertIsNone(tablet.get(url).json()['conveyorCheck'])

    def test_staff_monitor_conveyor_commands_share_acknowledgements_with_tablets(self):
        mqtt_config = AppConfig(conveyor_control_enabled=True, mqtt_host='127.0.0.1',
                                mqtt_username='mes', mqtt_password='test')
        sent = []
        control = ConveyorControl(mqtt_config, sent.append, clock=lambda: 100)
        control.broker_connection(True)
        control.bridge_status(parse_bridge_status_line('ESP32|BRIDGE|QUEUE=0|UPTIME_MS=1000|WIFI=1|MQTT=1'))
        control.receive_mega('MEGA|STATUS|AUTO=0|CONVEYOR=STOP|BRIDGE_SEQ=1|BRIDGE_RX_MS=1001', status=True)
        self.enterContext(patch.object(app_module.runtime_service.mqtt_client, 'conveyor', control))
        self.app = app_module.create_app()
        admin, engineer, supervisor = (self.client() for _ in range(3))
        tablet = self.station_client('konveyor')
        url = '/api/workspace/monitoring/conveyor/commands'
        dashboard = '/api/workspace/monitoring/dashboard'
        tablet_api = '/api/workspace/tablet/konveyor'

        for actor in (admin, engineer, supervisor):
            self.assertTrue(actor.get(tablet_api).json()['staffConveyorCommands'])
            stations = actor.get(dashboard).json()['stations']
            self.assertEqual(set(stations), {'konveyor', 'bantlama', 'paketleme', 'tekniker', 'giyotin'})
            self.assertEqual(stations['konveyor']['control']['motor'], 'stop')
        self.assertFalse(tablet.get(tablet_api).json()['staffConveyorCommands'])
        self.assertEqual(tablet.post(url, json={'action': 'stop'}).status_code, 403)
        self.assertEqual(supervisor.post(url, json={'action': 'stop'},
                                         headers={'Origin': 'https://other.example'}).status_code, 403)
        self.assertEqual(engineer.post(url, json={'action': 'shift-start'}).status_code, 422)
        self.assertEqual(engineer.post(url, json={'action': 'start'}).status_code, 422)
        self.assertEqual(engineer.post(url, json={'action': 'start', 'orderKey': 'x'}).status_code, 409)

        route = [dict(station_code=station, station_order_id=f'ORDER-{station}',
                      target_qty=2 if station == 'giyotin' else 1, unit='adet')
                 for station in ('giyotin', 'bantlama', 'konveyor', 'paketleme')]
        self.manager.import_work_orders([dict(order_id='ORDER', quantity=1, product_color='blue',
                                              unit='adet', station_orders=route)])
        self.manager.start_work_order('ORDER')
        order_key = engineer.get(dashboard).json()['stations']['konveyor']['orderKey']
        self.action(tablet, 'konveyor', 'shift-start', operator='Operatör')
        self.assertEqual(engineer.post(url, json={'action': 'start', 'orderKey': order_key}).status_code, 409)
        self.action(tablet, 'konveyor', 'check', speed=0, sensor='on', stop='on')
        self.assertEqual(engineer.post(url, json={'action': 'start', 'orderKey': 'stale'}).status_code, 409)
        for actor in (engineer, admin, supervisor):
            response = actor.post(url, json={'action': 'start', 'orderKey': order_key})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['conveyor']['control']['pending'], 'start')
        self.assertEqual(sent, ['start'])
        control.receive_mega('MEGA|AUTO|CMD=START|BRIDGE_SEQ=2|BRIDGE_RX_MS=1002', status=False)
        control.receive_mega('MEGA|STATUS|AUTO=1|CONVEYOR=RUN|BRIDGE_SEQ=3|BRIDGE_RX_MS=1003', status=True)
        command_status = engineer.get(dashboard).json()['stations']['konveyor']['control']
        self.assertEqual(command_status, tablet.get(tablet_api).json()['conveyorControl'])
        self.assertEqual(command_status['result']['state'], 'confirmed')

        self.action(tablet, 'konveyor', 'shift-end')
        response = supervisor.post(url, json={'action': 'stop'})
        self.assertEqual(response.json()['conveyor']['control']['pending'], 'stop')
        self.assertEqual(sent, ['start', 'stop'])
        control.broker_connection(False)
        self.assertEqual(engineer.post(url, json={'action': 'stop'}).status_code, 503)
        self.assertEqual(engineer.get(dashboard).json()['stations']['konveyor']['control']['result']['state'], 'unconfirmed')

    def test_bantlama_stepper_is_a_fixed_card_with_no_custom_steps_required(self):
        card = {'kind': 'stepper', 'title': 'İş Adımları', 'size': 'full', 'source': 'fixed'}
        template = {'title': 'Bantlama', 'cards': [card]}
        draft = {'revision': 0, 'design': template}
        self.assertEqual(self.admin.put('/api/workspace/templates/kalite', json=draft).status_code, 422)
        self.assertEqual(self.admin.put('/api/workspace/templates/bantlama', json=draft).status_code, 200)
        published = self.admin.post('/api/workspace/templates/bantlama/publish', json={'revision': 1})
        self.assertEqual(published.status_code, 200, published.text)
        self.assertEqual(published.json()['published']['design']['cards'][0]['kind'], 'stepper')

    def test_technician_quality_and_material_actions(self):
        self.use_demo()
        technician = self.station_client('tekniker')
        quality = self.station_client('kalite')
        material = self.station_client('malzeme')
        for tablet, station in ((technician, 'tekniker'), (quality, 'kalite'), (material, 'malzeme')):
            self.action(tablet, station, 'shift-start', operator='Örnek Operatör')
        self.action(technician, 'tekniker', 'accept', fault='ARZ-014')
        self.action(technician, 'tekniker', 'reply', fault='ARZ-014', reply='Örnek inceleme')
        repair = dict(fault='ARZ-014', category='Örnek', parts='Stokta', intervention='Örnek işlem', downtime=5, outcome='repaired')
        self.action(technician, 'tekniker', 'resolve', 422, **repair)
        result = self.action(technician, 'tekniker', 'resolve', tested=True, **repair)
        self.assertEqual(result['board']['faults'][0]['status'], 'resolved')
        result = self.action(quality, 'kalite', 'classify', box='KUTU-785', outcome='allowed', instrument='Örnek ölçer',
                             measured=5, tolerance='Örnek tolerans', visual='good', reason='Örnek karar')
        self.assertEqual(result['board']['qualityLog'][0]['outcome'], 'allowed')
        self.action(material, 'malzeme', 'dispatch', 409, barcode='BAR-TEST', location='Örnek raf', color='blue', quantity=100, condition=True)
        result = self.action(material, 'malzeme', 'dispatch', barcode='BAR-TEST', location='Örnek raf', color='blue', quantity=2, condition=True)
        self.assertEqual(result['board']['materials']['blue'], 10)
        self.assertEqual(result['board']['dispatches'][0]['barcode'], 'BAR-TEST')


if __name__ == '__main__':
    unittest.main()
