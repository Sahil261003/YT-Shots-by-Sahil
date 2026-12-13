import os
import json
import time
import random
import subprocess
import requests
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HISTORY_FILE = "history.json"
SONGS_DIR = "songs"

VISUAL_QUERIES = [
    "night city traffic",
    "tokyo street night",
    "rain on window",
    "sunset clouds timelapse",
    "highway night driving",
    "full moon night sky",
    "ocean waves sunset",
    "neon city lights",
    "forest mist morning",
    "fireplace cozy night",
    "train window scenery",
    "starry night milky way",
    "clouds aerial view",
    "city skyline dusk"
]

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-500:], f)

def download_hindi_punjabi_song(history):
    print("[1/4] Fetching Hindi / Punjabi vocal song...")
    client_id = os.environ["JAMENDO_CLIENT_ID"].strip()
    headers = {"User-Agent": "YTShortsLoFiBot/1.0 (https://github.com)"}

    # 1. Search Jamendo specifically for Hindi, Punjabi & Indian vocal tracks
    indian_queries = [
        {"lang": "hi", "vocalinstrumental": "vocal"},
        {"lang": "pa", "vocalinstrumental": "vocal"},
        {"search": "hindi", "vocalinstrumental": "vocal"},
        {"search": "punjabi", "vocalinstrumental": "vocal"},
        {"fuzzytags": "bollywood", "vocalinstrumental": "vocal"},
        {"fuzzytags": "punjabi", "vocalinstrumental": "vocal"},
        {"fuzzytags": "indian", "vocalinstrumental": "vocal"},
    ]
    random.shuffle(indian_queries)

    for cfg in indian_queries:
        url = "https://api.jamendo.com/v3.0/tracks/"
        params = {
            "client_id": client_id,
            "format": "json",
            "limit": 30,
            "order": "popularity_total",
            **cfg
        }
        try:
            res = requests.get(url, params=params, headers=headers, timeout=(10, 20)).json()
        except Exception as e:
            print("Jamendo network error:", e)
            continue

        if res.get("headers", {}).get("status") != "success":
            continue

        tracks = res.get("results", [])
        random.shuffle(tracks)

        for t in tracks:
            track_id = f"jamendo_{t.get('id')}"
            audio_url = t.get("audio") or t.get("audiodownload") or ""
            duration = int(t.get("duration", 0))
            title = t.get("name", "Desi Lo-Fi Vibes")
            artist = t.get("artist_name", "")

            if track_id not in history and audio_url and duration >= 45:
                try:
                    start = time.time()
                    with requests.get(audio_url, headers=headers, stream=True, timeout=(10, 25)) as r:
                        r.raise_for_status()
                        with open("raw_song.mp3", "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if time.time() - start > 30:
                                    raise TimeoutError("Song download timeout")
                                if chunk:
                                    f.write(chunk)
                    song_label = f"{title} - {artist}" if artist else title
                    print(f"Downloaded Hindi/Punjabi Jamendo song: {song_label} ({duration}s)")
                    return track_id, song_label
                except Exception as e:
                    print("Skipping slow track:", e)
                    continue

    # 2. Fallback to songs/ folder in repo (for Hindi/Punjabi MP3s you upload from Pixabay Music)
    if os.path.exists(SONGS_DIR):
        local_songs = [
            f for f in os.listdir(SONGS_DIR)
            if f.lower().endswith((".mp3", ".m4a", ".wav", ".ogg"))
        ]
        if local_songs:
            unused = [s for s in local_songs if f"local_{s}" not in history]
            pool = unused if unused else local_songs
            chosen = random.choice(pool)
            src_path = os.path.join(SONGS_DIR, chosen)
            with open(src_path, "rb") as src, open("raw_song.mp3", "wb") as dst:
                dst.write(src.read())
            clean_name = os.path.splitext(chosen)[0].replace("_", " ").replace("-", " ")
            print(f"Loaded Hindi/Punjabi song from songs/ folder: {clean_name}")
            return f"local_{chosen}", clean_name

    raise RuntimeError("No fresh Hindi/Punjabi songs left on Jamendo. Upload Hindi/Punjabi MP3s into the songs/ folder!")

def download_aesthetic_visual(history):
    print("[2/4] Downloading fresh full-length aesthetic visual...")
    headers = {"User-Agent": "YTShortsLoFiBot/1.0 (https://github.com)"}
    queries = VISUAL_QUERIES.copy()
    random.shuffle(queries)

    for term in queries:
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"filetype:video {term}",
            "gsrnamespace": 6,
            "gsrlimit": 20,
            "prop": "videoinfo",
            "viprop": "url|size"
        }
        try:
            res = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=headers, timeout=(10, 15)).json()
        except Exception:
            continue

        pages = list(res.get("query", {}).get("pages", {}).values())
        random.shuffle(pages)
        for p in pages:
            vid_key = f"vid_{p.get('pageid', '')}"
            vinfo = p.get("videoinfo", [{}])[0]
            vurl = vinfo.get("url", "")
            size = vinfo.get("size", 0)

            if vid_key not in history and vurl and 1_500_000 < size < 25_000_000:
                try:
                    start = time.time()
                    with requests.get(vurl, headers=headers, stream=True, timeout=(10, 25)) as r:
                        r.raise_for_status()
                        with open("bg.mp4", "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if time.time() - start > 35:
                                    raise TimeoutError("Video download timeout")
                                if chunk:
                                    f.write(chunk)
                    print(f"Downloaded fresh visual ({size // 1024} KB) for '{term}'")
                    return term, vid_key
                except Exception as e:
                    print("Skipping slow video:", e)
                    continue

    raise RuntimeError("Could not download a fresh aesthetic visual clip.")

def generate_lofi_metadata(song_name, visual_mood):
    print("[3/4] Generating Hindi/Punjabi Lo-Fi title & tags with Gemini...")
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    prompt = f"""
    Create a viral YouTube Shorts title and description for an Indian 30-second Hindi or Punjabi Lo-Fi / Slowed + Reverb song edit.
    Song & Artist: {song_name}
    Visual mood: {visual_mood}

    STRICT RULES:
    - Target Indian listeners (Hindi / Punjabi Lo-Fi audience).
    - Include the song title naturally.
    - Return ONLY a single JSON object with keys:
      - "title": catchy title under 65 chars including "(Slowed + Reverb)" and 2 hashtags (#hindilofi #punjabilofi #shorts)
      - "description": 2 short late-night / monsoon / long-drive vibe lines in Hinglish or English + 8 hashtags (#hindilofi #punjabilofi #slowedandreverb #bollywoodlofi #latenightvibes #desilofi #aesthetic #shorts)
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )
    data = json.loads(response.text)
    if isinstance(data, list):
        data = data[0]

    title = str(data.get("title", f"{song_name} (Slowed + Reverb) #hindilofi #shorts"))[:95]
    desc = str(data.get("description", f"{song_name} — Slowed + Reverb. Use headphones 🎧\n\n#hindilofi #punjabilofi #slowedandreverb #shorts"))[:500]
    print("Title ready:", title)
    return title, desc

def render_slowed_reverb_short():
    print("[4/4] Applying Slowed + Reverb FX and rendering 30-sec Short...")
    audio_fx = (
        "aresample=44100,"
        "asetrate=44100*0.88,"
        "aresample=44100,"
        "aecho=0.8:0.88:55|85:0.32|0.22,"
        "afade=t=in:st=0:d=1.2,"
        "afade=t=out:st=28:d=2"
    )
    video_fx = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        "eq=brightness=-0.10:contrast=1.06:saturation=1.15"
    )

    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", "bg.mp4",
        "-ss", "25", "-stream_loop", "-1", "-i", "raw_song.mp3",
        "-vf", video_fx,
        "-af", audio_fx,
        "-map", "0:v",
        "-map", "1:a",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k",
        "-t", "30",
        "final_short.mp4"
    ]
    subprocess.run(cmd, check=True, timeout=120)

def upload_to_youtube(title, description):
    print("Uploading Hindi/Punjabi Lo-Fi Short to YouTube...")
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"]
    )
    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": "10"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload("final_short.mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("Uploaded Short ID:", response["id"])

if __name__ == "__main__":
    history = load_history()
    track_id, song_name = download_hindi_punjabi_song(history)
    visual_mood, vid_key = download_aesthetic_visual(history)
    title, desc = generate_lofi_metadata(song_name, visual_mood)
    render_slowed_reverb_short()
    upload_to_youtube(title, desc)
    history.extend([track_id, vid_key])
    save_history(history)
    
