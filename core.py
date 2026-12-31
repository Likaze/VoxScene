import sys, os, time, json, shutil, subprocess, threading, tempfile, io, re, html
from pathlib import Path

frozen = getattr(sys, "frozen", False)
root = Path(sys.executable if frozen else __file__).resolve().parent
if frozen:
    import ctypes

    ctypes.windll.kernel32.SetDllDirectoryW(None)
base = Path(os.environ.get("VOXSCENE_DATA", root.parent / "Bandori")).resolve()
engine = base / "engine"

import numpy as np, soundfile as sf, requests

ff = next(
    (base.parent / "data/media_tools").glob("ffbin-*/win32/ffmpeg.exe"),
    engine / "runtime/ffmpeg.exe",
)
asr = base.parent / "project/.venv/Scripts/python.exe"
out = base / "成品音频"
out.mkdir(exist_ok=True)
python = base / "env/Scripts/python.exe"


class Engine:
    def __init__(self):
        self.proc = None
        self.net = requests.Session()
        self.net.trust_env = False
        self.log = root / "engine.log"

    def check(self):
        try:
            return (
                "/tts"
                in self.net.get(self.url + "/openapi.json", timeout=1).json()["paths"]
            )
        except Exception:
            return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(8)
        self.proc = None

    def start(self, exe, url, note, cancel):
        self.url = url.rstrip("/")
        if self.check():
            return "配音服务已连接"
        if not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d{2,5}", self.url):
            raise ValueError("没有连上指定的服务。自动启动请用本机地址。")
        if self.proc and self.proc.poll() is None:
            raise ValueError("请先停止原来的服务。")
        note("正在准备角色声音，第一次需要稍等…")
        cfg = root / "local.yaml"
        shutil.copyfile(engine / "GPT_SoVITS/configs/tts_infer.yaml", cfg)
        env = dict(
            os.environ,
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            PYTHONUTF8="1",
            PYTHONIOENCODING="utf8",
            NLTK_DATA=str(base / "nltk_data"),
            PATH=str(engine / "runtime") + os.pathsep + os.environ["PATH"],
            OMP_NUM_THREADS="6",
            MKL_NUM_THREADS="6",
        )
        with self.log.open("w", encoding="utf8") as f:
            self.proc = subprocess.Popen(
                [
                    exe,
                    "-u",
                    "api_v2.py",
                    "-a",
                    "127.0.0.1",
                    "-p",
                    self.url.split(":")[-1],
                    "-c",
                    str(cfg),
                ],
                cwd=engine,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=f,
                creationflags=0x08000000,
            )
        for i in range(360):
            if cancel.is_set():
                self.stop()
                raise ValueError("已停止准备。")
            if self.proc.poll() != None:
                break
            if self.check():
                return "配音服务已启动"
            time.sleep(0.5)
        self.stop()
        raise ValueError("启动失败，请看本页底部的运行记录。")

    def load(self, p):
        for key in ("gpt", "sovits"):
            path = p[key + "_model"]
            if not path:
                raise ValueError("请先选好两份声音模型。")
            r = self.net.get(
                self.url + "/set_" + key + "_weights",
                params=dict(weights_path=path),
                timeout=(5, 180),
            )
            if not r.ok:
                raise ValueError(
                    "无法加载 " + Path(path).name + "，请检查两份模型是否匹配。"
                )

    def say(self, p, line):
        if p.get("expressions"):
            params = p.copy()
            refs = params.pop("expressions")
            chunks = []
            for sentence in re.findall(r"[^。！？!?]+[。！？!?]*", line):
                if not re.search(r"\w", sentence):
                    continue
                tone = feeling(sentence)
                ratio = {
                    "开心": 1.08,
                    "难过": 0.89,
                    "温柔": 0.94,
                    "生气": 1.09,
                    "惊讶": 1.04,
                }.get(tone, 1.0)
                args = dict(params)
                if tone in refs and tone != "自然":
                    args.update(refs[tone])
                args["speed_factor"] = max(
                    0.5, min(2.0, params["speed_factor"] * ratio)
                )
                args["fragment_interval"] = params["fragment_interval"] / ratio
                chunks.append(self.say(args, sentence))
            if not chunks:
                raise ValueError("请填写台词。")
            return np.concatenate(chunks)
        req = dict(p, text=line, streaming_mode=False, media_type="wav")
        if req.get("no_prompt"):
            req["prompt_text"] = ""
        r = self.net.post(self.url + "/tts", json=req, timeout=(5, 900))
        if not r.ok:
            raise ValueError("这句没有读出来，请检查样音、语言和台词。" + r.text[:110])
        y, sr = sf.read(io.BytesIO(r.content), dtype="int16")
        if sr != 32000:
            y = convert(r.content)
        if not np.any(y):
            raise ValueError("这句没有生成声音，请换一句或检查样音。")
        return y


