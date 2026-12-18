import os
import json
import time
import random
import asyncio
import subprocess
import requests
import edge_tts
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HISTORY_FILE = "history.json"

HINDI_VOICES = [
    ("hi-IN-MadhurNeural", "Male"),
    ("hi-IN-SwaraNeural", "Female"),
]

MOVIE_CATEGORIES = [
    "Bollywood suspense thriller or mystery movie",
    "South Indian blockbuster action or psychological thriller movie (Hindi dubbed)",
    "Hollywood mind-bending sci-fi or thriller movie explained in Hindi",
    "Underrated Indian crime thriller movie with a shocking climax twist",
    "Famous South Indian mystery movie hidden detail that most viewers missed",
]

VISUAL_QUERIES = [
    "night city traffic",
    "rain on window",
    "highway night driving",
    "neon city lights",
    "full moon night sky",
    "forest mist morning",
    "train window scenery",
    "dark clouds storm timelapse",
    "tokyo street night",
    "ocean waves night",
]

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-500:], f)

def generate_movie_script(history):
    print("[1/5] Generating Hindi Movie Explainer script with Gemini...")
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    category = random.choice(MOVIE_CATEGORIES)
    recent_titles = [h.replace("movie_", "") for h in history if h.startswith("movie_")][-40:]

    prompt = f"""
    You are a viral Indian YouTube Shorts movie storyteller (like Bollywood, South Indian Hindi-dubbed, and Hollywood movie explainer channels).
    Category: {category}
    Do NOT pick any of these already-covered movies: {recent_titles}

    Write a gripping 45-to-50-second YouTube Short voiceover script in natural spoken Hindi (written in Devanagari script so Hindi TTS pronounces every word clearly, with simple everyday Hindi words—no heavy Sanskrit).

    STRUCTURE:
    1. First 3 seconds: Shocking hook naming the movie and the crazy twist/detail.
    2. Middle 35 seconds: Fast-paced, suspenseful explanation of the scene/plot twist in simple spoken Hindi.
    3. Final 5 seconds: Mind-blowing climax reveal + quick CTA ("ऐसी और मूवी स्टोरीज के लिए सब्सक्राइब करें").

    Return ONLY a single JSON object with keys:
    - "movie_key": short English slug of the movie name (e.g., "drishyam_2", "maharaja_2024", "inception")
    - "script": 105 to 125 words of natural spoken Hindi (Devanagari) with clean punctuation (full stops and commas for natural voice pauses)
    - "title": viral Hinglish YouTube Short title under 70 chars (e.g., "Maharaja Movie का सबसे बड़ा राज़ 😱 | Movie Explained in Hindi #shorts")
    - "description": 2 short Hinglish lines about the movie + 8 hashtags (#movieexplainedinhindi #bollywood #southmovie #hindidubbed #movierecap #thriller #hiddenDetails #shorts)
    """

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    data = json.loads(response.text)
    if isinstance(data, list):
        data = data[0]

    movie_key = "movie_" + str(data.get("movie_key", f"film_{int(time.time())}")).lower().replace(" ", "_")
    script = str(data.get("script", "")).strip()
    title = str(data.get("title", "Movie Explained in Hindi 😱 #movieexplainedinhindi #shorts"))[:95]
    desc = str(data.get("description", "Full movie twist explained in Hindi! 🎬\n\n#movieexplainedinhindi #southmovie #bollywood #shorts"))[:500]

    if not script:
        raise RuntimeError("Gemini returned an empty movie script.")

    print(f"Topic ready: {movie_key} | Title: {title}")
    return movie_key, script, title, desc

async def _synthesize_voice_and_subs(script_text, voice_id):
    communicate = edge_tts.Communicate(script_text, voice_id, rate="+6%")
    submaker = edge_tts.SubMaker()
    with open("voice.mp3", "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)

    srt_content = submaker.get_srt()
    with open("captions.srt", "w", encoding="utf-8") as srt_file:
        srt_file.write(srt_content)

def create_hindi_voiceover(script_text):
    voice_id, gender = random.choice(HINDI_VOICES)
    print(f"[2/5] Generating {gender} Hindi voiceover ({voice_id}) + synced captions...")
    asyncio.run(_synthesize_voice_and_subs(script_text, voice_id))
    if not os.path.exists("voice.mp3") or os.path.getsize("voice.mp3") < 5000:
        raise RuntimeError("Voiceover generation failed or returned empty audio.")

def get_audio_duration(filepath):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        filepath,
    ]
    out = subprocess.check_output(cmd).decode().strip()
    return float(out)

def download_suspense_bgm():
    print("[3/5] Fetching subtle suspense background music from Jamendo...")
    client_id = os.environ["JAMENDO_CLIENT_ID"].strip()
    headers = {"User-Agent": "YTShortsMovieBot/1.0 (https://github.com)"}
    params = {
        "client_id": client_id,
        "format": "json",
        "limit": 25,
        "vocalinstrumental": "instrumental",
        "fuzzytags": random.choice(["cinematic", "dark", "suspense", "ambient", "dramatic"]),
        "order": "popularity_total",
    }
    try:
        res = requests.get("https://api.jamendo.com/v3.0/tracks/", params=params, headers=headers, timeout=(10, 20)).json()
        tracks = res.get("results", [])
        random.shuffle(tracks)
        for t in tracks:
            audio_url = t.get("audio") or t.get("audiodownload") or ""
            if audio_url and int(t.get("duration", 0)) >= 40:
                with requests.get(audio_url, headers=headers, stream=True, timeout=(10, 25)) as r:
                    r.raise_for_status()
                    with open("bgm.mp3", "wb") as f:
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                f.write(chunk)
                print("Downloaded suspense BGM:", t.get("name", "Cinematic Track"))
                return True
    except Exception as e:
        print("BGM fallback (voice-only):", e)
    return False

