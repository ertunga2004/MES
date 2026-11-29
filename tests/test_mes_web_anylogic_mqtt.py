import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from mes_web.anylogic_gateway import AnyLogicGateway, AnyLogicSession
from mes_web.anylogic_mqtt import AnyLogicMqttClient
from mes_web.anylogic_runner import SimulationError


class AnyLogicMqttTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)

    def test_packets_cannot_roll_back_frame_or_report_data_after_disconnect(self):
        client = AnyLogicMqttClient(self.workspace)
        client.peer.connected = True
        run = {'id': uuid4().hex}
        status = {'available': True, 'state': 'running', 'run': run}
        bridge = uuid4().hex
        client._receive('telemetry', {'bridgeId': bridge, 'seq': 3, 'status': status, 'frame': {'seq': 9}})
        client._receive('telemetry', {'bridgeId': bridge, 'seq': 2, 'status': status, 'frame': {'seq': 8}})
        self.assertEqual(client.frame()['frame'], {'seq': 9})
        self.assertIsNotNone(client.status()['lastDataAt'])
        client._disconnected()
        self.assertFalse(client.status()['bridgeConnected'])
        self.assertIsNone(client.frame()['frame'])

    def test_duplicate_command_republishes_ack_without_repeating_operation(self):
        gateway = AnyLogicGateway(self.workspace)
        request_id = uuid4().hex
        command = {'requestId': request_id}
        with (
            patch.object(gateway, '_apply', return_value={'state': 'running'}) as apply,
            patch.object(gateway, '_ack') as ack,
        ):
            gateway._handle(command)
            gateway._handle(command)
        apply.assert_called_once_with(command)
        self.assertEqual(ack.call_count, 2)
        self.assertEqual(ack.call_args_list[0], ack.call_args_list[1])

    def test_expired_and_invalid_commands_are_rejected(self):
        gateway = AnyLogicGateway(self.workspace)
        command = {'action': 'start', 'mode': 'TEST', 'scenario': 'T07', 'speed': 2, 'issuedAt': time() - 90}
        with self.assertRaises(SimulationError) as expired:
            gateway._validate(command)
        self.assertEqual(expired.exception.status, 408)
        with self.assertRaises(SimulationError) as invalid:
            gateway._validate({**command, 'issuedAt': time(), 'speed': True})
        self.assertEqual(invalid.exception.status, 422)

    def test_local_mes_observes_and_controls_the_same_desktop_run(self):
        session = AnyLogicSession(self.workspace)
        run_id = uuid4().hex
        run = session.runner.runs / run_id
        live = run / 'live'
        live.mkdir(parents=True)
        frame = {'schemaVersion': 1, 'type': 'anylogic-state', 'runId': run_id, 'seq': 4, 'simTime': 12,
                 'scenario': 'T07', 'productionMode': 'TEST', 'giyotin': {'active': True}}
        (live / 'live-state.json').write_text(json.dumps(frame), encoding='utf-8')
        sidecar = session.directory / 'desktop.json'
        desktop = {'id': run_id, 'engineRunId': run_id, 'state': 'running', 'speed': 3.5}
        sidecar.write_text(json.dumps(desktop), encoding='utf-8')
        self.assertEqual(session.status()['run']['origin'], 'desktop')
        self.assertEqual(session.status()['speed'], 3.5)
        self.assertEqual(session.frame()['frame']['seq'], 4)
        self.assertIs(session.frame()['frame']['giyotin']['active'], True)
        options = {'run_id': run_id, 'mode': 'TEST', 'scenario': 'T07'}
        with self.assertRaises(SimulationError) as duplicate:
            session.command('start', **options)
        self.assertEqual(duplicate.exception.status, 409)

        def acknowledge(_delay):
            request_id, action, speed, _ = (run / 'command.txt').read_text(encoding='utf-8').splitlines()
            desktop.update(requestId=request_id, ok=True)
            if action == 'speed':
                desktop['speed'] = int(speed)
            else:
                desktop['state'] = {'pause': 'paused', 'resume': 'running', 'stop': 'stopped'}[action]
            sidecar.write_text(json.dumps(desktop), encoding='utf-8')

        with patch('mes_web.anylogic_gateway.sleep', side_effect=acknowledge):
            self.assertEqual(session.command('speed', speed=5, **options)['speed'], 5)
            self.assertEqual(session.command('pause', **options)['state'], 'paused')
            self.assertEqual(session.command('resume', **options)['state'], 'running')
            self.assertEqual(session.command('stop', **options)['state'], 'stopped')
        self.assertEqual(session.frame()['run']['id'], run_id)
        self.assertEqual(session.frame()['frame']['seq'], 4)

    def test_local_desktop_keeps_status_during_a_brief_file_replacement(self):
        session = AnyLogicSession(self.workspace)
        session.directory.mkdir(parents=True)
        sidecar = session.directory / 'desktop.json'
        run_id = uuid4().hex
        sidecar.write_text(json.dumps({'id': run_id, 'state': 'running'}), encoding='utf-8')
        written_at = sidecar.stat().st_mtime
        self.assertEqual(session.status()['state'], 'running')

        sidecar.unlink()
        with patch('mes_web.anylogic_gateway.time', return_value=written_at + 0.5):
            cached = session.status()
            self.assertTrue(cached['engineConnected'])
            self.assertEqual(cached['run']['id'], run_id)
        with patch('mes_web.anylogic_gateway.time', return_value=written_at + 3.1):
            expired = session.status()
            self.assertFalse(expired['engineConnected'])
            self.assertEqual(expired['state'], 'stopped')
