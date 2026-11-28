from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
import wave
from array import array
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "media"
CLIPS = ROOT / "clips"
STATIC = ROOT / "static"
MEDIA.mkdir(exist_ok=True)
CLIPS.mkdir(exist_ok=True)

HOST = "127.0.0.1"
PORT = int(os.environ.get("RS_CLIP_PORT", "8765"))
VIDEO = MEDIA / "source.mp4"
JOB: dict[str, Any] = {
    "busy": False, "stage": "idle", "progress": 0, "message": "Ready",
    "error": "", "duration": 0, "title": "", "source_ready": False,
    "suggestions": [], "clips": []
}
LOCK = threading.Lock()
app = FastAPI(title="RS-Clip", version="1.0.0")


def set_job(**values: Any) -> None:
    with LOCK:
        JOB.update(values)


def snapshot() -> dict[str, Any]:
    with LOCK:
        return dict(JOB)


def command(args: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def require_tools() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"{tool} was not found. Install FFmpeg and reopen RS-Clip.")

def open_chrome(url: str) -> None:
    """Prefer Google Chrome on Windows; use the system browser only as a fallback."""
    if os.name == "nt":
        candidates = [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for chrome in candidates:
            if chrome.is_file():
                subprocess.Popen([str(chrome), url], close_fds=True)
                return
        found = shutil.which("chrome") or shutil.which("chrome.exe")
        if found:
            subprocess.Popen([found, url], close_fds=True)
            return
    try:
        webbrowser.get("chrome").open(url, new=2)
    except webbrowser.Error:
        webbrowser.open(url, new=2)


def probe_duration(path: Path) -> float:
    result = command(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "default=noprint_wrappers=1:nokey=1", str(path)], timeout=60)
    if result.returncode:
        raise RuntimeError("FFprobe could not read the downloaded video: " + result.stderr[-700:])
    try:
        value = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("Could not determine the video's duration.") from exc
    if not math.isfinite(value) or value <= 0:
        raise RuntimeError("The video has an invalid duration.")
    return value


def valid_youtube_url(url: str) -> bool:
    return bool(re.match(r"^https?://(www\.)?(youtube\.com|youtu\.be)/", url.strip(), re.I))


def load_worker(url: str) -> None:
    try:
        require_tools()
        set_job(stage="download", progress=3, message="Connecting to YouTube…")
        if VIDEO.exists():
            VIDEO.unlink()
        template = str(MEDIA / "source.%(ext)s")
        args = [
            sys.executable, "-m", "yt_dlp", "--no-playlist",
            "--no-warnings", "--newline",
            "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
            "--merge-output-format", "mp4",
            "--recode-video", "mp4",
            "-o", template, url
        ]
        result = command(args, timeout=7200)
        if result.returncode:
            detail = (result.stderr or result.stdout)[-1400:]
            raise RuntimeError("YouTube could not provide this video. " + detail)
        candidates = sorted(MEDIA.glob("source.*"), key=lambda p: p.stat().st_mtime, reverse=True)
        candidates = [p for p in candidates if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
        if not candidates:
            raise RuntimeError("Download finished but no video file was found.")
        actual = candidates[0]
        if actual != VIDEO:
            if VIDEO.exists():
                VIDEO.unlink()
            actual.replace(VIDEO)
        duration = probe_duration(VIDEO)
        title = "YouTube video"
        for line in (result.stdout or "").splitlines():
            if line.startswith("[download] Destination:"):
                title = Path(line.split(":", 1)[1].strip()).stem.replace("source", "YouTube video")
        set_job(stage="ready", progress=100, message="Video loaded. Ready to find moments.",
                duration=duration, title=title, source_ready=True, suggestions=[], clips=[], error="")
    except Exception as exc:
        set_job(stage="error", progress=0, message="Could not load video", error=str(exc))
    finally:
        set_job(busy=False)


@app.post("/api/load")
def api_load(url: str = Form(...)):
    url = url.strip()
    if not valid_youtube_url(url):
        raise HTTPException(400, "Paste a valid YouTube video URL.")
    if snapshot()["busy"]:
        raise HTTPException(409, "RS-Clip is already processing a task.")
    set_job(busy=True, stage="starting", progress=0, message="Preparing download…",
            error="", source_ready=False, suggestions=[], clips=[])
    threading.Thread(target=load_worker, args=(url,), daemon=True).start()
    return {"ok": True}


def audio_energy(path: Path, duration: float) -> list[tuple[float, float]]:
    wav_path = MEDIA / "analysis.wav"
    result = command(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn",
                      "-ac", "1", "-ar", "11025", "-f", "wav", str(wav_path)], timeout=1800)
    if result.returncode:
        raise RuntimeError("Could not extract audio for analysis. " + result.stderr[-600:])
    with wave.open(str(wav_path), "rb") as wav:
        rate = wav.getframerate()
        raw = wav.readframes(wav.getnframes())
    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    step = max(1, int(rate * 0.5))
    scores: list[tuple[float, float]] = []
    for start in range(0, len(samples), step):
        block = samples[start:start + step]
        if not block:
            continue
        rms = math.sqrt(sum(float(x) * float(x) for x in block) / len(block))
        db = 20 * math.log10(max(rms, 1.0) / 32768.0)
        scores.append((start / rate, db))
    return scores


