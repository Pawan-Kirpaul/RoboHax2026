"""Ubuntu-only ABR microphone worker. JSON lines on stdout; no robot access."""
import argparse
import array
from collections import deque
import json
import math
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time
import wave

def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields)), flush=True)

def transcribe(library, audio):
    from abr_sdk.asr import Asr
    transcript=bytearray()
    with Asr(library) as asr:
        for start in range(0,len(audio),3200):
            asr.push(audio[start:start+3200], on_chunk=lambda chunk:chunk.update(transcript))
        asr.wait_for_completion()
    return transcript.decode('utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--threshold',type=int,default=180)
    parser.add_argument('--device',default='pulse')
    parser.add_argument('--test-wav',type=Path)
    parser.add_argument('--stdin-pcm',action='store_true')
    parser.add_argument('--license-retried',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if not 20<=args.threshold<=10000:
        parser.error('Threshold must be 20-10000')
    stop=threading.Event()
    for name in (signal.SIGTERM,signal.SIGINT):signal.signal(name,lambda *_:stop.set())
    emit('starting',pid=os.getpid())
    from abr_sdk.core import Library
    library_path=Path.home()/'abr-packages/niagara-38m-live.en-linux-x86_64/libniagara_38m_live.so'
    emit('processing',message='Checking ABR license...')
    try:
        library=Library(library_path)
        # Loading a library alone does not validate the processor license.
        transcribe(library,bytes(3200))
    except Exception as exc:
        if not args.license_retried and ('ERR_LICENSE' in str(exc) or 'error code -13' in str(exc)):
            key_file=Path.home()/'abr-license.key'
            if not key_file.is_file():raise RuntimeError('ABR activation needs the saved private key file.') from None
            emit('processing',message='Refreshing saved ABR activation privately...')
            cli=Path(sys.executable).with_name('abr-sdk')
            result=subprocess.run([str(cli),'activate',str(library_path),'--key-file',str(key_file)],
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
            if result.returncode:raise RuntimeError('ABR activation failed. Check internet access and license/device allowance.') from None
            # A fresh process reloads the signed license; the key is never emitted.
            os.execv(sys.executable,[sys.executable,'-u',str(Path(__file__).resolve()),*sys.argv[1:],'--license-retried'])
        raise
    if args.test_wav:
        with wave.open(str(args.test_wav),'rb') as wav:
            if (wav.getframerate(),wav.getnchannels(),wav.getsampwidth())!=(16000,1,2):
                raise ValueError('Test WAV must be 16kHz mono 16-bit PCM')
            audio=wav.readframes(wav.getnframes())
        emit('utterance',text=transcribe(library,audio),started=time.time(),captured=time.time())
        return
    recorder=None if args.stdin_pcm else subprocess.Popen(['arecord','-D',args.device,'-f','S16_LE','-c','1',
                               '-r','16000','-t','raw','-q'],stdout=subprocess.PIPE)
    frames=queue.Queue(maxsize=20)
    def capture():
        while not stop.is_set():
            block=(sys.stdin.buffer if args.stdin_pcm else recorder.stdout).read(3200)
            if not block:break
            item=(time.time(),block)
            try:frames.put_nowait(item)
            except queue.Full:
                try:frames.get_nowait()
                except queue.Empty:pass
                try:frames.put_nowait(item)
                except queue.Full:pass
        stop.set()
    def control():
        for line in sys.stdin:
            if line.strip()=='stop':stop.set();return
        stop.set()
    if not args.stdin_pcm:threading.Thread(target=control,daemon=True).start()
    thread=threading.Thread(target=capture,daemon=True);thread.start()
    pre=deque(maxlen=3);audio=bytearray();quiet=0;began=0.;meter=0.;last_complete=0.
    emit('ready',message='Listening. Say one command, then pause.')
    try:
        while not stop.is_set():
            try:captured,block=frames.get(timeout=.3)
            except queue.Empty:continue
            if captured<=last_complete:continue
            samples=array.array('h',block)
            rms=math.sqrt(sum(s*s for s in samples)/max(1,len(samples)))
            if time.monotonic()-meter>.4:
                emit('level',rms=round(rms));meter=time.monotonic()
            if not audio:
                pre.append((captured,block))
                if rms<args.threshold:continue
                began=pre[0][0];audio.extend(b''.join(b for _,b in pre));pre.clear();quiet=0
            else:
                audio.extend(block);quiet=quiet+1 if rms<args.threshold else 0
            if quiet>=3 or len(audio)>=32000*5:
                emit('processing',message='Recognizing...')
                text=transcribe(library,audio)
                if not stop.is_set():emit('utterance',text=text,started=began,captured=captured)
                audio.clear();pre.clear();last_complete=time.time()
                emit('ready',message='Ready for next command.')
    finally:
        stop.set()
        if recorder:
            recorder.terminate()
            try:recorder.wait(timeout=2)
            except subprocess.TimeoutExpired:recorder.kill();recorder.wait()
            thread.join(timeout=1);recorder.stdout.close()
        emit('stopped')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        emit('error',message=str(exc));raise SystemExit(1)
