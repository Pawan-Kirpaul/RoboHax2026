"""Hardware-free regression tests for parsing, transport, cancellation and web API."""
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from commands import Command, NUMBERS, parse
from robot_link import Robot, Cancelled
from control_app import App, Handler, clean_settings

class FakeSerial:
    def __init__(self,*args,**kwargs):
        self.pending=b'';self.writes=[];self.yaw=0.;self.direction=0;self.closed=False
        self.drop=False;self.wrong=False;self.ready=True;self.remaining=90000
    def reset_input_buffer(self):self.pending=b''
    def write(self,raw):
        p=raw.decode().split();self.writes.append(p)
        sid,seq,mode=p[2:5];left,right=map(float,p[5:7])
        if self.drop:return
        if mode=='V':reply=f'IMUV {sid} {seq} 6 {int(self.ready)} {self.yaw} {self.remaining}'
        elif mode=='Q':
            self.yaw+=self.direction*(2 if not self.wrong else -2)
            reply=f'IMUY {sid} {seq} {self.yaw}'
        elif mode=='Z':self.yaw=0;reply=f'IMUZ {sid} {seq} 0'
        elif mode=='R':self.remaining=90000;reply=f'IMUR {sid} {seq} 0'
        else:
            if mode=='D':self.direction=1 if left<right else -1 if left>right else 0
            if mode=='H':self.direction=0
            reply=f'MB2 {sid} {seq} {0 if mode=="H" else 1}'
        self.pending+=(reply+'\n').encode()
    def read(self,count):
        # Partial packets exercise persistent buffering across reads.
        result=self.pending[:7];self.pending=self.pending[7:];time.sleep(.0001);return result
    def close(self):self.closed=True

class Commands(unittest.TestCase):
    def test_redo_phrase(self):
        self.assertEqual(parse('redo'),Command('redo'))

    def test_up_combo_preserves_servo_up(self):
        self.assertEqual(parse('up'),Command('forward_cover'))
        self.assertEqual(parse('robot up'),Command('forward_cover'))
        self.assertEqual(parse('U'),Command('servo_up'))
        self.assertEqual(parse('servo up'),Command('servo_up'))
    def test_letters(self):
        for phrase,expected in [('F',Command('forward')),('B',Command('back')),('L1 degree 85',Command('turn',85,1.)),('R1 degree 30',Command('turn',-30,1.)),('U',Command('servo_up')),('D',Command('servo_down')),('S',Command('stop'))]:self.assertEqual(parse(phrase),expected)
        self.assertEqual(parse('F1'),Command('forward',duration=.5));self.assertEqual(parse('F2'),Command('forward',duration=1.));self.assertEqual(parse('B1'),Command('back',duration=.5));self.assertIsNone(parse('F30'))

    def test_plain_aliases(self):
        for phrase in ['left','left side','side left','robot turn left','please bot left']:
            self.assertEqual(parse(phrase),Command('turn',15,1.))
        self.assertEqual(parse('servo up'),Command('servo_up'))
        self.assertEqual(parse('servo down'),Command('servo_down'))
        self.assertEqual(parse('front'),Command('forward'))
        self.assertIsNone(parse('straight left'))
    def test_all_angles_and_word_forms(self):
        for n in range(1,181):
            self.assertEqual(parse(f'left {n}'),Command('turn',n))
            self.assertEqual(parse(f'right {n} degrees'),Command('turn',-n))
        for words,n in NUMBERS.items():self.assertEqual(parse('robot left '+words),Command('turn',n))
        self.assertEqual(parse('left twenty-five.'),Command('turn',25))
    def test_ambiguous_commands_rejected(self):
        for phrase in ['left -10','right 0','left 181','left 10.5','do not go forward',
                       'left then right','forward and flip','start','go','left ten or twenty']:
            self.assertIsNone(parse(phrase),phrase)

