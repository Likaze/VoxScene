"""Install the local CPU backend. Run from Start.cmd on Windows."""
import os,sys,shutil,zipfile,subprocess
from pathlib import Path
import imageio_ffmpeg,nltk,yaml
from huggingface_hub import snapshot_download,hf_hub_download
root=Path(__file__).resolve().parent
base=Path(os.environ['VOXSCENE_DATA'])
engine=base/'engine'
rev='6d51ffceafbf240145619af4c92408a6e54b7924'
base.mkdir(exist_ok=True,parents=True)
if not (engine/'api_v2.py').exists():
    archive=base/'engine.zip'
    subprocess.run(['curl.exe','-fSL','--retry','3',f'https://codeload.github.com/RVC-Boss/GPT-SoVITS/zip/{rev}','-o',archive],check=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(base)
    (base/('GPT-SoVITS-'+rev)).rename(engine)
    archive.unlink()
g=engine/'GPT_SoVITS'
for name in ['chinese','chinese2','tone_sandhi','korean']:
    path=g/'text'/(name+'.py')
    s=path.read_text('utf8').replace('jieba_fast','jieba').replace('is_g2pw = True','is_g2pw = False')
    s=s.replace('    G2p = win_G2p','''    class LocalG2p(G2p):
        def check_mecab(self): pass
        def get_mecab(self):
            from mecab import MeCab
            return MeCab()
    G2p = LocalG2p''')
    path.write_text(s,'utf8')
for name in ['averaged_perceptron_tagger_eng','averaged_perceptron_tagger','cmudict']:
    nltk.download(name,download_dir=str(base/'nltk_data'),raise_on_error=True)
ff=engine/'runtime/ffmpeg.exe'
ff.parent.mkdir(exist_ok=True)
shutil.copyfile(imageio_ffmpeg.get_ffmpeg_exe(),ff)
pre=g/'pretrained_models'
snapshot_download('lj1995/GPT-SoVITS',local_dir=pre,allow_patterns=['chinese-hubert-base/*','chinese-roberta-wwm-ext-large/*','sv/pretrained_eres*'],max_workers=3)
models={'GPT_weights_v2Pro/base.ckpt':'gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt','SoVITS_weights_v2Pro/s2Gv2Pro.pth':'v2Pro/s2Gv2Pro.pth'}
for dest,remote in models.items():
    target=engine/dest
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(hf_hub_download('lj1995/GPT-SoVITS',remote),target)
cfg=g/'configs/tts_infer.yaml'
conf=yaml.safe_load(cfg.read_text('utf8')) if cfg.exists() else {}
conf['custom']=dict(device='cpu',is_half=False,version='v2Pro',bert_base_path='GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large',cnhuhbert_base_path='GPT_SoVITS/pretrained_models/chinese-hubert-base',t2s_weights_path=list(models)[0],vits_weights_path=list(models)[1])
cfg.write_text(yaml.safe_dump(conf),'utf8')
snapshot_download('Systran/faster-whisper-large-v3',local_dir=base.parent/'models/models--Systran--faster-whisper-large-v3/snapshots/local',allow_patterns=['*.json','model.bin','vocabulary*'])

