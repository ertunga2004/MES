"""Run the main MES and the station ports with one application lifecycle."""

from contextlib import ExitStack
import os
import socket

import uvicorn
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from .station_access import DIRECT_STATION, PORT_STATIONS, STATION_PORTS


class StationListeners:
    def __init__(self, app):
        self.app = app
        self.main = ProxyHeadersMiddleware(app, trusted_hosts=os.environ.get('FORWARDED_ALLOW_IPS', '127.0.0.1'))

    async def __call__(self, scope, receive, send):
        server = scope.get('server')
        if server and server[1] in PORT_STATIONS:
            # Preserve the direct socket peer on the tablet ports.
            return await self.app({**scope, DIRECT_STATION: True}, receive, send)
        return await self.main(scope, receive, send)


def run_station_ports(app, host: str, main_port: int, *, lifespan: str = 'auto', log_level: str = 'info'):
    if main_port in STATION_PORTS.values():
        raise ValueError('MES ana paneli istasyon portlarından ayrı olmalı.')
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    with ExitStack() as resources:
        listeners = []
        for port in (main_port, *STATION_PORTS.values()):
            try:
                listener = resources.enter_context(socket.create_server((host, port), family=family))
            except OSError as error:
                raise OSError(f'MES {host}:{port} adresini açamadı: {error}') from error
            listeners.append(listener)
        config = uvicorn.Config(StationListeners(app), host=host, port=main_port, lifespan=lifespan,
                                log_level=log_level, proxy_headers=False)
        uvicorn.Server(config).run(sockets=listeners)
