"""One-thread MB2 transport with cancellable motion and validated IMU telemetry."""
import math
import re
import secrets
import threading
import time

class Cancelled(Exception):
    pass

class Robot:
    def __init__(self, port, token='change-this-token', cancel=None, active=None, serial_factory=None):
        if not re.fullmatch(r'COM[1-9][0-9]{0,2}', port, re.I):
            raise ValueError('Choose the outgoing Bluetooth COM port.')
        if not re.fullmatch(r'\S{1,64}', token):
            raise ValueError('Invalid robot protocol token.')
        if serial_factory is None:
            from serial import Serial
            serial_factory = Serial
        self.serial = serial_factory(port, 115200, timeout=.01, write_timeout=.1)
        self.serial.reset_input_buffer()
        self.token, self.session, self.seq = token, secrets.token_hex(8), 0
        self.buffer = b''
        self.turn_seconds_15=.20
        self.cancel = cancel or threading.Event()
        self.active = active or (lambda: True)

    def check(self):
        if self.cancel.is_set() or not self.active():
            raise Cancelled('Stopped')

    def exchange(self, mode, left=0., right=0., prefix='MB2', cancellable=True):
        if cancellable: self.check()
        self.seq += 1
        self.serial.write(f'MB2 {self.token} {self.session} {self.seq} {mode} {left:.4f} {right:.4f}\n'.encode('ascii'))
        expected = f'{prefix} {self.session} {self.seq} '
        deadline = time.monotonic() + .18
        while time.monotonic() < deadline:
            if cancellable: self.check()
            self.buffer += self.serial.read(256)
            if len(self.buffer) > 8192:
                raise RuntimeError('Invalid Bluetooth response stream.')
            while b'\n' in self.buffer:
                raw, self.buffer = self.buffer.split(b'\n', 1)
                line = raw.decode('ascii', errors='ignore').strip()
                if line.startswith(expected):
                    return line[len(expected):]
        raise RuntimeError('Robot did not acknowledge. Check power, outgoing COM port, and final firmware.')

    def packet(self, mode, left=0., right=0., cancellable=True):
        value = self.exchange(mode, left, right, cancellable=cancellable)
        if value != ('0' if mode == 'H' else '1'):
            raise RuntimeError('Robot refused movement: check raw firmware or 90-second run limit.')

    def stop(self):
        self.packet('H', cancellable=False)

    def status(self):
        fields = self.exchange('V', prefix='IMUV', cancellable=False).split()
        if len(fields) != 4 or fields[0] != '6' or fields[1] not in ('0', '1'):
            raise RuntimeError('Upload minibot_raw firmware v6 for the REDO servo positions.')
        yaw, remaining = float(fields[2]), int(fields[3])
        if not math.isfinite(yaw) or not 0 <= remaining <= 90000:
            raise RuntimeError('Invalid IMU status.')
        return dict(imu_ready=fields[1]=='1', heading=round(yaw, 1), remaining=remaining/1000)

    def heading(self):
        value = float(self.exchange('Q', prefix='IMUY'))
        if not math.isfinite(value): raise RuntimeError('Invalid heading.')
        return value

    def zero(self):
        self.stop()
        if self.exchange('Z', prefix='IMUZ') != '0':
            raise RuntimeError('Zero was not confirmed.')

    def new_run(self):
        self.stop()
        if self.exchange('R', prefix='IMUR') != '0':
            raise RuntimeError('New run was not confirmed.')

    def arm(self):
        self.check()
        self.session = secrets.token_hex(8)
        self.packet('A')

    def turn(self, degrees, maximum=1.0, seconds=None):
        if not math.isfinite(degrees) or not 1 <= abs(degrees) <= 180:
            raise ValueError('Turn angle must be 1-180 degrees.')
        # Deliberately timed: this is an estimate, not a measured turn angle.
        seconds=min(4.0, abs(degrees)/15.0 * self.turn_seconds_15) if seconds is None else seconds
        if not math.isfinite(seconds) or not .1<=seconds<=5:raise ValueError('Turn duration must be 0.1-5 seconds.')
        self.arm()
        deadline=time.monotonic()+seconds
        sign=1 if degrees>0 else -1
        try:
            while time.monotonic()<deadline:
                self.check()
                self.packet('D',-sign*maximum,sign*maximum)
                self.cancel.wait(.04)
        finally:self.stop()

    def drive_seconds(self, seconds, speed=1.0):
        if not math.isfinite(seconds) or not 0 < seconds <= 15 or not .10 <= abs(speed) <= 1.0:
            raise ValueError('Invalid drive duration/output.')
        self.arm()
        try:
            deadline = time.monotonic()+seconds
            while time.monotonic()<deadline:
                self.check()
                self.packet('D', speed, speed)
                self.cancel.wait(.04)
        finally:
            self.stop()

    def mechanism(self, kind):
        codes={'flip':1, 'front_home':2, 'tap':3, 'jitter':4, 'cover_score':5, 'cover_home':6}
        self.arm()
        try:
            self.packet('E', codes[kind]/100., 0.)
            deadline=time.monotonic()+.35
            while time.monotonic()<deadline:
                self.check()
                self.packet('D', 0., 0.)
                self.cancel.wait(.04)
        finally:
            self.stop()

    def forward_then_cover(self, speed):
        self.drive_seconds(1.,speed)
        # Stop/link failure during the drive must prevent the cover action.
        self.check()
        self.mechanism('cover_score')

    def redo_cover(self):
        self.arm()
        try:
            self.packet('E',.07,0.)
            deadline=time.monotonic()+1.
            while time.monotonic()<deadline:
                self.check();self.packet('D',0.,0.);self.cancel.wait(.04)
            self.check();self.packet('E',.05,0.)
        finally:self.stop()

    def close(self):
        try:
            self.stop()
        finally:
            self.serial.close()