def convert(data):
    p = command(
        ff,
        "-v",
        "error",
        "-i",
        "-",
        "-ar",
        "32000",
        "-ac",
        "1",
        "-f",
        "s16le",
        "-",
        data=data,
    )
    if p.returncode or not p.stdout:
        raise ValueError("无法读取这份音频。")
    return np.frombuffer(p.stdout, "<i2").copy()


def command(*args, data=None):
    return subprocess.run(
        [str(x) for x in args],
        input=data,
        capture_output=True,
        creationflags=0x08000000,
    )


def extract(path, report):
    path = Path(path)
    report("正在找视频里的字幕…")
    side = path.with_suffix(".srt")
    if side.is_file():
        b = side.read_bytes()
        try:
            raw = b.decode("utf-8-sig")
        except UnicodeError:
            raw = b.decode("gb18030", errors="replace")
    else:
        raw = command(
            ff, "-v", "error", "-i", path, "-map", "0:s:0", "-f", "srt", "-"
        ).stdout.decode("utf8", "replace")

    def sec(t):
        h, m, s = t.replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    rows = []
    for chunk in re.split(r"\n\s*\n", raw.replace("\r", "")):
        m = re.search(
            r"(\d+:\d+:\d+[.,]\d+) --> (\d+:\d+:\d+[.,]\d+).*\n([\s\S]+)", chunk
        )
        if m:
            line = (
                html.unescape(re.sub(r"<[^>]+>|\{\\[^}]+\}", "", m[3]))
                .strip()
                .replace("\n", " ")
            )
            if line:
                rows.append([sec(m[1]), sec(m[2]), line])
    if rows:
        return rows
    if path.suffix.lower() == ".srt":
        raise ValueError("没找到字幕时间，请检查 SRT 文件。")
    report("没找到文字字幕，正在听视频里的人说话。长视频要多等一会儿…")
    p = command(asr, "-X", "utf8", root / "listen.py", "listen", path)
    if p.returncode:
        print(p.stderr.decode("utf8", "replace")[-1600:])
        raise ValueError("没能听清视频。请检查有没有声音，或直接导入字幕文件。")
    rows = json.loads(p.stdout.decode("utf8").split("@@RESULT@@")[-1])
    if not rows:
        raise ValueError("没听到对白，可以直接输入台词，或者导入字幕。")
    return rows


def stamp(x):
    n = round(x * 1000)
    return f"{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}"


def save(sound, path):
    path = Path(path)
    if path.exists():
        raise ValueError("文件已经存在，请换个名字。")
    if path.suffix.lower() == ".wav":
        sf.write(path, sound, 32000)
    else:
        p = command(
            ff,
            "-v",
            "error",
            "-n",
            "-f",
            "s16le",
            "-ar",
            "32000",
            "-ac",
            "1",
            "-i",
            "-",
            path,
            data=sound.astype("<i2").tobytes(),
        )
        if p.returncode:
            raise ValueError("导出失败，请检查文件格式和保存位置。")


