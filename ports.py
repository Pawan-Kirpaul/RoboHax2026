"""Bluetooth Classic SPP via a Windows paired outgoing COM port."""
import re


def windows_bluetooth_ports():
    """Label paired serial ports from Windows' device registry; no ports are opened."""
    try:import winreg
    except ImportError:return {}
    labels={};names={}
    def children(key):
        result=[];index=0
        while True:
            try:result.append(winreg.EnumKey(key,index));index+=1
            except OSError:return result
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Enum\BTHENUM') as root:
            keys=children(root)
            for name in keys:
                if not name.startswith('Dev_'):continue
                with winreg.OpenKey(root,name) as device:
                    for instance in children(device):
                        try:
                            with winreg.OpenKey(device,instance) as key:
                                names[name[4:].upper()]=winreg.QueryValueEx(key,'FriendlyName')[0]
                        except OSError:pass
            for name in keys:
                if not name.lower().startswith('{00001101-'):continue
                with winreg.OpenKey(root,name) as service:
                    for instance in children(service):
                        try:
                            with winreg.OpenKey(service,instance+r'\Device Parameters') as key:
                                port=winreg.QueryValueEx(key,'PortName')[0]
                            match=re.search(r'&([0-9A-Fa-f]{12})_',instance)
                            address=match.group(1).upper() if match else ''
                            outgoing=bool(address and address!='000000000000')
                            device_name=names.get(address,'Bluetooth device') if outgoing else 'Incoming Bluetooth port'
                            labels[port]=dict(description=f'{port} · {device_name} · {"outgoing" if outgoing else "incoming"}',recommended=outgoing and device_name=='MiniBot-Route')
                        except OSError:pass
    except OSError:pass
    return labels


class BluetoothLink:
    def __init__(self):
        self.port=None;self.buffer=b''

    def open(self,name):
        if not re.fullmatch(r'COM[1-9][0-9]{0,2}',name,re.I):
            raise ValueError('No valid Bluetooth port selected. Click Refresh COM ports, choose MiniBot-Route outgoing, then Apply settings.')
        try:import serial
        except ImportError as exc:
            raise ValueError('Bluetooth needs pyserial. Run install-dependencies.cmd first.') from exc
        self.close()
        self.port=serial.Serial(name,115200,timeout=0,write_timeout=0.1)
        self.port.reset_input_buffer();self.buffer=b''

    def send(self,message):
        if not self.port or not self.port.is_open:raise OSError('Bluetooth port is not connected')
        self.port.write(message.encode('ascii')+b'\n')

    def receive(self):
        if not self.port:return []
        self.buffer+=self.port.read(min(self.port.in_waiting,4096))
        if len(self.buffer)>8192:raise OSError('Invalid Bluetooth response stream')
        rows=self.buffer.split(b'\n');self.buffer=rows.pop()
        return [row.decode('ascii',errors='ignore').strip() for row in rows]

    def close(self):
        if self.port:self.port.close()
        self.port=None;self.buffer=b''

    @staticmethod
    def ports():
        try:
            from serial.tools.list_ports import comports
            labels=windows_bluetooth_ports()
            return [dict(port=p.device,**labels.get(p.device,dict(description=p.description,recommended=False))) for p in comports()]
        except ImportError:return []
