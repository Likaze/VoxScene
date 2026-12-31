from pathlib import Path
import sys, json, os

base = Path(
    os.environ.get("VOXSCENE_DATA", Path(__file__).resolve().parent.parent / "Bandori")
).resolve()
from faster_whisper import WhisperModel

model = next(
    (base.parent / "models/models--Systran--faster-whisper-large-v3/snapshots").glob(
        "*/model.bin"
    )
).parent
w = WhisperModel(
    str(model), device="cpu", compute_type="int8", cpu_threads=6, local_files_only=True
)
segments, _ = w.transcribe(
    sys.argv[2], beam_size=2, vad_filter=True, condition_on_previous_text=False
)
print(
    "@@RESULT@@"
    + json.dumps([[s.start, s.end, s.text.strip()] for s in segments if s.text.strip()])
)