def render(client, preset, role, folder, fmt, rows, video, report, cancel):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / (
        role.replace(".", "_")
        + time.strftime("-%Y%m%d-%H%M%S")
        + "-"
        + str(time.time_ns() % 1000000)
    )
    wav = dest.with_suffix(".wav")
    subs = []
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        temp = Path(tmp) / "dub.wav"
        with sf.SoundFile(temp, "w", 32000, 1, "PCM_16") as f:
            for j, (a, b, line) in enumerate(rows):
                report(f"正在配音，第 {j+1} / {len(rows)} 段…")
                if not re.search(r"\w", line):
                    continue

                if cancel.is_set():
                    raise ValueError("已停止配音。")
                sr = 32000
                y = client.say(preset, line)
                if cancel.is_set():
                    raise ValueError("已停止配音。")
                if a is not None:
                    start = int(a * sr)
                    end = int(b * sr)
                    if j + 1 < len(rows):
                        end = min(end, int(rows[j + 1][0] * sr))
                    if start > f.tell():
                        f.seek(start)
                    span = max(1, end - f.tell())
                    if len(y) > span:
                        ratio = len(y) / span
                        if ratio > 3.5:
                            raise ValueError(
                                f"第 {j+1} 段时间太短，请缩短台词或合并字幕。"
                            )
                        p = command(
                            ff,
                            "-v",
                            "error",
                            "-f",
                            "s16le",
                            "-ar",
                            "32000",
                            "-ac",
                            "1",
                            "-i",
                            "-",
                            "-af",
                            f"atempo={ratio**.5},atempo={ratio**.5},apad=pad_dur=0.1",
                            "-f",
                            "s16le",
                            "-",
                            data=y.astype("<i2").tobytes(),
                        )
                        if p.returncode or not p.stdout:
                            raise ValueError("调整台词速度时出错。")
                        y = np.frombuffer(p.stdout, "<i2")[:span]
                    subs.append(f"{len(subs)+1}\n{stamp(a)} --> {stamp(b)}\n{line}\n\n")
                f.write(y)
            if not f.tell():
                raise ValueError("请至少输入一句台词。")
        temp.rename(wav)
    if subs:
        dest.with_suffix(".srt").write_text("".join(subs), "utf-8-sig")
    msg = "配音已保存，可以试听了。"
    if video:
        report("正在把新声音放进视频…")
        mp4 = dest.with_suffix(".mp4")
        p = command(
            ff,
            "-v",
            "error",
            "-i",
            video,
            "-i",
            wav,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-af",
            "apad",
            "-shortest",
            "-movflags",
            "+faststart",
            mp4,
        )
        if p.returncode:
            mp4.unlink(missing_ok=True)
            msg = "声音已保存。视频格式不兼容，请把音频导入剪映。"
        else:
            msg = "配音、字幕和新视频都已保存。"

    if fmt != "wav":
        target = dest.with_suffix("." + fmt)
        p = command(ff, "-v", "error", "-n", "-i", wav, target)
        if p.returncode:
            msg += " 格式转换失败，已保留 WAV。"
        else:
            msg += " 另存了 " + fmt.upper() + "。"
    return str(wav), msg


def parts(file, limit):
    b = Path(file).read_bytes()
    try:
        t = b.decode("utf-8-sig")
    except UnicodeError:
        t = b.decode("gb18030")
    lines = []
    for line in t.splitlines():
        line = line.strip()
        while line:
            i = limit
            if len(line) > limit:
                matches = list(re.finditer("[。！？；，,.!? ]", line[:limit]))
                if matches:
                    i = matches[-1].end()
            lines.append([None, None, line[:i]])
            line = line[i:].strip()
    return lines


def feeling(text):
    for kind, pattern in [
        ("难过", "伤心|难过|眼泪|再见|对不起|悲伤|失望|泣|悲し|sorry|sad"),
        ("生气", "讨厌|够了|生气|可恶|闭嘴|滚开|嫌い|angry"),
        ("开心", "开心|太好|喜欢|哈哈|谢谢|嬉し|楽しい|happy|great"),
        ("惊讶", "[?!？！]|居然|竟然"),
        ("温柔", "晚安|别怕|没事|放心"),
    ]:
        if re.search(pattern, text, re.I):
            return kind
    return "自然"


def paths(obj, encode=False):
    if isinstance(obj, dict):
        return {k: paths(v, encode) for k, v in obj.items()}
    if isinstance(obj, list):
        return [paths(v, encode) for v in obj]
    if isinstance(obj, str):
        for token, folder in [("@app/", root), ("@data/", base)]:
            if encode and obj.startswith(str(folder) + os.sep):
                return token + Path(obj).relative_to(folder).as_posix()
            if not encode and obj.startswith(token):
                return str(folder / obj[len(token) :])
    return obj
