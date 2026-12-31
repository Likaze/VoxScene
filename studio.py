from core import *
from clone import clone
import traceback, winsound

sys.stdout = sys.stderr = open(root / "studio.log", "a", encoding="utf8", buffering=1)
from PyQt5.QtCore import *
from PyQt5.QtGui import *
from PyQt5.QtWidgets import *

langs = dict(
    普通话="all_zh",
    日语="all_ja",
    英语="en",
    粤语="all_yue",
    韩语="all_ko",
    中英混读="zh",
    日英混读="ja",
    粤英混读="yue",
    韩英混读="ko",
    自动识别="auto",
    自动识别含粤语="auto_yue",
)


def row(layout):
    h = QHBoxLayout()
    h.setSpacing(8)
    layout.addLayout(h)
    return h


def label(h, s, kind="tip"):
    a = QLabel(s)
    a.setObjectName(kind)
    h.addWidget(a)
    return a


def btn(h, s, fn, kind=""):
    a = QPushButton(s)
    a.clicked.connect(lambda: fn())
    a.setCursor(Qt.PointingHandCursor)
    a.setObjectName(kind)
    h.addWidget(a)
    return a


def box(h, items=(), stretch=1):
    a = QComboBox()
    a.addItems(list(items))
    a.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    a.setMinimumWidth(65)
    h.addWidget(a, stretch)
    return a


def line(h, s=""):
    a = QLineEdit(s)
    h.addWidget(a, 1)
    return a


def number(h, min_, max_, val, step=1):
    a = QSpinBox() if step == 1 else QDoubleSpinBox()
    a.setButtonSymbols(QAbstractSpinBox.PlusMinus)
    a.setRange(min_, max_)
    a.setSingleStep(step)
    a.setValue(val)
    h.addWidget(a)
    return a


def field(h, s, w=1):
    v = QVBoxLayout()
    h.addLayout(v, w)
    label(v, s)
    return v


class Task(QThread):
    done = pyqtSignal(object)
    note = pyqtSignal(str)
    error = pyqtSignal(str)

    def run(self):
        try:
            self.done.emit(self.job(self.note.emit))
        except Exception as e:
            traceback.print_exc()
            self.error.emit(
                str(e)[:180]
                if isinstance(e, ValueError)
                else "没有完成，请看页面底部的运行记录。"
            )


