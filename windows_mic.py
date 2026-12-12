"""Capture a chosen Windows microphone directly and feed PCM to the WSL ASR worker."""
import threading
import sounddevice as sd
import numpy as np

def devices():
    return [dict(id=i,name=d['name'],host=sd.query_hostapis(d['hostapi'])['name'])
            for i,d in enumerate(sd.query_devices()) if d['max_input_channels']>0 and
            sd.query_hostapis(d['hostapi'])['name']=='Windows WASAPI']

class WindowsMic:
    def __init__(self,pipe,device=None,on_error=None,on_level=None):
        options=devices()
        if device is None:
            match=next((d for d in options if 'microphone array' in d['name'].lower()),None)
            if match is None:raise RuntimeError('Choose an input microphone in Settings.')
            device=match['id']
        self.device=int(device);self.name=sd.query_devices(self.device)['name']
        self.rate=int(sd.query_devices(self.device)['default_samplerate'])
        sd.check_input_settings(device=self.device,channels=1,dtype='int16',samplerate=self.rate)
        self.pipe=pipe;self.on_error=on_error;self.on_level=on_level;self.stop_event=threading.Event()
        self.frames=self.rate//10
        n=np.arange(63)-31;cutoff=min(.45,7200/self.rate)
        self.kernel=2*cutoff*np.sinc(2*cutoff*n)*np.hamming(63)
        self.kernel/=self.kernel.sum();self.tail=np.zeros(62)
        self.thread=threading.Thread(target=self.run,daemon=True)
    def start(self):self.thread.start()
    def run(self):
        try:
            with sd.RawInputStream(device=self.device,samplerate=self.rate,channels=1,dtype='int16',blocksize=self.frames) as stream:
                while not self.stop_event.is_set():
                    data,overflow=stream.read(self.frames)
                    samples=np.frombuffer(data,dtype='<i2').astype(float)
                    if self.on_level:self.on_level(round(float(np.sqrt(np.mean(samples*samples)))))
                    if self.rate!=16000:
                        joined=np.concatenate((self.tail,samples));self.tail=joined[-62:]
                        filtered=np.convolve(joined,self.kernel,mode='valid')
                        samples=np.interp(np.arange(1600)*self.rate/16000,np.arange(len(filtered)),filtered)
                    pcm=np.clip(samples,-32768,32767).astype('<i2').tobytes()
                    self.pipe.buffer.write(pcm);self.pipe.buffer.flush()
        except (BrokenPipeError,ValueError):pass
        except Exception as exc:
            if not self.stop_event.is_set() and self.on_error:self.on_error(str(exc))
        finally:
            try:self.pipe.close()
            except (OSError,ValueError):pass
    def close(self):
        self.stop_event.set();self.thread.join(timeout=1)
