"""Local MiniBot control window. One Bluetooth owner; preview is the default."""
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import webbrowser

from commands import parse, describe, Command
from robot_link import Robot, Cancelled

ROOT=Path(__file__).resolve().parent
DEFAULTS=dict(com_port='COM10',threshold=80,mic_device=None,turn_seconds_15=.20,wsl_distro='Ubuntu',
              wsl_python='/home/mkirpsudo/abr-env/bin/python',nudge_seconds=1.,
              drive_output=1.,turn_output=1.,reverse_flap=False)

def clean_settings(raw):
    data=dict(DEFAULTS)
    for name in data:
        if name in raw:data[name]=raw[name]
    import re
    if not re.fullmatch(r'COM[1-9][0-9]{0,2}',str(data['com_port']),re.I):raise ValueError('Choose an outgoing COM port.')
    data['com_port']=data['com_port'].upper()
    for key,low,high in [('threshold',20,10000),('turn_seconds_15',.05,2),('nudge_seconds',.1,2),('drive_output',.1,1.),('turn_output',.1,1.)]:
        value=float(data[key])
        if not low<=value<=high:raise ValueError(f'{key} must be between {low} and {high}.')
        data[key]=int(value) if key=='threshold' else value
    if data['mic_device'] is not None:data['mic_device']=int(data['mic_device'])
    if not isinstance(data['reverse_flap'],bool):raise ValueError('Invalid flap setting.')
    for key in ('wsl_distro','wsl_python'):
        if not isinstance(data[key],str) or not data[key] or len(data[key])>200 or '\n' in data[key]:
            raise ValueError('Invalid WSL setting.')
    return data

