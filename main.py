import os
import json
import time
import random
import asyncio
import urllib.parse
import subprocess
import requests
import edge_tts
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HISTORY_FILE = "history.json"

# Distinct cartoon & superhero voice styles using pitch & speed
VOICE_PROFILES = [
    ("hi-IN-MadhurNeural", "Deep Superhero", "-15Hz", "+2%"),
    ("hi-IN-MadhurNeural", "Fast Comic Narrator", "+0Hz", "+10%"),
    ("hi-IN-SwaraNeural", "Energetic Cartoon Kid", "+25Hz", "+8%"),
    ("hi-IN-SwaraNeural", "Bold Heroine", "-5Hz", "+4%"),
]

STORY_THEMES = [
    "an Indian street superhero with lightning powers fighting a shadow villain in a neon city",
    "a funny cartoon cat and dog detective duo solving a midnight mystery",
    "a young space ranger discovering a secret portal on Mars in comic-book style",
    "a futuristic robotic ninja protecting a glowing cyberpunk village",
    "a tiny cartoon dragon learning to control fire in a magical forest",
    "a masked comic-book vigilante stopping a runaway glowing train at night",
    "a clever cartoon monkey inventor building a flying scooter to beat a greedy villain",
    "a superhero kid who can freeze time for 10 seconds during a city bank heist",
]

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-500:], f)

def generate_comic_script(history):
    print("[1/5] Generating unique Hindi Comic/Cartoon story with Gemini...")
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    theme = random.choice(STORY_THEMES)
    recent_titles = [h.replace("comic_", "") for h in history if h.startswith("comic_")][-40:]

    prompt = f"""
    You are a viral Indian YouTube Shorts creator making original animated comic-book / cartoon mini-stories in Hindi.
    Theme: {theme}
    Do NOT repeat any of these previous story slugs: {recent_titles}

    Create a fresh, exciting 40-to-45-second story (no copyrighted Marvel/DC/Disney character names).
    Write the spoken narration in natural everyday Hindi (Devanagari script) so Hindi TTS pronounces every word clearly.

    Return ONLY a single JSON object with keys:
    - "story_key": short English slug (e.g., "neon_lightning_hero")
    - "script": 85 to 105 words of gripping spoken Hindi narration with clean punctuation (hook -> action/conflict -> twist ending -> quick CTA "पार्ट 2 के लिए सब्सक्राइब करें!")
    - "panels": array of EXACTLY 4 concise English image prompts (12-18 words each) describing 4 sequential comic-book scenes matching the story (vibrant lighting, bold outlines, graphic novel / cartoon style, no text in image)
    - "title": viral Hinglish YouTube Short title under 70 chars (e.g., "जब उसे मिली बिजली की शक्ति ⚡ | Superhero Comic in Hindi #shorts")
    - "description": 2 short lines + hashtags (#hindicartoon #superhero #comic #animation #hindistories #shorts)
    """

    response = None
    for model_name in ["gemini-3.5-flash-lite", "gemini-2.5-flash"]:
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={"response_mime_type": "application/json"},
                )
                break
            except Exception as e:
                print(f"Gemini retry ({model_name}, attempt {attempt+1}): {e}")
                time.sleep(5)
        if response:
            break

    if not response:
        raise RuntimeError("All Gemini models temporarily unavailable.")

    data = json.loads(response.text)
    if isinstance(data, list):
        data = data[0]

    story_key = "comic_" + str(data.get("story_key", f"story_{int(time.time())}")).lower().replace(" ", "_")
    script = str(data.get("script", "")).strip()
    panels = data.get("panels", [])
    title = str(data.get("title", "Superhero Comic Story in Hindi ⚡ #shorts"))[:95]
    desc = str(data.get("description", "Original animated comic story in Hindi!\n\n#hindicartoon #superhero #comic #shorts"))[:500]

    if not script or len(panels) < 1:
        raise RuntimeError("Gemini returned empty script or missing panels.")

    panels = panels[:4]
    print(f"Story ready: {story_key} | Title: {title}")
    return story_key, script, panels, title, desc

async def _synthesize_voice(script_text, voice_id, rate, pitch):
    communicate = edge_tts.Communicate(script_text, voice_id, rate=rate, pitch=pitch)
    await communicate.save("voice.mp3")

def create_character_voiceover(script_text):
    voice_id, style, pitch, rate = random.choice(VOICE_PROFILES)
    print(f"[2/5] Generating '{style}' Hindi voiceover ({voice_id}, pitch={pitch}, rate={rate})...")
    asyncio.run(_synthesize_voice(script_text, voice_id, rate, pitch))
    if not os.path.exists("voice.mp3") or os.path.getsize("voice.mp3") < 5000:
        raise RuntimeError("Voiceover generation failed.")

def get_audio_duration(filepath):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        filepath,
    ]
    return float(subprocess.check_output(cmd).decode().strip())

