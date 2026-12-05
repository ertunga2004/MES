"""Run the Giyotin kiosk against a disposable, in-process demo device."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import RedirectResponse
import uvicorn

from .giyotin_nano_fake import FakeGiyotinNano


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18880)
    parser.add_argument('--device', choices=('ready', 'not-ready', 'offline', 'no-result'), default='ready')
    args = parser.parse_args()

    with TemporaryDirectory(prefix='mes-giyotin-preview-') as folder:
        data = Path(folder)
        for name in tuple(os.environ):
            if name.startswith(('MES_WEB_', 'MES_ANYLOGIC_')):
                del os.environ[name]
        os.environ.update(MES_WEB_WORKSPACE_PC_MODE='1', MES_WEB_WORKSPACE_LOCAL_PREVIEW='1',
                          MES_WEB_OEE_RUNTIME_STATE_PATH=str(data / 'state.json'),
                          MES_WEB_WORKSPACE_STATE_PATH=str(data / 'workspace.sqlite'),
                          MES_WEB_EXCEL_ENABLED='0', MES_WEB_MQTT_HOST='', MES_WEB_PUBLISH_ENABLED='1',
                          MES_WEB_GIYOTIN_PROTOCOL4_ENABLED='1')
        from .app import app, oee_state_manager
        from .station_workflow import StationWorkflow

        stations = ('giyotin', 'bantlama', 'konveyor', 'paketleme')
        oee_state_manager.import_work_orders([{
            'order_id': order_id, 'stock_code': 'KUTU-MAVI', 'stock_name': 'Mavi Test Kutusu',
            'product_color': 'blue', 'quantity': 2, 'unit': 'adet',
            'station_orders': [{'station_code': station, 'station_order_id': f'{order_id}-{station}',
                                'target_qty': 4 if station == 'giyotin' else 2, 'unit': 'adet'}
                               for station in stations],
        } for order_id in ('TEST-GIYOTIN-001', 'TEST-GIYOTIN-002', 'TEST-GIYOTIN-003')], replace_existing=False)
        oee_state_manager.start_work_order('TEST-GIYOTIN-001')
        StationWorkflow(oee_state_manager).action('giyotin', 'shift-start', {'operator': 'Örnek operatör'})

        runtime = app.state.preview_giyotin_runtime
        nano = FakeGiyotinNano(runtime)
        runtime.publish = nano.enqueue
        nano.ready = args.device != 'not-ready'
        nano.set_online(args.device != 'offline')
        app.state.preview_giyotin_controls = True

        @app.middleware('http')
        async def refresh_fake_device(request, call_next):
            if request.url.path == '/api/workspace/tablet/giyotin':
                with runtime.lock:
                    nano.refresh()
            return await call_next(request)

        @app.post('/giyotin-deneme')
        async def fake_device_action(request: Request):
            action = parse_qs((await request.body()).decode('ascii')).get('action', [''])[0]
            with runtime.lock:
                if action == 'press':
                    nano.set_buttons(True, True)
                elif action == 'release':
                    nano.set_buttons(False, False)
                elif action == 'complete' and args.device != 'no-result':
                    nano.complete()
                elif action == 'offline':
                    nano.set_online(False)
                elif action == 'online':
                    nano.set_online(True)
            return RedirectResponse('/operations/giyotin', status_code=303)

        # The HTTP app serves the kiosk, but the lifespan that starts MQTT never runs.
        uvicorn.run(app, host='127.0.0.1', port=args.port, lifespan='off')


if __name__ == '__main__':
    main()