class App:
    def __init__(self,robot_factory=Robot,worker=True):
        self.lock=threading.RLock();self.cancel=threading.Event();self.quit=threading.Event()
        self.tasks=queue.Queue(maxsize=1);self.factory=robot_factory;self.robot=None
        self.nonce=secrets.token_urlsafe(24);self.last_ui=time.monotonic()
        self.live=False;self.busy=False;self.stop_needed=False;self.disconnect_needed=False
        self.connected=False;self.imu_ready=False;self.heading=None;self.remaining=90.
        self.message='Preview mode. Connect the robot when ready.';self.heard='';self.command=''
        self.voice_message='Microphone off';self.voice_process=None;self.voice_pid=None
        self.mic_capture=None;self.voice_generation=0;self.rms=0;self.last_finish=0.;self.log=[]
        try:self.settings=clean_settings(json.loads((ROOT/'settings.json').read_text()))
        except (OSError,ValueError,TypeError):self.settings=dict(DEFAULTS)
        self.thread=None
        if worker:
            self.thread=threading.Thread(target=self.work,daemon=True);self.thread.start()

    def note(self,message):
        with self.lock:
            self.message=message;self.log=(self.log+[message])[-12:]

    def state(self):
        with self.lock:
            return dict(application='MiniBotFinalControl',version='6.0',settings=self.settings,connected=self.connected,imu_ready=self.imu_ready,
                        heading=self.heading,remaining=self.remaining,live=self.live,busy=self.busy,
                        message=self.message,heard=self.heard,command=self.command,
                        voice=self.voice_message,rms=self.rms,log=self.log)

    def heartbeat(self):
        self.last_ui=time.monotonic()

    def allowed(self):
        return not self.quit.is_set() and (not self.live or time.monotonic()-self.last_ui<1.2)

    def schedule(self,action,value=None):
        with self.lock:
            if self.busy:raise ValueError('Robot is busy. Stop first; movement commands are not queued.')
            self.cancel.clear();self.busy=True
            self.tasks.put_nowait((action,value))

    def stop(self):
        with self.lock:
            self.cancel.set();self.stop_needed=True;self.live=False
            self.last_finish=time.time()
        self.note('Stop requested. Preview mode restored.')

    def submit(self,text,started=None):
        command=parse(text)
        with self.lock:
            self.heard=text
            if command is None:
                self.command=''
                self.note('Unrecognized phrase; ignored.');return
            self.command=describe(command)
            if command.kind=='stop':self.stop();return
            if command.kind in ('servo_up','servo_down'):
                up=command.kind=='servo_up'
                if self.settings['reverse_flap']:up=not up
                command=Command('cover_home' if up else 'cover_score')
            if not self.live:
                self.note('Preview: '+self.command);return
            if started is not None and started<=self.last_finish:
                self.note('Ignored speech recorded during the previous movement.');return
            if not self.connected or not self.imu_ready:raise ValueError('Connect the raw firmware first.')
            self.schedule('command',command)

    def configure(self,data):
        if self.connected or self.busy or self.voice_process:
            raise ValueError('Stop microphone and disconnect robot before changing settings.')
        self.settings=clean_settings(data)
        (ROOT/'settings.json').write_text(json.dumps(self.settings,indent=2))
        self.note('Settings saved.')

    def update_status(self):
        status=self.robot.status()
        with self.lock:
            self.imu_ready=status['imu_ready'];self.heading=None;self.remaining=status['remaining']
            if not self.imu_ready:self.live=False

    def work(self):
        last_status=0.
        while not self.quit.is_set():
            try:
                if self.stop_needed:
                    if self.robot:self.robot.stop()
                    self.stop_needed=False
                if self.disconnect_needed:
                    if self.robot:self.robot.close()
                    self.robot=None;self.connected=False;self.imu_ready=False;self.disconnect_needed=False
                    self.note('Disconnected.')
                try:action,value=self.tasks.get(timeout=.05)
                except queue.Empty:
                    if self.live and not self.allowed():self.stop()
                    if self.robot and time.monotonic()-last_status>1:
                        self.update_status();last_status=time.monotonic()
                    continue
                try:
                    if self.cancel.is_set():raise Cancelled()
                    if action=='connect':
                        self.robot=self.factory(self.settings['com_port'],cancel=self.cancel,active=self.allowed)
                        self.robot.turn_seconds_15=self.settings['turn_seconds_15']
                        self.robot.stop();self.update_status();self.connected=True
                        self.note('Connected. Raw control ready (no IMU).' if self.imu_ready else 'Raw firmware not ready; check upload.')
                    elif action=='zero':
                        self.robot.zero();self.update_status();self.note('Raw mode: no heading sensor; Zero is not needed.')
                    elif action=='new_run':
                        self.robot.new_run();self.update_status();self.note('New run ready. The first action starts the 90-second timer.')
                    elif action=='command':
                        if not self.live:raise Cancelled()
                        if value.kind=='turn':self.robot.turn(value.value,self.settings['turn_output'],seconds=value.duration)
                        elif value.kind=='forward_cover':self.robot.forward_then_cover(-self.settings['drive_output'])
                        elif value.kind=='redo':self.robot.redo_cover()
                        elif value.kind in ('forward','back'):
                            speed=self.settings['drive_output']*(-1 if value.kind=='forward' else 1)
                            self.robot.drive_seconds(value.duration if value.duration is not None else self.settings['nudge_seconds'],speed)
                        elif value.kind=='zero':self.robot.zero()
                        else:self.robot.mechanism(value.kind)
                        self.update_status();self.note('Done: '+self.command)
                finally:
                    with self.lock:self.busy=False;self.last_finish=time.time()
            except Cancelled:
                if self.robot:
                    try:self.robot.stop()
                    except Exception:pass
                with self.lock:self.live=False;self.busy=False;self.last_finish=time.time()
                self.note('Stopped. Enable live control to continue.')
            except Exception as exc:
                with self.lock:self.live=False;self.busy=False;self.connected=False;self.imu_ready=False;self.stop_needed=False
                if self.robot:
                    try:self.robot.close()
                    except Exception:pass
                    self.robot=None
                self.note(str(exc))
        if self.robot:
            try:self.robot.close()
            except Exception:pass

    def start_voice(self):
        if self.voice_process:raise ValueError('Microphone is already running.')
        if os.name!='nt':raise ValueError('Start this app on Windows; ABR itself runs in Ubuntu.')
        source=(ROOT/'voice_source.py').resolve()
        if not source.drive:raise ValueError('Extract the package to a local Windows drive first.')
        linux='/mnt/'+source.drive[0].lower()+'/'+source.as_posix()[3:]
        args=['wsl','-d',self.settings['wsl_distro'],'--',self.settings['wsl_python'],'-u',linux,
              '--threshold',str(self.settings['threshold']),'--stdin-pcm']
        self.voice_generation+=1;generation=self.voice_generation
        process=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 text=True,encoding='utf-8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.voice_process=process;self.voice_message='Starting ABR...'
        from windows_mic import WindowsMic
        try:
            self.mic_capture=WindowsMic(process.stdin,self.settings['mic_device'],on_error=lambda error:self.note('Microphone: '+error),on_level=lambda value:setattr(self,'rms',value))
            self.mic_capture.start();self.note('Microphone: '+self.mic_capture.name)
        except Exception:
            process.stdin.close();process.terminate();self.voice_process=None;raise
        def stderr():
            for line in process.stderr:
                if 'ERROR' in line or 'not found' in line:self.note(line.strip()[:300])
        def read():
            try:
                for line in process.stdout:
                    if generation!=self.voice_generation:break
                    try:event=json.loads(line)
                    except ValueError:continue
                    kind=event.get('event')
                    if kind=='starting':self.voice_pid=int(event['pid'])
                    elif kind=='level':self.rms=event.get('rms',0)
                    elif kind in ('ready','processing'):self.voice_message=event['message']
                    elif kind=='utterance':
                        text=event.get('text','')
                        if time.time()-event.get('captured',0)>3:
                            self.heard=text;self.note('Ignored delayed speech result.');continue
                        try:self.submit(text,event.get('started',0))
                        except ValueError as exc:self.note(str(exc))
                    elif kind=='error':self.voice_message=event['message'];self.stop();self.note('Microphone error: '+event['message'])
            finally:
                process.wait()
                if generation==self.voice_generation:
                    self.voice_process=None;self.voice_pid=None;self.voice_message='Microphone stopped';self.stop()
        threading.Thread(target=stderr,daemon=True).start();threading.Thread(target=read,daemon=True).start()

    def stop_voice(self):
        self.stop()
        process=self.voice_process
        if not process:return
        stopped_pid=self.voice_pid
        if self.mic_capture:self.mic_capture.close();self.mic_capture=None
        self.voice_generation+=1;self.voice_process=None;self.voice_message='Microphone off'
        try:process.stdin.close()
        except (OSError,ValueError):pass
        def cleanup():
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if stopped_pid:
                    try:subprocess.run(['wsl','-d',self.settings['wsl_distro'],'--','kill','-TERM',str(stopped_pid)],timeout=2,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    except (OSError,subprocess.TimeoutExpired):pass
                process.terminate()
        threading.Thread(target=cleanup,daemon=True).start()

    def close(self):
        self.stop_voice();self.cancel.set();self.quit.set()
        if self.thread:self.thread.join(timeout=2)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def reply(self,code,value,kind='application/json'):
        data=json.dumps(value).encode() if kind=='application/json' else value
        self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
        self.wfile.write(data)
    def local(self):
        return self.client_address[0]=='127.0.0.1' and self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def do_GET(self):
        if not self.local():return self.reply(403,{'error':'Local access only.'})
        if self.path=='/':
            page=(ROOT/'interface.html').read_text().replace('__TOKEN__',self.server.app.nonce)
            return self.reply(200,page.encode('utf-8'),'text/html; charset=utf-8')
        if self.path=='/api/state':return self.reply(200,self.server.app.state())
        if self.path=='/alignment.png':return self.reply(200,(ROOT/'alignment.png').read_bytes(),'image/png')
        if self.path=='/api/mics':
            from windows_mic import devices
            return self.reply(200,devices())
        if self.path=='/api/ports':
            from ports import BluetoothLink
            return self.reply(200,BluetoothLink.ports())
        self.reply(404,{'error':'Not found'})
    def do_POST(self):
        app=self.server.app
        origin=self.headers.get('Origin')
        if not self.local() or self.headers.get('X-Control-Key')!=app.nonce or (origin and origin!=f'http://127.0.0.1:{self.server.server_port}'):
            return self.reply(403,{'error':'Reload the local controller page.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=4096:raise ValueError('Invalid request size.')
            data=json.loads(self.rfile.read(length))
            if not isinstance(data,dict):raise ValueError('Invalid request.')
            action=self.path.removeprefix('/api/')
            if action=='heartbeat':app.heartbeat()
            elif action=='stop':app.stop()
            elif action=='settings':app.configure(data)
            elif action=='connect':
                if app.connected:raise ValueError('Already connected.')
                app.schedule('connect')
            elif action=='disconnect':app.stop();app.disconnect_needed=True
            elif action=='live':
                if not app.connected or not app.imu_ready or app.busy:raise ValueError('Connect raw firmware and stop first.')
                app.heartbeat();app.cancel.clear();app.live=True;app.note('LIVE: commands can move the robot.')
            elif action in ('zero','new_run'):
                if not app.connected:raise ValueError('Connect robot first.')
                if app.busy:raise ValueError('Stop movement first.')
                app.live=False;app.schedule(action)
            elif action=='command':app.submit(data.get('text',''))
            elif action=='voice_start':app.start_voice()
            elif action=='voice_stop':app.stop_voice()
            elif action=='sound':
                if os.name=='nt':os.startfile('ms-settings:sound')
            else:return self.reply(404,{'error':'Unknown action.'})
            self.reply(200,app.state())
        except (ValueError,TypeError,queue.Full,OSError) as exc:
            app.note(str(exc))
            self.reply(400,{'error':str(exc)})

def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8770);parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    # Reuse this exact local controller if START is clicked a second time.
    import urllib.request
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{args.port}/api/state',timeout=.5) as response:
            existing=json.load(response)
        if existing.get('application')=='MiniBotFinalControl' and existing.get('version')=='6.0':
            url=f'http://127.0.0.1:{args.port}/'
            print('Controller is already running:',url,flush=True)
            if not args.no_browser:webbrowser.open(url)
            return
    except (OSError,ValueError,AttributeError):pass
    app=App()
    try:server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    except OSError as exc:
        app.close()
        print(f'Could not open local control port {args.port}: {exc}\nClose the previous START window, then try again.',flush=True)
        raise SystemExit(1)
    server.daemon_threads=True;server.app=app
    url=f'http://127.0.0.1:{server.server_port}/'
    print('MiniBot control:',url,'\nKeep this console open. Ctrl+C stops the app.',flush=True)
    if not args.no_browser:webbrowser.open(url)
    try:server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:pass
    finally:app.close();server.server_close()

if __name__=='__main__':main()
