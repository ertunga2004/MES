"""Run the main MES and the station ports with one application lifecycle."""

from contextlib import ExitStack
from ipaddress import IPv4Interface, ip_address
import os
import socket

import uvicorn
from starlette.responses import JSONResponse
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from .station_access import DIRECT_STATION, LAN_TABLET_STATIONS, LOOPBACK, PORT_STATIONS, STATION_PORTS


class StationListeners:
    def __init__(self, app, tablet_ipv4: IPv4Interface | None = None):
        self.app = app
        self.tablet_ipv4 = tablet_ipv4
        self.main = ProxyHeadersMiddleware(app, trusted_hosts=os.environ.get('FORWARDED_ALLOW_IPS', '127.0.0.1'))

    async def __call__(self, scope, receive, send):
        server = scope.get('server')
        if server and server[1] in PORT_STATIONS:
            if self.tablet_ipv4 and server[0] == str(self.tablet_ipv4.ip):
                client = scope.get('client')
                if not client or ip_address(client[0]) not in self.tablet_ipv4.network:
                    if scope['type'] == 'websocket':
                        return await send({'type': 'websocket.close', 'code': 1008})
                    response = JSONResponse({'detail': 'Bu porta yalnız tablet ağından erişilebilir.'}, status_code=403)
                    return await response(scope, receive, send)
            # Preserve the direct socket peer on the tablet ports.
            return await self.app({**scope, DIRECT_STATION: True}, receive, send)
        return await self.main(scope, receive, send)


def run_station_ports(app, host: str, main_port: int, *, tablet_ipv4: IPv4Interface | None = None,
                      lifespan: str = 'auto', log_level: str = 'info'):
    if main_port in STATION_PORTS.values():
        raise ValueError('MES ana paneli istasyon portlarından ayrı olmalı.')
    addresses = [(host, port) for port in (main_port, *STATION_PORTS.values())]
    if tablet_ipv4:
        if host not in LOOPBACK or tablet_ipv4.ip.is_loopback or tablet_ipv4.ip.is_unspecified:
            raise ValueError('Tablet ağı kullanılırken ana panel yerel adreste kalmalı ve tablet adresi ayrı olmalı.')
        addresses.extend((str(tablet_ipv4.ip), STATION_PORTS[station]) for station in LAN_TABLET_STATIONS)
    with ExitStack() as resources:
        listeners = []
        for address, port in addresses:
            family = socket.AF_INET6 if ':' in address else socket.AF_INET
            try:
                listener = resources.enter_context(socket.create_server((address, port), family=family))
            except OSError as error:
                raise OSError(f'MES {address}:{port} adresini açamadı: {error}') from error
            listeners.append(listener)
        if tablet_ipv4:
            for station in LAN_TABLET_STATIONS:
                print(f'{station}: http://{tablet_ipv4.ip}:{STATION_PORTS[station]}/', flush=True)
        config = uvicorn.Config(StationListeners(app, tablet_ipv4), host=host, port=main_port, lifespan=lifespan,
                                log_level=log_level, proxy_headers=False)
        uvicorn.Server(config).run(sockets=listeners)
