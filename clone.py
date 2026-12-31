from core import *
import uuid
styles={'自然':('自然','neutral','普通'),'开心':('开心','happy','高兴','笑','喜悦'),'难过':('难过','sad','哭','悲伤'),'生气':('生气','angry','愤怒'),'温柔':('温柔','soft'),'惊讶':('惊讶','surprise')}
def clone(name,files,note):
    directory=root/'characters'/uuid.uuid4().hex
    directory.mkdir(parents=True)
    note('正在挑选清晰的人声，识别录音里的原话…')
    p=command(asr,'-X','utf8',root/'samples.py',ff,directory,*files)
    if p.returncode:
        print(p.stderr.decode('utf8','replace')[-1400:])
        raise ValueError('识别失败，请检查识别模型和录音。')
    items=json.loads(p.stdout.decode('utf8').split('@@samples')[-1])
    refs={}
    for i,text,lang in items:
        stem=Path(files[i]).stem.lower()
        label=next((k for k,v in styles.items() if any(s in stem for s in v)),None)
        if label is None:label=feeling(text) if len(files)>1 else '自然'
        if label in refs:label+=' '+str(i+1)
        refs[label]=dict(ref_audio_path=str(directory/f'{i}.wav'),prompt_lang=lang,prompt_text=text)
    if not refs:raise ValueError('没找到清楚的人声。请用 3 至 10 秒的单人录音再试。')
    default=refs.get('自然',next(iter(refs.values())))
    settings=dict(gpt_model=r'GPT_weights_v2Pro\base.ckpt',sovits_model=r'SoVITS_weights_v2Pro\s2Gv2Pro.pth',text_lang='all_zh',text_split_method='cut5',top_k=10,top_p=.8,temperature=.7,fragment_interval=.25,batch_size=1,parallel_infer=True,speed_factor=1.,seed=-1,repetition_penalty=1.35,split_bucket=False,batch_threshold=.75,aux_ref_audio_paths=[],no_prompt=False,use_cuda_graph=False,use_flash_attention=False)
    presets={name+' · '+k:dict(settings,**ref) for k,ref in refs.items()}
    presets['自动语气 · '+name]=dict(settings,**default,expressions=refs)
    return presets,len(items)

