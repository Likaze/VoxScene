from pathlib import Path
import sys,os,json,subprocess
from faster_whisper import WhisperModel
import soundfile as sf
import numpy as np
base=Path(os.environ.get('VOXSCENE_DATA',Path(__file__).resolve().parent.parent/'Bandori')).resolve()
model=next((base.parent/'models/models--Systran--faster-whisper-large-v3/snapshots').glob('*/model.bin')).parent
w=WhisperModel(str(model),device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
ff,d,*files=sys.argv[1:]
items=[]
for i,file in enumerate(files):
 p=subprocess.run([ff,'-v','error','-i',file,'-t','60','-ar','16000','-ac','1','-f','s16le','-'],capture_output=True,creationflags=0x08000000)
 x=np.frombuffer(p.stdout,'<i2').astype('float32')/32768
 if len(x)<32000 or np.max(abs(x))<.001:continue
 segs,info=w.transcribe(x,beam_size=2,vad_filter=True,condition_on_previous_text=False,word_timestamps=True)
 words=[word for s in segs for word in s.words if word.word.strip()]
 if not words:continue
 start=max(0,words[0].start-.12)
 words=[a for a in words if a.end<=start+9.45]
 if not words:continue
 clip=x[int(start*16000):int((words[-1].end+.18)*16000)]
 if len(clip)<30000:continue
 clip=np.pad(clip,(0,max(0,52800-len(clip))))
 sf.write(Path(d)/f'{i}.wav',clip*.85/np.max(abs(clip)),16000)
 lang={'zh':'all_zh','ja':'all_ja','ko':'all_ko','en':'en','yue':'all_yue'}.get(info.language,'auto')
 items.append((i,''.join(a.word for a in words).strip(),lang))
print('@@samples'+json.dumps(items))
