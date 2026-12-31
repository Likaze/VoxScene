# VoxScene · 声间配音

[中文说明](README.zh-CN.md)

A Windows x64 dubbing studio with a single Chinese interface. Create a reusable voice from recordings you have permission to use, generate speech, edit the waveform or dub video locally.

## Start

1. Extract the entire ZIP to a writable folder. Use a short path without special characters. Keep at least 20 GB free.
2. Double-click **Start.cmd**. First launch needs internet access for Python, dependencies, GPT-SoVITS and Whisper models from GitHub, PyPI, PyTorch and Hugging Face. Downloads total several GB. This is an experimental bootstrap installer, not a self-contained offline build.
3. Click **＋ 导入声音**. Select clean single-speaker recordings of one character, ideally 3–10 seconds each. Name your voice, check the recognized reference text under 声音, enter a line and click **生成配音**.
4. Pick **自动选语气** to use keyword-based expression selection. Name clips neutral, happy, sad, angry, soft or surprise. A single recording allows pacing changes only. This uses reference conditioning and does not train a new model.

Hovering a control scrolls the page. Click a control before adjusting it with the wheel. **还原设置** restores the last successful voice settings, speed, format and output location. Click again to undo. Scripts and audio files are preserved.

Video import tries matching SRT, embedded text subtitles and speech transcription in that order. No OCR. Rendered video replaces all source audio, including music. Waveform edits are exported separately. Batch processing accepts multiple TXT files.

## Privacy and credits

Default processing uses localhost. An external endpoint receives script text and local reference paths if configured. Keep runtime, recordings and settings private. Do not use anyone’s voice without permission or misrepresent generated speech as authentic.

Uses [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS), [pretrained weights](https://huggingface.co/lj1995/GPT-SoVITS), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3), FFmpeg, uv and PyQt5. Third-party licenses apply separately. No character models or reference clips are distributed.

## Supported character files

- **＋ 导入声音** accepts WAV, MP3, M4A, FLAC, OGG, AAC and the audio track of MP4. Select one or more recordings of the same speaker.
- **声音 → 选文件** accepts compatible, trusted GPT-SoVITS .ckpt and .pth pairs. Create a voice from a recording first, select both weights and reference audio, then save a preset.
- Extract ZIP, 7Z or RAR first. RVC .pth + .index pairs and ONNX models are unsupported. Recordings stay local by default.