class Wave(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setFixedHeight(94)
        self.setCursor(Qt.IBeamCursor)
        self.undo = []
        self.redo = []
        self.data = np.empty(0, "<i2")
        self.a = self.b = self.cursor = 0

    def reset(self, data, new=False):
        self.owner.stop()
        if new:
            self.undo.clear()
            self.redo.clear()
        self.data = data
        self.a = self.b = self.cursor = 0
        self.update()
        self.owner.duration.setText(f"{len(data)/32000:.2f} 秒")

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#f2f5fb"))
        n = len(self.data)
        w = self.width()
        if not n:
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "生成后，这里会显示声音。也可以打开本地录音。",
            )
            return
        x = lambda v: int(v * w / n)
        a, b = sorted([self.a, self.b])
        p.fillRect(x(a), 0, x(b) - x(a), 94, QColor("#d2dbff"))
        p.setPen(QColor("#405bc3"))
        step = max(1, n // (w * 8))
        sample = self.data[::step]
        ix = np.linspace(0, len(sample) - 1, min(w, len(sample)), dtype=int)
        for i, (hi, lo) in enumerate(
            zip(np.maximum.reduceat(sample, ix), np.minimum.reduceat(sample, ix))
        ):
            p.drawLine(i, 46 - int(hi / 750), i, 48 - int(lo / 750))
        p.setPen(QColor("#ef6c41"))
        p.drawLine(x(self.cursor), 0, x(self.cursor), 94)

    def posAt(self, e):
        return min(len(self.data), max(0, int(e.x() * len(self.data) / self.width())))

    def mousePressEvent(self, e):
        self.owner.stop()
        self.a = self.b = self.cursor = self.posAt(e)
        self.update()

    def mouseMoveEvent(self, e):
        self.b = self.posAt(e)
        self.update()
        self.owner.duration.setText(f"选中 {abs(self.b-self.a)/32000:.2f} 秒")

    def change(self, action):
        if not len(self.data):
            return self.owner.say("请先生成配音或打开录音。")
        if action in ("撤销", "重做"):
            src, dst = (
                (self.undo, self.redo) if action == "撤销" else (self.redo, self.undo)
            )
            if src:
                dst.append(self.data)
                self.reset(src.pop())
            return
        a, b = sorted([self.a, self.b])
        if a == b and action != "插入停顿":
            return self.owner.say("按住鼠标，在声波上拖出一段。")
        if action == "删选段" and b - a == len(self.data):
            return self.owner.say("请保留一部分声音。")
        self.undo.append(self.data)
        self.undo = self.undo[-15:]
        self.redo.clear()
        if action == "插入停顿":
            b = a
            length = int(32000 * self.owner.pause.value())
        else:
            length = b - a if action == "选段静音" else 0
        self.reset(
            np.concatenate([self.data[:a], np.zeros(length, "<i2"), self.data[b:]])
        )
        self.a = self.b = self.cursor = a
        self.owner.say("已修改试听内容。点「另存音频」保留修改，原文件不动。")


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VoxScene   ·   声间配音工作室")
        self.setWindowIcon(QIcon(str(root / "VoxScene.ico")))
        size = QApplication.primaryScreen().availableGeometry()
        self.resize(min(990, size.width() - 16), min(810, size.height() - 48))
        self.setAcceptDrops(True)
        self.client = Engine()
        self.cancel = threading.Event()
        self.task = None
        self.video = ""
        self.rows = []
        self.mp4 = None
        self.presetfile = root / "voices.json"
        if not self.presetfile.exists():
            if (root / "builtins.json").exists():
                shutil.copyfile(root / "builtins.json", self.presetfile)
            else:
                self.presetfile.write_text("{}", "utf8")
        self.presets = paths(json.loads(self.presetfile.read_text("utf8")))
        self.roles = [
            k.split(" · ")[1] for k in self.presets if k.startswith("自动语气 · ")
        ]
        self.state = root / "settings.json"
        cfg = (
            paths(json.loads(self.state.read_text("utf8")))
            if self.state.exists()
            else {}
        )
        self.fields = {}
        self.sections = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 10, 16, 12)
        v.setSpacing(9)
        self.nav = h = row(v)
        label(h, "声间  /  VoxScene", "brand")
        h.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.scroll, 1)
        self.body = QWidget()
        self.scroll.setWidget(self.body)
        self.col = QVBoxLayout(self.body)
        self.col.setContentsMargins(2, 2, 10, 5)
        self.col.setSpacing(12)
        b, h = self.card("台词", "写下台词，或从视频里提取")
        self.detach = btn(h, "取消对时", self.unlink)
        self.detach.hide()
        btn(h, "导入视频 / 字幕 / 文本", self.choose, "soft")
        self.hint = label(b, "每行写一段。视频会先找字幕，找不到就听对白。")
        self.edit = QPlainTextEdit()
        self.edit.setAcceptDrops(False)
        self.edit.setFixedHeight(126)
        self.edit.setPlaceholderText(
            "从这里开始，写一句想让角色说的话…\n也可以直接把视频拖进来。"
        )
        b.addWidget(self.edit)
        self.edit.cursorPositionChanged.connect(self.info)
        self.edit.textChanged.connect(self.info)
        h = row(b)
        btn(h, "＋ 导入声音", self.import_voice, "soft")
        btn(h, "还原设置", self.restore, "soft").setToolTip(
            "回到上次成功配音时的设置，再点可撤回"
        )
        self.role = box(field(h, "谁来说", 3), self.roles)
        self.tone = box(field(h, "用什么语气", 4))
        self.lang = box(field(h, "语言", 3), langs)
        self.speed = number(field(h, "语速", 2), 0.5, 2.0, 1.0, 0.05)
        self.speed.setSuffix(" 倍")
        self.format = box(field(h, "另存格式", 2), ["wav", "mp3", "flac", "ogg", "aac"])
        self.format.setCurrentText(cfg.get("format", "wav"))
        h = row(b)
        label(h, "保存到")
        self.folder = line(h, cfg.get("folder", str(out)))
        btn(h, "更改", lambda: self.directory(self.folder))
        btn(h, "打开成品", lambda: self.open_dir(self.folder), "soft")
        b, h = self.card("剪辑", "试听和修剪")
        self.duration = label(h, "0 秒")
        btn(h, "打开录音", self.open_audio)
        btn(h, "另存音频", self.export, "soft")
        self.wave = Wave(self)
        b.addWidget(self.wave)
        h = row(b)
        for key in ["撤销", "重做", "删选段", "选段静音"]:
            btn(h, key, lambda k=key: self.wave.change(k))
        h.addStretch()
        self.pause = number(h, 0.1, 60.0, 0.5, 0.1)
        self.pause.setSuffix(" 秒")
        btn(h, "插入停顿", lambda: self.wave.change("插入停顿"))
        label(
            b, "点击声波定位，拖动选择一段。修改后请另存音频，已生成的视频不会跟着变。"
        )
        b, h = self.card("批量", "一次配完多份文稿")
        btn(h, "添加文稿", self.add_files, "soft")
        btn(h, "开始批量配音", lambda: self.make(True), "primary")
        label(
            b, "每份 TXT 单独保存，用上面选好的声音和格式。可以把多份文件一起拖进来。"
        )
        self.files = QListWidget()
        self.files.setFixedHeight(104)
        self.files.setSelectionMode(QAbstractItemView.ExtendedSelection)
        b.addWidget(self.files)
        self.files.addItems(cfg.get("files", []))
        h = row(b)
        for k in ["上移", "下移", "移除选中", "清空列表"]:
            btn(h, k, lambda k=k: self.arrange(k))
        h.addStretch()
        label(h, "每段最多")
        self.limit = number(h, 20, 1000, cfg.get("limit", 100))
        self.limit.setSuffix(" 字")
        h = row(b)
        label(h, "批量保存到")
        self.batchdir = line(h, cfg.get("batchdir", str(out)))
        btn(h, "更改", lambda: self.directory(self.batchdir))
        btn(h, "打开", lambda: self.open_dir(self.batchdir))
        b, h = self.card("声音", "保存或换一套声音")
        self.scheme = box(h, self.presets)
        btn(h, "套用", self.apply)
        btn(h, "存为新方案", self.store, "soft")
        btn(h, "删除方案", self.remove)
        label(
            b,
            "上方选角色时会自动填好。想模仿另一种说法，可以在这里换样音，再写下样音里说的原话。",
        )
        for key, name in [("gpt", "说话习惯"), ("sovits", "声音模型")]:
            h = row(b)
            label(h, name)
            a = box(h)
            self.fields[key + "_model"] = a
            a.setEditable(True)
            btn(h, "选文件", lambda k=key: self.pick_model(k))
        h = row(b)
        btn(h, "刷新模型列表", self.scan)
        self.auto = label(h, "")
        h.addStretch()
        self.scan()
        h = row(b)
        label(h, "参考录音")
        self.ref = line(h)
        btn(h, "选样音", self.pick_ref)
        btn(h, "听样音", lambda: self.audio(self.ref.text(), True))
        h = row(b)
        label(h, "录音原话")
        self.prompt = line(h)
        self.plang = box(h, langs)
        self.plang.setMaximumWidth(150)
        h = row(b)
        label(h, "辅助录音")
        self.aux = line(h)
        btn(h, "选多份", self.pick_aux)
        btn(h, "清除", self.aux.clear)
        h = row(b)
        self.cut = box(
            field(h, "怎么分句"),
            ["整段读", "每四句", "约五十字", "中文句号", "英文句号", "按标点"],
        )
        for key, name, lo, hi, val, step in [
            ("fragment_interval", "句间停顿（秒）", 0, 5, 0.3, 0.05),
            ("temperature", "语气变化", 0.01, 2, 0.68, 0.05),
            ("repetition_penalty", "减少重复", 0.1, 3, 1.35, 0.05),
            ("seed", "固定读法（-1 随机）", -1, 2147483647, -1, 1),
        ]:
            self.fields[key] = number(field(h, name), lo, hi, val, step)
        h = row(b)
        for key, name, lo, hi, val, step in [
            ("top_k", "候选数", 1, 100, 10, 1),
            ("top_p", "候选范围", 0.01, 1, 0.8, 0.05),
            ("batch_size", "同时读几段", 1, 64, 1, 1),
            ("batch_threshold", "相似长度分组", 0, 1, 0.75, 0.05),
            ("cfg_rate", "参考强度", 0, 5, 1.3, 0.1),
        ]:
            self.fields[key] = number(field(h, name), lo, hi, val, step)
        h = row(b)
        label(h, "细化次数")
        self.fields["sample_steps"] = box(h, ["4", "8", "16", "32", "64", "128"])
        for i, (key, name) in enumerate(
            dict(
                no_prompt="忽略录音原话",
                parallel_infer="同时处理",
                split_bucket="相近长度一起读",
                super_sampling="增强清晰度",
                use_cuda_graph="显卡加速",
                use_flash_attention="显存优化",
            ).items()
        ):
            if i == 3:
                h = row(b)
            a = QCheckBox(name)
            h.addWidget(a)
            self.fields[key] = a
        label(
            b, "灰色项表示当前模型或电脑不支持。自动语气会逐句选择参考录音和分句方式。"
        )
        self.fields["sovits_model"].currentTextChanged.connect(self.restrict)
        self.role.currentTextChanged.connect(self.tones)
        self.lang.currentTextChanged.connect(self.tones)
        self.tone.currentTextChanged.connect(self.select)
        self.tones()
        b, h = self.card("服务", "本机配音服务")
        btn(h, "检查连接", self.check)
        btn(h, "启动", self.launch)
        btn(h, "停止服务", self.shutdown)
        label(b, "平时不用管，点生成会自动启动。这里可以让其他软件连接同一套声音。")
        h = row(b)
        label(h, "连接地址")
        self.url = line(h, cfg.get("url", "http://127.0.0.1:19886"))
        self.autostart = QCheckBox("打开软件时启动服务")
        self.autostart.setChecked(cfg.get("auto", False))
        h.addWidget(self.autostart)
        h = row(b)
        label(h, "运行程序")
        self.exe = line(h, cfg.get("exe", str(python)))
        btn(h, "选择程序", self.pick_exe)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setObjectName("logs")
        self.log.setFixedHeight(148)
        b.addWidget(self.log)
        self.logs = QTimer(self)
        self.logs.timeout.connect(self.logs_update)
        self.logs.start(1800)
        h = row(v)
        self.status = label(h, "先写台词，选好角色，点右边生成。", "status")
        self.status.setWordWrap(True)
        h.setStretch(0, 1)
        self.cancelbtn = btn(h, "本句后停止", self.cancel.set)
        self.cancelbtn.hide()
        self.watch = btn(h, "看视频", lambda: os.startfile(self.mp4))
        self.watch.hide()
        self.play = btn(h, "试听", self.listen, "soft")
        self.go = btn(h, "生成配音", self.make, "primary")
        self.go.setToolTip("使用上方角色和语言为当前台词配音")
        self.url.setToolTip(
            "默认只在本机使用。连接其他服务器会把台词和样音路径发给它。"
        )
        self.snapfile = root / "last-good.json"
        self.snapshot = (
            paths(json.loads(self.snapfile.read_text("utf8")))
            if self.snapfile.exists()
            else self.capture()
        )
        self.armed = None
        app.installEventFilter(self)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.progress)
        if self.autostart.isChecked() and len(sys.argv) == 1:
            QTimer.singleShot(100, self.launch)

    def card(self, key, title):
        a = QFrame()
        a.setObjectName("card")
        self.col.addWidget(a)
        self.sections[key] = a
        btn(self.nav, key, lambda: self.jump(key), "nav")
        b = QVBoxLayout(a)
        b.setContentsMargins(18, 14, 18, 15)
        b.setSpacing(9)
        h = row(b)
        label(h, "0" + str(len(self.sections)), "index")
        label(h, title, "heading")
        h.addStretch()
        return b, h

    def jump(self, key):
        self.scroll.verticalScrollBar().setValue(self.sections[key].y())

    def say(self, t):
        self.status.setText(t)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.MouseButtonPress, QEvent.Wheel):
            item = obj
            while isinstance(item, QWidget) and not isinstance(
                item, (QComboBox, QAbstractSpinBox, QAbstractItemView)
            ):
                item = item.parentWidget()
            if event.type() == QEvent.MouseButtonPress:
                self.armed = (
                    item if isinstance(item, (QComboBox, QAbstractSpinBox)) else None
                )
            elif isinstance(item, (QComboBox, QAbstractSpinBox)):
                if self.armed is not item or not item.hasFocus():
                    bar = self.scroll.verticalScrollBar()
                    bar.setValue(
                        bar.value()
                        - (event.pixelDelta().y() or event.angleDelta().y() // 2)
                    )
                    return True
        return False

    def capture(self):
        return [
            self.role.currentText(),
            self.tone.currentText(),
            self.lang.currentText(),
            self.params(),
            self.format.currentText(),
            self.limit.value(),
            self.folder.text(),
            self.batchdir.text(),
        ]

    def restore(self):
        if self.running():
            return
        if not self.snapshot[0]:
            self.speed.setValue(1.0)
            self.select()
            return
        role, tone, lang, p, fmt, n, folder, batch = self.snapshot
        self.snapshot = self.capture()
        self.lang.setCurrentText(lang)
        self.role.setCurrentText(role)
        self.tone.setCurrentText(tone)
        self.fill(p)
        self.speed.setValue(p["speed_factor"])
        self.format.setCurrentText(fmt)
        self.limit.setValue(n)
        self.folder.setText(folder)
        self.batchdir.setText(batch)
        self.say("设置已还原，再点一次可以撤回。")

    def import_voice(self):
        files = QFileDialog.getOpenFileNames(
            self,
            "选择同一角色的已授权录音，可多选。文件名可标注开心、难过、生气等",
            "",
            "人声 (*.wav *.mp3 *.m4a *.flac *.ogg *.aac *.mp4)",
        )[0]
        if not files:
            return
        name, ok = QInputDialog.getText(
            self,
            "创建角色",
            "输入新角色名称。仅使用有权使用的录音，建议每条 3–10 秒、单人无伴奏。",
        )
        if not ok:
            return
        name = name.strip()
        if not re.fullmatch(r"[\w -]{1,32}", name) or name in self.roles:
            return self.say("请用不重复的角色名，只用中文、字母、数字、空格或短横线。")

        def done(result):
            presets, count = result
            self.presets.update(presets)
            self.write(self.presetfile, self.presets)
            self.roles.append(name)
            self.scheme.addItems(presets)
            self.role.addItem(name)
            self.role.setCurrentText(name)
            self.tones()
            self.tone.setCurrentIndex(0)
            self.select()
            self.speed.setValue(1.0)
            if not self.snapshot[0]:
                self.snapshot = self.capture()
            self.say(
                f"已创建 {name}，采用 {count}/{len(files)} 条录音。输入台词就能试。"
            )

        self.start(lambda note: clone(name, files, note), done)

    def scan(self):
        for key, ext in [("gpt", "ckpt"), ("sovits", "pth")]:
            a = self.fields[key + "_model"]
            old = a.currentText()
            a.clear()
            a.addItems(
                [
                    str(x.relative_to(engine))
                    for x in engine.glob(key.upper() + "_weights*/**/*." + ext)
                ]
            )
            if old:
                a.setCurrentText(old)

    def restrict(self):
        name = self.fields["sovits_model"].currentText().lower()
        new = any("_v" + i in name for i in "345")
        self.fields["no_prompt"].setEnabled(not new)
        self.aux.setEnabled(not new)
        self.fields["sample_steps"].setEnabled(new)
        self.fields["super_sampling"].setEnabled("_v3" in name)
        self.fields["cfg_rate"].setEnabled("v5turbo" not in name)
        for k in ("use_cuda_graph", "use_flash_attention"):
            self.fields[k].setEnabled(False)

    def tones(self):
        who = self.role.currentText()
        old = self.tone.currentText()
        self.tone.blockSignals(True)
        self.tone.clear()
        if who and (
            self.lang.currentText() in ["普通话", "粤语", "中英混读", "粤英混读"]
            or self.presets.get("自动语气 · " + who, {}).get("expressions")
        ):
            self.tone.addItem("自动选语气")
        self.tone.addItems(
            [k.split(" · ", 1)[1] for k in self.presets if k.startswith(who + " · ")]
        )
        if self.tone.findText(old) >= 0:
            self.tone.setCurrentText(old)
        self.tone.blockSignals(False)
        self.select()

    def select(self):
        role = self.role.currentText()
        tone = self.tone.currentText()
        key = "自动语气 · " + role if tone == "自动选语气" else role + " · " + tone
        if key in self.presets:
            self.scheme.setCurrentText(key)
            self.fill(self.presets[key])

    def fill(self, p):
        self.active = p
        self.ref.setText(p["ref_audio_path"])
        self.aux.setText(";".join(p.get("aux_ref_audio_paths") or []))
        self.prompt.setText(p.get("prompt_text") or "")
        self.plang.setCurrentIndex(list(langs.values()).index(p["prompt_lang"]))
        self.cut.setCurrentIndex(int(p["text_split_method"][-1]))
        for k, a in self.fields.items():
            val = p.get(k)
            if val is None:
                continue
            if isinstance(a, QComboBox):
                a.setCurrentText(str(val))
            elif isinstance(a, QCheckBox):
                a.setChecked(bool(val))
            else:
                a.setValue(val)
        self.restrict()
        self.auto.setText("当前方案  " + self.scheme.currentText()[:28])

    def apply(self):
        key = self.scheme.currentText()
        if key not in self.presets:
            return self.say("请先导入声音。")
        p = self.presets[key]
        self.lang.setCurrentIndex(list(langs.values()).index(p["text_lang"]))
        role = next(
            (
                r
                for r in self.roles
                if key.startswith(r + " · ") or key == "自动语气 · " + r
            ),
            None,
        )
        if not role:
            actual = next(
                (
                    r
                    for r in self.roles
                    if self.presets["自动语气 · " + r]["gpt_model"]
                    == p.get("gpt_model")
                ),
                None,
            )
            if actual:
                self.role.setCurrentText(actual)
        if role:
            self.role.setCurrentText(role)
            self.tone.setCurrentText(
                "自动选语气" if key.startswith("自动语气") else key.split(" · ", 1)[1]
            )
        else:
            self.tone.blockSignals(True)
            if self.tone.findText("自选方案") < 0:
                self.tone.addItem("自选方案")
            self.tone.setCurrentText("自选方案")
            self.tone.blockSignals(False)
        self.scheme.setCurrentText(key)
        self.fill(p)
        self.speed.setValue(p.get("speed_factor", 1.0))
        self.say("已套用 " + key)

    def params(self):
        p = dict(
            text_lang=langs[self.lang.currentText()],
            speed_factor=self.speed.value(),
            ref_audio_path=self.ref.text(),
            prompt_text=self.prompt.text(),
            prompt_lang=langs[self.plang.currentText()],
            text_split_method="cut" + str(self.cut.currentIndex()),
            aux_ref_audio_paths=(
                [x for x in self.aux.text().split(";") if x]
                if self.aux.isEnabled()
                else []
            ),
        )
        for k, a in self.fields.items():
            if isinstance(a, QComboBox):
                p[k] = int(a.currentText()) if k == "sample_steps" else a.currentText()
            elif isinstance(a, QCheckBox):
                p[k] = a.isEnabled() and a.isChecked()
            else:
                p[k] = a.value()
        if not self.fields["sample_steps"].isEnabled():
            p.pop("sample_steps")
        if not self.fields["cfg_rate"].isEnabled():
            p.pop("cfg_rate")
        active = getattr(self, "active", {})
        if active.get("expressions") and active["ref_audio_path"] == self.ref.text():
            p["expressions"] = active["expressions"]
        return p

    def write(self, path, obj):
        tmp = path.with_suffix(".new")
        tmp.write_text(
            json.dumps(paths(obj, True), ensure_ascii=False, indent=2), "utf8"
        )
        tmp.replace(path)

    def store(self):
        name, ok = QInputDialog.getText(self, "保存声音", "给这套声音起个名字")
        if ok and name.strip():
            key = "自存 / " + name.strip()
            if (
                key in self.presets
                and QMessageBox.question(self, "重名", "覆盖这套声音吗？")
                != QMessageBox.Yes
            ):
                return
            if key not in self.presets:
                self.scheme.addItem(key)
            self.presets[key] = self.params()
            self.write(self.presetfile, self.presets)
            self.scheme.setCurrentText(key)
            self.say("已保存 " + key)

    def remove(self):
        key = self.scheme.currentText()
        if not key.startswith("自存 / "):
            return self.say("内置声音会保留。可以删除自己保存的方案。")
        if (
            QMessageBox.question(self, "删除方案", "确定删除 " + key + " 吗？")
            == QMessageBox.Yes
        ):
            del self.presets[key]
            self.write(self.presetfile, self.presets)
            self.scheme.removeItem(self.scheme.currentIndex())
            self.select()

    def directory(self, a):
        path = QFileDialog.getExistingDirectory(self, "保存位置", a.text())
        if path:
            a.setText(path)

    def open_dir(self, a):
        if Path(a.text()).is_dir():
            os.startfile(a.text())
        else:
            self.say("请先选一个存在的文件夹。")

    def pick_model(self, key):
        path = QFileDialog.getOpenFileName(
            self,
            "选择模型",
            str(engine),
            "模型 (*.ckpt)" if key == "gpt" else "模型 (*.pth)",
        )[0]
        if path:
            self.fields[key + "_model"].setCurrentText(path)

    def pick_exe(self):
        p = QFileDialog.getOpenFileName(
            self, "选择 Python 运行程序", str(base), "运行程序 (python.exe)"
        )[0]
        if p:
            self.exe.setText(p)

    def pick_ref(self):
        path = QFileDialog.getOpenFileName(
            self,
            "选择参考声音",
            str(base / "references"),
            "录音 (*.wav *.mp3 *.flac *.ogg *.m4a)",
        )[0]
        if path:
            self.ref.setText(path)
            self.prompt.clear()
            self.auto.setText("使用新录音，请填写原话")
            self.tone.blockSignals(True)
            if self.tone.findText("自选样音") < 0:
                self.tone.addItem("自选样音")
            self.tone.setCurrentText("自选样音")
            self.tone.blockSignals(False)

    def pick_aux(self):
        if not self.aux.isEnabled():
            return self.say("这个模型不支持辅助录音。")
        paths = QFileDialog.getOpenFileNames(
            self, "添加辅助录音", "", "录音 (*.wav *.mp3 *.flac *.ogg *.m4a)"
        )[0]
        if paths:
            self.aux.setText(";".join(paths))

    def info(self):
        n = self.edit.textCursor().blockNumber()
        self.hint.setText(
            (
                f"第 {n+1} 句   {stamp(self.rows[n][0])} — {stamp(self.rows[n][1])}    每行一句，留空静音。"
                if n < len(self.rows)
                else "行数多了，请合并回上一行。"
            )
            if self.rows
            else f"{len(self.edit.toPlainText().strip())} 字   ·   每行一段。视频会先找字幕，找不到就听对白。"
        )

    def choose(self):
        path = QFileDialog.getOpenFileName(
            self,
            "选择视频、字幕或文本",
            "",
            "视频、字幕或文本 (*.mp4 *.mkv *.avi *.webm *.mov *.m4v *.srt *.txt)",
        )[0]
        if path:
            self.read(path)

    def unlink(self):
        self.rows = []
        self.video = ""
        self.info()
        self.detach.hide()
        self.go.setText("生成配音")
        self.say("已保留台词，取消对时。")

    def read(self, path):
        if (
            self.edit.toPlainText().strip()
            and QMessageBox.question(self, "换文稿", "读取成功后替换当前台词吗？")
            != QMessageBox.Yes
        ):
            return

        def done(rows):
            self.unlink()
            if path.lower().endswith(".txt"):
                self.edit.setPlainText("\n".join(x[2] for x in rows))
                return
            self.rows = rows
            self.video = "" if path.lower().endswith(".srt") else path
            self.detach.show()
            self.edit.setPlainText("\n".join(x[2] for x in rows))
            self.info()
            self.go.setText("生成配音和视频" if self.video else "按时间配音")
            self.say(
                "新视频会去掉原声和背景音乐，原文件保留。"
                if self.video
                else "字幕已读取，可以修改台词。"
            )

        self.jump("台词")
        self.start(
            lambda note: (
                parts(path, 500)
                if path.lower().endswith(".txt")
                else extract(path, note)
            ),
            done,
        )

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.running():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if self.running():
            return
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths and all(x.lower().endswith(".txt") for x in paths):
            self.files.addItems(paths)
            self.jump("批量")
        elif (
            len(paths) == 1
            and Path(paths[0]).suffix.lower()
            in ".mp4 .mkv .mov .avi .webm .m4v .srt".split()
        ):
            self.read(paths[0])
        else:
            self.say("一次拖入一段视频、一份字幕或多份 TXT。")

    def add_files(self):
        self.files.addItems(
            QFileDialog.getOpenFileNames(self, "选择多份文稿", "", "文稿 (*.txt)")[0]
        )

    def arrange(self, key):
        if key == "清空列表":
            self.files.clear()
            return
        selected = sorted(self.files.row(i) for i in self.files.selectedItems())
        if key == "移除选中":
            for i in reversed(selected):
                self.files.takeItem(i)
            return
        d = 1 if key == "下移" else -1
        if (
            not selected
            or min(selected) + d < 0
            or max(selected) + d >= self.files.count()
        ):
            return
        for i in reversed(selected) if d == 1 else selected:
            self.files.insertItem(i + d, self.files.takeItem(i))
        for i in selected:
            self.files.item(i + d).setSelected(True)

    def filelist(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def remember(self):
        self.write(
            self.state,
            dict(
                url=self.url.text(),
                exe=self.exe.text(),
                auto=self.autostart.isChecked(),
                folder=self.folder.text(),
                batchdir=self.batchdir.text(),
                format=self.format.currentText(),
                files=self.filelist(),
                limit=self.limit.value(),
            ),
        )

    def running(self):
        return self.task and self.task.isRunning()

    def start(self, job, done):
        if self.running():
            return
        self.stop()
        self.remember()
        self.body.setEnabled(False)
        self.go.setEnabled(False)
        self.play.setEnabled(False)
        self.cancel.clear()
        self.task = Task(self)
        self.task.job = job
        self.task.note.connect(self.say)
        self.task.error.connect(self.say)
        self.task.done.connect(done)
        self.task.finished.connect(self.finish)
        self.say("正在处理…")
        self.task.start()

    def finish(self):
        self.body.setEnabled(True)
        self.go.setEnabled(True)
        self.play.setEnabled(True)
        self.cancelbtn.hide()

    def check(self):
        self.client.url = self.url.text().strip().rstrip("/")
        self.start(
            lambda note: (
                "连接正常"
                if self.client.check()
                else "未连接。点生成时会自动启动本机服务。"
            ),
            self.say,
        )

    def launch(self):
        args = self.exe.text(), self.url.text().strip()
        self.start(lambda note: self.client.start(*args, note, self.cancel), self.say)

    def shutdown(self):
        if not self.client.proc:
            return self.say("没有由本窗口启动的服务。")
        self.client.stop()
        self.say("本机服务已停止。")

    def logs_update(self):
        if not self.log.isVisible():
            return
        data = ""
        for path in [self.client.log, root / "studio.log"]:
            if path.exists():
                with path.open("rb") as f:
                    f.seek(max(0, path.stat().st_size - 2200))
                    data += f.read().decode("utf8", "replace")
        if data != self.log.toPlainText():
            self.log.setPlainText(data)
            self.log.moveCursor(QTextCursor.End)

    def make(self, batch=False):
        if not self.roles:
            return self.say("先点「导入声音」创建角色。")
        snap = self.capture()
        p = self.params()
        fmt = self.format.currentText()
        folder = (self.batchdir if batch else self.folder).text()
        args = self.exe.text(), self.url.text().strip()
        paths = self.filelist()
        limit = self.limit.value()
        video = self.video
        role = self.role.currentText()
        if batch and not paths:
            return self.say("请先添加 TXT 文稿。")
        if not batch:
            t = self.edit.toPlainText()
            if not re.search(r"\w", t):
                self.jump("台词")
                self.edit.setFocus()
                return self.say("请先输入一句台词。")
            if self.rows and len(t.split("\n")) != len(self.rows):
                return self.say(f"字幕需要保留 {len(self.rows)} 行。")
            rows = (
                [[a, b, s.strip()] for (a, b, _), s in zip(self.rows, t.split("\n"))]
                if self.rows
                else [[None, None, s.strip()] for s in t.splitlines() if s.strip()]
            )

        def work(note):
            self.client.start(*args, note, self.cancel)
            note("正在加载声音…")
            self.client.load(p)
            if not batch:
                return render(
                    self.client, p, role, folder, fmt, rows, video, note, self.cancel
                )
            failed = []
            last = ""
            for i, path in enumerate(paths, 1):
                if self.cancel.is_set():
                    break
                try:
                    name = Path(path).stem
                    last, _ = render(
                        self.client,
                        p,
                        name,
                        folder,
                        fmt,
                        parts(path, limit),
                        "",
                        lambda s: note(f"{i}/{len(paths)}  {name}  " + s),
                        self.cancel,
                    )
                except Exception:
                    if self.cancel.is_set():
                        break
                    traceback.print_exc()
                    failed.append(Path(path).name)
            return last, (
                "已停止，已完成的文件保留。"
                if self.cancel.is_set()
                else f"批量完成 {len(paths)-len(failed)}/{len(paths)} 份。"
            ) + ("未完成 " + ", ".join(failed)[:85] if failed else "")

        def done(answer):
            path, msg = answer
            self.say(msg)
            if path:
                self.snapshot = snap
                self.write(self.snapfile, snap)
                self.audio(path)
                self.mp4 = str(Path(path).with_suffix(".mp4"))
                self.watch.setVisible(Path(self.mp4).exists())
                if not batch:
                    self.jump("剪辑")

        self.cancelbtn.show()
        self.start(work, done)

    def audio(self, path, preview=False):
        try:
            data = (
                sf.read(path, dtype="int16")[0]
                if sf.info(path).samplerate == 32000 and sf.info(path).channels == 1
                else convert(Path(path).read_bytes())
            )
        except Exception:
            try:
                data = convert(Path(path).read_bytes())
            except Exception:
                return self.say("无法读取录音，请换一个文件。")
        self.stop()
        if preview:
            self.play_data(data, False)
        else:
            self.wave.reset(data, True)
            self.watch.hide()

    def open_audio(self):
        path = QFileDialog.getOpenFileName(
            self, "打开录音", str(out), "音频 (*.wav *.mp3 *.ogg *.flac *.aac *.m4a)"
        )[0]
        if path:
            self.audio(path)
            self.say("可以拖动选一段试听。")

    def export(self):
        if not len(self.wave.data):
            return self.say("请先生成配音或打开录音。")
        path = QFileDialog.getSaveFileName(
            self,
            "另存为",
            str(
                Path(self.folder.text())
                / ("剪辑-" + time.strftime("%H%M%S") + "." + self.format.currentText())
            ),
            "音频 (*.wav *.mp3 *.flac *.ogg *.aac)",
        )[0]
        if path:
            try:
                save(self.wave.data, path)
                self.say("已保存 " + Path(path).name)
            except Exception as e:
                self.say(str(e)[:90])

    def stop(self):
        winsound.PlaySound(None, 0)
        self.tick.stop()
        self.play.setText("试听")

    def listen(self):
        if self.tick.isActive():
            return self.stop()
        if not len(self.wave.data):
            return self.say("先生成配音，或者打开一段录音。")
        a, b = sorted([self.wave.a, self.wave.b])
        if a == b:
            b = len(self.wave.data)
        if a == b:
            a = 0
        self.origin = a
        self.play_data(self.wave.data[a:b], True)

    def play_data(self, data, tracked):
        self.stop()
        path = root / f"listen-{os.getpid()}.wav"
        sf.write(path, data, 32000)
        try:
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except RuntimeError:
            return self.say("请检查扬声器是否可用。")
        self.tracked = tracked
        self.length = len(data)
        self.started = time.monotonic()
        self.tick.start(50)
        self.play.setText("停止")

    def progress(self):
        n = int((time.monotonic() - self.started) * 32000)
        if self.tracked:
            self.wave.cursor = self.origin + min(n, self.length)
            self.wave.update()
        if n > self.length + 3200:
            self.stop()

    def closeEvent(self, e):
        if self.running():
            e.ignore()
            self.say("正在工作，请等本次处理结束再关闭。")
            return
        self.stop()
        self.client.stop()
        self.remember()
        (root / f"listen-{os.getpid()}.wav").unlink(missing_ok=True)
        e.accept()


QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
app = QApplication([])
app.setStyle("Fusion")
if "--verify" not in sys.argv:
    import ctypes

    lock = QLockFile(str(root / "instance.lock"))
    if not lock.tryLock(0):
        handle = ctypes.windll.user32.FindWindowW(None, "VoxScene   ·   声间配音工作室")
        if handle:
            ctypes.windll.user32.ShowWindow(handle, 9)
            ctypes.windll.user32.SetForegroundWindow(handle)
        sys.exit(0)
app.setStyleSheet((root / "style.qss").read_text("utf-8-sig"))
win = Studio()
win.show()
sys.exit(app.exec_())