def choose_moments(scores: list[tuple[float, float]], duration: float,
                   clip_length: int, count: int) -> list[dict[str, Any]]:
    if not scores:
        return []
    values = sorted(s for _, s in scores)
    baseline = values[len(values) // 2]
    candidates = []
    for i, (t, score) in enumerate(scores):
        # Smooth a 3-second neighborhood to prefer sustained activity over a single click.
        window = [v for _, v in scores[max(0, i - 2):min(len(scores), i + 4)]]
        smoothed = sum(window) / len(window)
        start = max(0.0, min(max(0.0, duration - clip_length), t - clip_length * 0.55))
        candidates.append((smoothed - baseline, start, smoothed))
    candidates.sort(reverse=True)
    chosen: list[dict[str, Any]] = []
    for score, start, level in candidates:
        if all(abs(start - item["start"]) >= clip_length * 0.8 for item in chosen):
            chosen.append({"start": round(start, 1), "score": round(score, 1),
                           "label": "High-energy moment"})
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda x: x["start"])
    return chosen


@app.post("/api/analyze")
def api_analyze():
    state = snapshot()
    if state["busy"]:
        raise HTTPException(409, "Please wait for the current task.")
    if not state["source_ready"] or not VIDEO.exists():
        raise HTTPException(400, "Load a YouTube video first.")
    set_job(busy=True, stage="analyze", progress=5, message="Listening for high-energy moments…", error="")
    try:
        scores = audio_energy(VIDEO, float(state["duration"]))
        moments = choose_moments(scores, float(state["duration"]), 30, 8)
        set_job(suggestions=moments, progress=100, message=f"Found {len(moments)} suggestions.",
                stage="ready")
        return {"suggestions": moments}
    except Exception as exc:
        set_job(error=str(exc), stage="error", message="Analysis failed")
        raise HTTPException(500, str(exc))
    finally:
        set_job(busy=False)


class RenderRequest(BaseModel):
    starts: list[float] = Field(min_length=1, max_length=12)
    length: int = Field(default=30, ge=10, le=90)


def render_worker(starts: list[float], length: int) -> None:
    made = []
    try:
        require_tools()
        total = len(starts)
        for index, start in enumerate(starts, 1):
            duration = float(snapshot()["duration"])
            start = max(0.0, min(start, max(0.0, duration - length)))
            output = CLIPS / f"RS-Clip_{time.strftime('%Y%m%d_%H%M%S')}_{index:02d}.mp4"
            # Fill the vertical canvas with a softened copy, then fit the complete source frame on top.
            filters = (
                "[0:v]split=2[bg][fg];"
                "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,boxblur=22:10[blur];"
                "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[front];"
                "[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p[v]"
            )
            result = command([
                "ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", str(VIDEO),
                "-t", str(length), "-filter_complex", filters, "-map", "[v]",
                "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                str(output)
            ], timeout=3600)
            if result.returncode:
                raise RuntimeError("FFmpeg could not render clip " + str(index) + ": " + result.stderr[-800:])
            made.append({"name": output.name, "url": f"/clips/{output.name}", "start": round(start, 1)})
            set_job(progress=round(index / total * 100), message=f"Rendered clip {index} of {total}…")
        old = snapshot().get("clips", [])
        set_job(clips=old + made, stage="ready", progress=100,
                message=f"Finished {len(made)} clip(s).")
    except Exception as exc:
        set_job(stage="error", message="Rendering failed", error=str(exc))
    finally:
        set_job(busy=False)


@app.post("/api/render")
def api_render(request: RenderRequest):
    state = snapshot()
    if state["busy"]:
        raise HTTPException(409, "Please wait for the current task.")
    if not state["source_ready"] or not VIDEO.exists():
        raise HTTPException(400, "Load a YouTube video first.")
    duration = float(state["duration"])
    if any(not math.isfinite(t) or t < 0 or t >= duration for t in request.starts):
        raise HTTPException(400, "One or more timestamps are outside the video.")
    set_job(busy=True, stage="render", progress=0, message="Preparing vertical clips…", error="")
    threading.Thread(target=render_worker, args=(request.starts, request.length), daemon=True).start()
    return {"ok": True}


@app.get("/api/status")
def api_status():
    return snapshot()


@app.get("/api/source")
def api_source():
    if not VIDEO.exists():
        raise HTTPException(404, "No source video loaded.")
    return FileResponse(VIDEO, media_type="video/mp4", filename="RS-Clip-source.mp4")


@app.get("/api/clips")
def api_clips():
    return [{"name": p.name, "url": f"/clips/{p.name}"} for p in sorted(CLIPS.glob("*.mp4"), reverse=True)]


@app.post("/api/open-folder")
def api_open_folder():
    CLIPS.mkdir(exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(str(CLIPS))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(CLIPS)])
        else:
            subprocess.Popen(["xdg-open", str(CLIPS)])
    except Exception as exc:
        raise HTTPException(500, str(exc))
    return {"ok": True}


app.mount("/clips", StaticFiles(directory=CLIPS), name="clips")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


if __name__ == "__main__":
    require_tools()
    url = f"http://{HOST}:{PORT}"
    threading.Timer(1.1, lambda: open_chrome(url)).start()
    print(f"RS-Clip is running at {url}")
    print("Keep this terminal window open while using the app.")
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
