"""Compares each prepared voice with its line and writes the real word times to times.json.

    python docs/video/build.py --voices && uv run --no-project --with faster-whisper python docs/video/check.py
"""
import difflib
import json
import re
import subprocess

import numpy as np
from build import OUT, TIMES, line_sheets
from faster_whisper import WhisperModel


def level(wav):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    db = 20 * np.log10(np.sqrt((x[:len(x) // 2400 * 2400].reshape(-1, 2400) ** 2).mean(1)) + 1e-7)
    return f"speech {np.percentile(db, 85):.0f} dB, noise {np.percentile(db, 5):.0f} dB, last 0.3 s {db[-6:].round().astype(int).tolist()}"


def plain(word):
    return re.sub(r"[^a-z0-9]", "", word.lower())


times, lines = json.loads(TIMES.read_text()), line_sheets()
model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
for name, said in lines.items():
    wav = OUT / f"{name}.wav"
    segments, _ = model.transcribe(str(wav), language="en", word_timestamps=True, beam_size=5)
    heard = [w for s in segments for w in s.words]
    script = [m for m in re.finditer(r"[^\s-]+", said)]
    a, b = [plain(m[0]) for m in script], [plain(w.word) for w in heard]
    marks = []
    print(f"\n== {name}: {times[name]['seconds']} s, {level(wav)}\n  ", "".join(w.word for w in heard).strip())
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            marks += [[script[i + n].start(), round(float(heard[k + n].start), 2)] for n in range(j - i)]
        else:
            print("   DIFF script:", a[i:j], "heard:", b[k:l])
    print("   unsure:", [(w.word.strip(), round(float(w.start), 1), round(float(w.probability), 2)) for w in heard if w.probability < .5])
    print("   pauses over 1 s:", [(round(float(p.end), 1), round(float(q.start - p.end), 1)) for p, q in zip(heard, heard[1:]) if q.start - p.end > 1])
    first, last = times[name]["marks"][0], times[name]["marks"][-1]
    times[name]["marks"] = [first] + [m for m in marks if first[0] < m[0] and first[1] < m[1] < last[1]] + [last]
TIMES.write_text(json.dumps(times, indent=1) + "\n", encoding="utf-8")