def download_action_bgm():
    print("[3/5] Fetching action/cinematic BGM from Jamendo...")
    client_id = os.environ["JAMENDO_CLIENT_ID"].strip()
    headers = {"User-Agent": "YTShortsComicBot/1.0"}
    params = {
        "client_id": client_id,
        "format": "json",
        "limit": 20,
        "vocalinstrumental": "instrumental",
        "fuzzytags": random.choice(["action", "electronic", "cinematic", "epic"]),
        "order": "popularity_total",
    }
    try:
        res = requests.get("https://api.jamendo.com/v3.0/tracks/", params=params, headers=headers, timeout=(10, 20)).json()
        tracks = res.get("results", [])
        random.shuffle(tracks)
        for t in tracks:
            audio_url = t.get("audio") or t.get("audiodownload") or ""
            if audio_url and int(t.get("duration", 0)) >= 35:
                try:
                    with requests.get(audio_url, headers=headers, stream=True, timeout=(10, 25)) as r:
                        r.raise_for_status()
                        with open("bgm.mp3", "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if chunk:
                                    f.write(chunk)
                    print("Downloaded BGM:", t.get("name", "Action Track"))
                    return True
                except Exception:
                    continue
    except Exception as e:
        print("BGM fallback (voice-only):", e)
    return False

def generate_comic_panels(panel_prompts):
    print("[4/5] Generating 4 vertical comic-book panels...")
    panel_files = []
    for idx, p in enumerate(panel_prompts):
        styled_prompt = (
            f"comic book panel illustration, vibrant colors, bold ink outlines, "
            f"dynamic action pose, dramatic lighting, {p}, no text, no speech bubbles, no watermark"
        )
        encoded = urllib.parse.quote(styled_prompt)
        seed = random.randint(1, 999999)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&nologo=true&seed={seed}"
        fname = f"panel_{idx}.jpg"
        try:
            r = requests.get(url, timeout=45)
            r.raise_for_status()
            if len(r.content) > 15000:
                with open(fname, "wb") as f:
                    f.write(r.content)
                panel_files.append(fname)
                print(f"Generated {fname} ({len(r.content) // 1024} KB)")
            else:
                print(f"Panel {idx} too small, skipping.")
        except Exception as e:
            print(f"Panel {idx} generation failed:", e)

    if not panel_files:
        print("Image service busy — generating colorful comic fallback background...")
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x16213e:s=1080x1920:d=1",
            "-frames:v", "1", "panel_0.jpg"
        ], check=True)
        panel_files.append("panel_0.jpg")

    return panel_files

def render_motion_comic(panel_files, has_bgm, duration):
    print(f"[5/5] Rendering clean {duration:.1f}s Motion Comic Short (no captions)...")
    fps = 25
    seg_dur = duration / len(panel_files)
    seg_frames = max(25, int(seg_dur * fps))

    seg_videos = []
    for idx, pf in enumerate(panel_files):
        out_vid = f"seg_{idx}.mp4"
        zoom_expr = "min(zoom+0.0012,1.25)" if idx % 2 == 0 else "if(lte(zoom,1.0),1.22,max(1.001,zoom-0.0012))"
        vf = (
            f"scale=1200:2133:force_original_aspect_ratio=increase,crop=1200:2133,"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={seg_frames}:s=1080x1920:fps={fps},"
            f"eq=contrast=1.08:saturation=1.18"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", pf,
            "-vf", vf,
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            out_vid
        ], check=True, timeout=90)
        seg_videos.append(out_vid)

    with open("concat.txt", "w") as f:
        for sv in seg_videos:
            f.write(f"file '{sv}'\n")

    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "merged_comic.mp4"],
        check=True, timeout=60
    )

    if has_bgm:
        cmd_final = [
            "ffmpeg", "-y",
            "-i", "merged_comic.mp4",
            "-i", "voice.mp3",
            "-stream_loop", "-1", "-i", "bgm.mp3",
            "-filter_complex",
            "[1:a]volume=1.35[vo];[2:a]volume=0.14[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            "final_short.mp4",
        ]
    else:
        cmd_final = [
            "ffmpeg", "-y",
            "-i", "merged_comic.mp4",
            "-i", "voice.mp3",
            "-af", "volume=1.35",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            "final_short.mp4",
        ]

    subprocess.run(cmd_final, check=True, timeout=120)

def upload_to_youtube(title, description):
    print("Uploading Comic Short to YouTube...")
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
            "categoryId": "24",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload("final_short.mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("Uploaded Comic Short ID:", response["id"])

if __name__ == "__main__":
    history = load_history()
    story_key, script, panels, title, desc = generate_comic_script(history)
    create_character_voiceover(script)
    voice_duration = min(58.0, get_audio_duration("voice.mp3") + 0.6)
    has_bgm = download_action_bgm()
    panel_files = generate_comic_panels(panels)
    render_motion_comic(panel_files, has_bgm, voice_duration)
    upload_to_youtube(title, desc)
    history.append(story_key)
    save_history(history)