def download_dramatic_visuals(history):
    print("[4/5] Downloading fresh cinematic clips for fast-cut pacing...")
    headers = {"User-Agent": "YTShortsMovieBot/1.0 (https://github.com/Sahil261003)"}
    queries = VISUAL_QUERIES.copy()
    random.shuffle(queries)
    # Broader fallback terms in case specific queries return empty
    queries.extend(["night", "rain", "city", "traffic", "clouds", "ocean", "fire", "timelapse"])

    downloaded_files = []
    used_vid_keys = []

    for term in queries:
        if len(downloaded_files) >= 3:
            break
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"filetype:video {term}",
            "gsrnamespace": 6,
            "gsrlimit": 20,
            "prop": "videoinfo",
            "viprop": "url|size",
        }
        try:
            res = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=headers, timeout=(10, 15)).json()
        except Exception as e:
            print(f"Wikimedia query error for '{term}':", e)
            continue

        pages = list(res.get("query", {}).get("pages", {}).values())
        random.shuffle(pages)
        for p in pages:
            vid_key = f"vid_{p.get('pageid', '')}"
            vinfo = p.get("videoinfo", [{}])[0]
            vurl = vinfo.get("url", "")
            size = vinfo.get("size", 0)
            if vid_key not in history and vid_key not in used_vid_keys and vurl and 400_000 < size < 40_000_000:
                fname = f"clip_{len(downloaded_files)}.mp4"
                try:
                    start = time.time()
                    with requests.get(vurl, headers=headers, stream=True, timeout=(10, 25)) as r:
                        r.raise_for_status()
                        with open(fname, "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if time.time() - start > 35:
                                    raise TimeoutError("Clip timeout")
                                if chunk:
                                    f.write(chunk)
                    downloaded_files.append(fname)
                    used_vid_keys.append(vid_key)
                    print(f"Downloaded {fname} ({size // 1024} KB) for '{term}'")
                    break
                except Exception as e:
                    print("Skipping slow clip:", e)
                    continue

    # Last-resort fallback: generate a dark atmospheric video locally with FFmpeg so the run never fails
    if not downloaded_files:
        print("Wikimedia unavailable — generating dark atmospheric fallback background with FFmpeg...")
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x0d1117:s=1080x1920:d=15",
            "-vf", "noise=alls=12:allf=t+u",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "clip_0.mp4"
        ], check=True, timeout=30)
        downloaded_files.append("clip_0.mp4")

    return downloaded_files, used_vid_keys

def render_movie_short(clip_files, has_bgm, duration):
    print(f"[5/5] Rendering {duration:.1f}s Hindi Movie Short with captions & BGM...")
    seg_len = max(4.0, (duration / len(clip_files)) + 0.5)

    # Normalize each clip to 1080x1920 vertical dark cinematic look and concatenate
    norm_files = []
    for idx, cf in enumerate(clip_files):
        out_cf = f"norm_{idx}.mp4"
        cmd_norm = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", cf,
            "-t", f"{seg_len:.2f}",
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.14:contrast=1.12:saturation=1.10",
            "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            out_cf,
        ]
        subprocess.run(cmd_norm, check=True, timeout=90)
        norm_files.append(out_cf)

    with open("concat.txt", "w") as f:
        for nf in norm_files:
            f.write(f"file '{nf}'\n")

    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "merged_bg.mp4"],
        check=True,
        timeout=60,
    )

    has_subs = os.path.exists("captions.srt") and os.path.getsize("captions.srt") > 20
    vf_chain = "subtitles=captions.srt:force_style='Fontsize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=55'" if has_subs else "null"

    if has_bgm:
        cmd_final = [
            "ffmpeg", "-y",
            "-i", "merged_bg.mp4",
            "-i", "voice.mp3",
            "-stream_loop", "-1", "-i", "bgm.mp3",
            "-filter_complex",
            f"[0:v]{vf_chain}[v];[1:a]volume=1.35[vo];[2:a]volume=0.14[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            "final_short.mp4",
        ]
    else:
        cmd_final = [
            "ffmpeg", "-y",
            "-i", "merged_bg.mp4",
            "-i", "voice.mp3",
            "-vf", vf_chain,
            "-af", "volume=1.35",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            "final_short.mp4",
        ]

    subprocess.run(cmd_final, check=True, timeout=120)

def upload_to_youtube(title, description):
    print("Uploading Hindi Movie Short to YouTube...")
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": "24",  # Entertainment
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload("final_short.mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("Uploaded Short ID:", response["id"])

if __name__ == "__main__":
    history = load_history()
    movie_key, script, title, desc = generate_movie_script(history)
    create_hindi_voiceover(script)
    voice_duration = min(58.0, get_audio_duration("voice.mp3") + 0.6)
    has_bgm = download_suspense_bgm()
    clip_files, used_vid_keys = download_dramatic_visuals(history)
    render_movie_short(clip_files, has_bgm, voice_duration)
    upload_to_youtube(title, desc)
    history.append(movie_key)
    history.extend(used_vid_keys)
    save_history(history)
              
