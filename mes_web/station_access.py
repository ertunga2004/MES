"""Route each direct kiosk port to its own station."""

from urllib.parse import urlencode

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse


STATIONS = {
    'bantlama': 'Bantlama', 'paketleme': 'Paketleme', 'giyotin': 'Giyotin',
    'konveyor': 'Konveyör', 'tekniker': 'Tekniker',
    'kalite': 'Kalite', 'malzeme': 'Malzeme',
}
STATION_PORTS = {
    'bantlama': 18781, 'paketleme': 18782, 'giyotin': 18783,
    'konveyor': 18785, 'tekniker': 18786, 'kalite': 18787, 'malzeme': 18788,
}
PORT_STATIONS = {port: station for station, port in STATION_PORTS.items()}
LAN_TABLET_STATIONS = ('bantlama', 'paketleme', 'giyotin', 'konveyor')
LOOPBACK = {'127.0.0.1', '::1', 'localhost'}
DIRECT_STATION = 'mes.direct_station'
RELEASE_ROUTE_PATH = '/api/mes/work-orders/release-route'
TABLET_ASSETS = {
    '/static/kiosk.css', '/static/styles.css', '/static/atolye-tablets.css',
    '/static/atolye-tablets.mjs', '/static/atolye-tablet-state.mjs',
    '/static/atolye-onizleme-core.js', '/static/atolye-onizleme-data.js',
    '/static/conveyor-controls.mjs', '/static/conveyor-controls.css',
}


def workspace_url(tab):
    return '/?' + urlencode({'module': 'konveyor_main', 'tab': tab}, safe='/')


def listener_station(connection):
    server = connection.scope.get('server')
    return PORT_STATIONS.get(server[1]) if server else None


def requested_station(connection):
    path = connection.url.path
    if path in {'/bantlama', '/paketleme', '/konveyor'}:
        return path[1:]
    if path == '/':
        tab = connection.query_params.get('tab', '')
        return tab.removeprefix('operations/') if tab.startswith('operations/') else None
    if path.startswith('/operations/'):
        return path.removeprefix('/operations/')
    if path == '/tablet-ekrani':
        return connection.query_params.get('istasyon')
    return None


class WorkspaceBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] not in {'http', 'websocket'}:
            return await self.app(scope, receive, send)
        connection = HTTPConnection(scope)
        station = listener_station(connection)
        if station is None:
            return await self.app(scope, receive, send)
        if scope['type'] == 'websocket':
            return await send({'type': 'websocket.close', 'code': 1008})
        path = connection.url.path
        method = scope['method']
        read_paths = TABLET_ASSETS | {'/tablet-eslestir', '/health', '/favicon.ico'}
        is_station_view = requested_station(connection) == station or (path == '/' and not connection.query_params.get('tab'))
        station_api = f'/api/workspace/tablet/{station}'
        if (
            method in {'GET', 'HEAD'} and (is_station_view or path in read_paths)
            or method == 'GET' and path == station_api
            or method == 'POST' and path == f'{station_api}/actions'
        ):
            return await self.app(scope, receive, send)
        return await JSONResponse({'detail': 'Bu port yalnız kendi istasyonuna hizmet verir.'}, status_code=403)(scope, receive, send)