class Transport(unittest.TestCase):
    def setUp(self):self.robot=Robot('COM10',serial_factory=FakeSerial)
    def tearDown(self):self.robot.serial.drop=False;self.robot.close()
    def test_status_and_zero(self):
        self.assertTrue(self.robot.status()['imu_ready']);self.robot.zero();self.assertEqual(self.robot.heading(),0)
    def test_timed_turns_without_imu_queries(self):
        self.robot.turn_seconds_15=.1
        self.robot.turn(15);self.robot.turn(-15)
        writes=self.robot.serial.writes
        self.assertFalse(any(p[4]=='Q' for p in writes))
        self.assertTrue(any(p[4]=='D' and float(p[5])<0<float(p[6]) for p in writes))
        self.assertTrue(any(p[4]=='D' and float(p[6])<0<float(p[5]) for p in writes))
        self.assertEqual(writes[-1][4],'H')
    def test_redo_servo_order_and_no_drive(self):
        self.robot.redo_cover()
        writes=self.robot.serial.writes
        positions=[float(p[5]) for p in writes if p[4]=='E']
        self.assertEqual(positions,[.07,.05])
        self.assertTrue(all(float(p[5])==0 and float(p[6])==0 for p in writes if p[4]=='D'))
        self.assertEqual(writes[-1][4],'H')
    def test_redo_cancel_prevents_return(self):
        original=self.robot.serial.write
        def send(raw):
            original(raw)
            if raw.decode().split()[4]=='D':self.robot.cancel.set()
        self.robot.serial.write=send
        with self.assertRaises(Cancelled):self.robot.redo_cover()
        self.assertEqual([float(p[5]) for p in self.robot.serial.writes if p[4]=='E'],[.07])
    def test_nudge_and_mechanism_stop(self):
        self.robot.drive_seconds(.05)
        self.robot.mechanism('cover_score')
        self.assertTrue(any(p[4]=='E' and abs(float(p[5])-.05)<.001 for p in self.robot.serial.writes))
        self.assertEqual(self.robot.serial.writes[-1][4],'H')
    def test_cancel_interrupts_active_turn(self):
        error=[]
        self.robot.serial.direction=0
        original=self.robot.serial.write
        def send(raw):
            original(raw)
            if raw.decode().split()[4]=='D':self.robot.cancel.set()
        self.robot.serial.write=send
        with self.assertRaises(Cancelled):self.robot.turn(90)
        self.assertEqual(self.robot.serial.writes[-1][4],'H')
    def test_missing_ack_rejected(self):
        self.robot.serial.drop=True
        with self.assertRaisesRegex(RuntimeError,'acknowledge'):self.robot.status()
    def test_limits(self):
        for angle in [0,181,float('nan')]:
            with self.assertRaises(ValueError):self.robot.turn(angle)
        with self.assertRaises(ValueError):self.robot.drive_seconds(16)

class Controller(unittest.TestCase):
    def setUp(self):self.app=App(worker=False)
    def tearDown(self):self.app.close()
    def test_preview_never_schedules_motion(self):
        self.app.submit('left 90');self.assertTrue(self.app.tasks.empty());self.assertIn('Preview',self.app.message)
    def test_busy_not_queued(self):
        self.app.live=True;self.app.connected=True;self.app.imu_ready=True;self.app.busy=True
        with self.assertRaises(ValueError):self.app.submit('forward')
        self.assertTrue(self.app.tasks.empty())
    def test_stop_cancels_and_disables_live(self):
        self.app.live=True;self.app.submit('stop')
        self.assertTrue(self.app.cancel.is_set());self.assertFalse(self.app.live)
    def test_old_speech_is_not_replayed(self):
        self.app.live=True;self.app.connected=True;self.app.imu_ready=True;self.app.last_finish=time.time()
        self.app.submit('forward',time.time()-1);self.assertTrue(self.app.tasks.empty())
    def test_flap_mapping(self):
        self.app.live=True;self.app.connected=True;self.app.imu_ready=True
        self.app.submit('servo down');self.assertEqual(self.app.tasks.get()[1],Command('cover_score'))
        self.app.busy=False;self.app.settings['reverse_flap']=True
        self.app.submit('servo down');self.assertEqual(self.app.tasks.get()[1],Command('cover_home'))
    def test_settings_limits(self):
        with self.assertRaises(ValueError):clean_settings({'drive_output':1.1})
        with self.assertRaises(ValueError):clean_settings({'com_port':'not-a-port'})

class Web(unittest.TestCase):
    def setUp(self):
        self.app=App(worker=False);self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.app=self.app
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'
    def tearDown(self):self.server.shutdown();self.server.server_close();self.app.close()
    def test_interface_and_preview(self):
        page=urllib.request.urlopen(self.url).read().decode();self.assertIn('RAW MODE',page);self.assertIn('servo down',page)
        data=json.dumps({'text':'left 10'}).encode()
        req=urllib.request.Request(self.url+'/api/command',data,{'Content-Type':'application/json','X-Control-Key':self.app.nonce})
        result=json.load(urllib.request.urlopen(req));self.assertFalse(result['live']);self.assertIn('10',result['command'])
    def test_unauthorized_and_cross_origin_post_rejected(self):
        for headers in [{},{'X-Control-Key':self.app.nonce,'Origin':'https://example.com'}]:
            req=urllib.request.Request(self.url+'/api/live',b'{}',headers)
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
            self.assertEqual(error.exception.code,403);error.exception.close()

if __name__=='__main__':unittest.main()
