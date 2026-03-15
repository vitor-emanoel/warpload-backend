import os
import uuid
import threading
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import yt_dlp

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOADS_DIR = Path("downloads")
DOWNLOADS_DIR.mkdir(exist_ok=True)

app.mount("/downloads", StaticFiles(directory="downloads"), name="downloads")

# Armazena o progresso de cada job em memória
jobs: dict[str, dict] = {}


class InfoRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    tipo: str  # "video" ou "audio"


@app.post("/info")
def get_info(req: InfoRequest):
    ydl_opts = {
        "quiet": True,
        "extractor_args": {"youtube": ["player_client=web"]},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(req.url, download=False)
            return {
                "title": info.get("title"),
                "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"),
                "uploader": info.get("uploader"),
            }
    except Exception as e:
        return JSONResponse(status_code=400, content={"error": str(e)})


@app.post("/download")
def start_download(req: DownloadRequest, background_tasks: BackgroundTasks):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "pending", "progress": 0, "filename": None, "error": None}
    background_tasks.add_task(run_download, job_id, req.url, req.tipo)
    return {"job_id": job_id}


@app.get("/status/{job_id}")
def get_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"error": "Job não encontrado"})
    return job


def run_download(job_id: str, url: str, tipo: str):
    jobs[job_id]["status"] = "downloading"

    def progress_hook(d):
        if d["status"] == "downloading":
            p_str = d.get("_percent_str", "0%").replace("%", "").strip()
            try:
                jobs[job_id]["progress"] = float(p_str)
            except ValueError:
                pass
        elif d["status"] == "finished":
            jobs[job_id]["progress"] = 100

    output_template = str(DOWNLOADS_DIR / f"{job_id}.%(ext)s")

    ydl_opts = {
        "outtmpl": output_template,
        "progress_hooks": [progress_hook],
        "quiet": True,
        "extractor_args": {"youtube": ["player_client=web"]},
    }

    if tipo == "video":
        ydl_opts["format"] = "best[ext=mp4]/best"
    else:
        ydl_opts["format"] = "bestaudio/best"
        ydl_opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
        }]

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Encontra o arquivo gerado com o job_id
        for f in DOWNLOADS_DIR.iterdir():
            if f.stem == job_id:
                jobs[job_id]["status"] = "done"
                jobs[job_id]["filename"] = f.name
                jobs[job_id]["download_url"] = f"/downloads/{f.name}"
                return

        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = "Arquivo não encontrado após download."

    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(e)