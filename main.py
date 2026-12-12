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
REGION_CODE = "IN"
LANGUAGE = "hinglish"
VOICE = "hi-IN-MadhurNeural"

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-200:], f)

def get_trending_topic(history):
    print("[1/6] Fetching trending topics...")
    url = "https://www.googleapis.com/youtube/v3/videos"
    params = {
        "part": "snippet",
        "chart": "mostPopular",
        "regionCode": REGION_CODE,
        "maxResults": 25,
        "key": os.environ["YT_API_KEY"]
    }
    res = requests.get(url, params=params, timeout=(10, 20)).json()
    for item in res.get("items", []):
        vid_id = item["id"]
        if vid_id not in history:
            snippet = item["snippet"]
            return vid_id, snippet["title"], snippet.get("description", "")[:500]
    raise RuntimeError("No fresh trending topics found.")

def generate_script(trend_title, trend_desc):
    print("[2/6] Generating Hinglish script with Gemini...")
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    prompt = f"""
    A video is currently trending on YouTube in India:
    Title: {trend_title}
    Context: {trend_desc}

    Write an original, high-retention 40-second YouTube Shorts narration script reacting to or explaining why this topic is trending.
    STRICT RULES:
    - Write "narration" and "title" in conversational, punchy Hinglish (Hindi words written in English/Roman alphabet, e.g. "Doston, aaj internet par ye video aag laga raha hai...").
    - Start with a strong 3-second hook in the first sentence.
    - "narration" MUST be under 85 words (around 450 characters max) so it finishes in under 45 seconds.
    Return ONLY a single JSON object with keys:
    - "title": catchy Hinglish Short title under 60 chars with 2 hashtags
    - "search_query": 2-word English topic keyword for stock footage (e.g. "city night", "cricket stadium", "technology screen", "space earth")
    - "narration": plain spoken text only (no stage directions, emojis, or brackets, max 85 words)
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )
    data = json.loads(response.text)
    if isinstance(data, list):
        data = data[0]

    words = str(data.get("narration", "")).split()[:85]
    data["narration"] = " ".join(words)[:550]
    data["title"] = str(data.get("title", trend_title))[:95]
    data["search_query"] = str(data.get("search_query", "abstract animation"))[:40]
    print(f"Script ready ({len(words)} words): {data['title']}")
    return data

def format_ass_time(ticks):
    total_sec = max(0.0, ticks / 10_000_000.0)
    hrs = int(total_sec // 3600)
    mins = int((total_sec % 3600) // 60)
    secs = total_sec % 60
    return f"{hrs}:{mins:02d}:{secs:05.2f}"

def build_ass_subtitles(word_events, fallback_text):
    # Viral Shorts style: bold white text, thick black outline, active spoken word pops in gold (#00D7FF in BGR)
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,DejaVu Sans,84,&H00FFFFFF,&H0000D7FF,&H00000000,&H99000000,-1,0,0,0,100,100,1,0,1,8,3,2,60,60,470,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    if word_events:
        chunk_size = 3
        for i in range(0, len(word_events), chunk_size):
            chunk = word_events[i:i + chunk_size]
            next_chunk_start = (
                word_events[i + chunk_size]["offset"]
                if i + chunk_size < len(word_events)
                else chunk[-1]["offset"] + chunk[-1]["duration"] + 1_200_000
            )
            # Create one sub-event per spoken word in the 3-word phrase so the active word highlights dynamically
            for active_idx, w in enumerate(chunk):
                w_start = w["offset"]
                w_end = (
                    chunk[active_idx + 1]["offset"]
                    if active_idx + 1 < len(chunk)
                    else next_chunk_start
                )
                if w_end <= w_start:
                    w_end = w_start + 1_500_000

                styled_words = []
                for idx, item in enumerate(chunk):
                    word_upper = item["text"].upper().replace("{", "").replace("}", "")
                    if idx == active_idx:
                        # Active word: neon gold highlight + punchy scale-in pop
                        styled_words.append(
                            r"{\c&H00D7FF&\fscx114\fscy114\t(0,90,\fscx103\fscy103)}"
                            + word_upper
                            + r"{\c&HFFFFFF&\fscx100\fscy100}"
                        )
                    else:
                        styled_words.append(word_upper)

                phrase_text = " ".join(styled_words)
                lines.append(
                    f"Dialogue: 0,{format_ass_time(w_start)},{format_ass_time(w_end)},Viral,,0,0,0,,{phrase_text}"
                )
    else:
        words = fallback_text.split()
        chunk_size = 3
        for i in range(0, len(words), chunk_size):
            start_s = i * 0.42
            end_s = min((i + chunk_size) * 0.42, 58.0)
            phrase = r"{\fscx112\fscy112\t(0,100,\fscx100\fscy100)}" + " ".join(words[i:i + chunk_size]).upper()
            lines.append(
                f"Dialogue: 0,0:{int(start_s//60):02d}:{start_s%60:05.2f},0:{int(end_s//60):02d}:{end_s%60:05.2f},Viral,,0,0,0,,{phrase}"
            )

    with open("captions.ass", "w", encoding="utf-8") as f:
        f.write(header + "\n".join(lines) + "\n")
    print(f"Generated {len(lines)} dynamic viral caption frames.")

async def make_voiceover_and_captions(text):
    print(f"[3/6] Generating Hinglish voiceover & dynamic captions ({VOICE})...")
    communicate = edge_tts.Communicate(text, voice=VOICE, rate="+8%")
    word_events = []
    with open("voice.mp3", "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                word_events.append({
                    "offset": chunk["offset"],
                    "duration": chunk["duration"],
                    "text": chunk["text"]
                })
    build_ass_subtitles(word_events, text)

def download_bg_video(query):
    print("[4/6] Downloading background clip...")
    headers = {"User-Agent": "YTShortsAutoBot/1.0 (https://github.com)"}
    for term in [query, "abstract animation", "earth space", "city timelapse"]:
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"filetype:video {term}",
            "gsrnamespace": 6,
            "gsrlimit": 10,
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
            vinfo = p.get("videoinfo", [{}])[0]
            vurl = vinfo.get("url", "")
            size = vinfo.get("size", 0)
            if vurl and 400_000 < size < 15_000_000:
                try:
                    start = time.time()
                    with requests.get(vurl, headers=headers, stream=True, timeout=(10, 15)) as r:
                        r.raise_for_status()
                        with open("bg.mp4", "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if time.time() - start > 30:
                                    raise TimeoutError("Download took longer than 30s")
                                if chunk:
                                    f.write(chunk)
                    print(f"Downloaded clip ({size // 1024} KB)")
                    return
                except Exception as e:
                    print("Skipping slow clip:", e)
                    continue
    raise RuntimeError("Could not download a fast background video.")

def download_bg_music():
    print("[5/6] Downloading subtle background music...")
    headers = {"User-Agent": "YTShortsAutoBot/1.0 (https://github.com)"}
    for term in ["ambient instrumental", "electronic beat loop", "piano background music"]:
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"filetype:audio {term}",
            "gsrnamespace": 6,
            "gsrlimit": 10,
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
            vinfo = p.get("videoinfo", [{}])[0]
            aurl = vinfo.get("url", "")
            size = vinfo.get("size", 0)
            if aurl and 150_000 < size < 8_000_000 and not aurl.lower().endswith(".mid"):
                try:
                    start = time.time()
                    with requests.get(aurl, headers=headers, stream=True, timeout=(10, 15)) as r:
                        r.raise_for_status()
                        with open("bgm.audio", "wb") as f:
                            for chunk in r.iter_content(chunk_size=65536):
                                if time.time() - start > 20:
                                    raise TimeoutError("Music download timeout")
                                if chunk:
                                    f.write(chunk)
                    print(f"Downloaded background music ({size // 1024} KB)")
                    return True
                except Exception as e:
                    print("Skipping slow audio:", e)
                    continue
    print("No background music found; proceeding with clean voiceover.")
    return False

def render_short(has_bgm):
    print("[6/6] Rendering Short with viral captions & audio mix...")
    vf_chain = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.10,ass=captions.ass"
    if has_bgm:
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", "bg.mp4",
            "-i", "voice.mp3",
            "-stream_loop", "-1", "-i", "bgm.audio",
            "-filter_complex", "[2:a]volume=0.14[bgm];[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v",
            "-map", "[aout]",
            "-vf", vf_chain,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
            "-c:a", "aac", "-b:a", "128k",
            "-t", "58",
            "-shortest", "final_short.mp4"
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", "bg.mp4",
            "-i", "voice.mp3",
            "-vf", vf_chain,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
            "-c:a", "aac", "-b:a", "128k",
            "-t", "58",
            "-shortest", "final_short.mp4"
        ]
    subprocess.run(cmd, check=True, timeout=120)

def upload_to_youtube(title):
    print("Uploading Short to YouTube...")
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
            "description": f"{title}\n\n#Shorts #Trending",
            "categoryId": "22"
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
    vid_id, trend_title, trend_desc = get_trending_topic(history)
    print("Trending topic:", trend_title)
    data = generate_script(trend_title, trend_desc)
    asyncio.run(make_voiceover_and_captions(data["narration"]))
    download_bg_video(data["search_query"])
    has_bgm = download_bg_music()
    render_short(has_bgm)
    upload_to_youtube(data["title"])
    history.append(vid_id)
    save_history(history)
                        
