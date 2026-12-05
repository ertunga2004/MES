"""Protocol 4 test double with logical two-button input and no hardware transport."""

from collections import deque
from datetime import datetime, timezone
import json


class FakeGiyotinNano:
    session = 'isolated-giyotin-nano'

    def __init__(self, runtime):
        self.runtime = runtime
        self.commands = deque()
        self.online = True
        self.ready = True
        self.buttons = (False, False)
        self.permit = None
        self.cycle = None
        self.pending_event = None

    def enqueue(self, command):
        self.commands.append(command.copy())

    def emit(self, topic, **payload):
        self.runtime.handle(topic, json.dumps({'session_id': self.session, **payload}),
                            datetime.now(timezone.utc).isoformat())

    def refresh(self):
        if not self.online:
            return
        self.emit('heartbeat', protocol=4)
        self.emit('bridge_status', wifi_connected=True, mqtt_connected=True, nano_connected=True, dropped_publish=0)
        for _ in range(len(self.commands)):
            command = self.commands.popleft()
            if command.get('action') == 'PERMIT':
                number, enable = command['permit_id'], command['permit']
                self.permit = number if enable else None
                self.emit('logs', event='NANO_ACK', nano_line=f'ACK|PERMIT|permit_id={number}|permit={enable}')
            elif self.pending_event and command.get('event_ack_id') == self.event_id(self.pending_event):
                self.pending_event = None
        if self.cycle is not None:
            state = 'CYCLE_RUNNING'
        elif self.pending_event is not None:
            state = 'EVENT_PENDING'
        elif not self.ready:
            state = 'CONFIG_REQUIRED'
        elif self.permit is None:
            state = 'PERMIT_REQUIRED'
        else:
            state = 'WAIT_RELEASE' if any(self.buttons) else 'READY'
        self.emit('status', nano_ready=self.ready, nano_state=state, cycle_busy=self.cycle is not None,
                  permit_active=self.permit is not None, event_pending=self.pending_event is not None,
                  d2_pressed=self.buttons[0], d3_pressed=self.buttons[1])

    def set_buttons(self, d2, d3):
        released = not any(self.buttons)
        self.buttons = (d2, d3)
        if self.online and self.ready and released and all(self.buttons) and self.permit is not None:
            if self.cycle is None and self.pending_event is None:
                self.cycle, self.permit = self.permit, None
                self.emit('logs', event='CUT_START', permit_id=self.cycle, event_id=self.event_id(self.cycle))
        self.refresh()

    def complete(self):
        if self.online and self.cycle is not None:
            number, self.cycle = self.cycle, None
            self.pending_event = number
            self.emit('logs', event='CUT_DONE', permit_id=number, event_id=self.event_id(number))
            self.refresh()

    def set_online(self, online):
        if self.online and not online:
            self.commands.clear()
            self.permit = None
            self.runtime.disconnect()
        self.online = online
        self.refresh()

    def event_id(self, number):
        return f'{self.session}:{number}'
