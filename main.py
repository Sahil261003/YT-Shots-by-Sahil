import os
import json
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

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history[-200:], f)

def get_trending_topic(history):
    url = "https://www.googleapis.com/youtube/v3/videos"
    params = {
        "part": "snippet",
        "chart": "mostPopular",
        "regionCode": REGION_CODE,
        "maxResults": 25,
        "key": os.environ["YT_API_KEY"]
    }
    res = requests.get(url, params=params, timeout=20).json()
    for item in res.get("items", []):
        vid_id = item["id"]
        if vid_id not in history:
            snippet = item["snippet"]
            return vid_id, snippet["title"], snippet.get("description", "")[:500]
    raise RuntimeError("No fresh trending topics found.")

def generate_script(trend_title, trend_desc):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    A video is currently trending on YouTube in India:
    Title: {trend_title}
    Context: {trend_desc}

    Write an original, high-retention 45-second YouTube Shorts narration script reacting to or explaining why this topic is trending.
    Return ONLY valid JSON with keys:
    - "title": catchy Short title under 60 chars with 2 hashtags
    - "search_query": 2-word topic keyword (e.g. "city night", "cricket stadium", "technology screen", "space earth")
    - "narration": plain spoken text only (no stage directions, emojis, or brackets, ~95 words)
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )
    return json.loads(response.text)

async def make_voiceover(text):
    communicate = edge_tts.Communicate(text, voice="en-IN-PrabhatNeural", rate="+10%")
    await communicate.save("voice.mp3")

def download_bg_video(query):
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
        res = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=headers, timeout=20).json()
        pages = list(res.get("query", {}).get("pages", {}).values())
        random.shuffle(pages)
        for p in pages:
            vinfo = p.get("videoinfo", [{}])[0]
            vurl = vinfo.get("url", "")
            size = vinfo.get("size", 0)
            if vurl and 500_000 < size < 40_000_000:
                vid_data = requests.get(vurl, headers=headers, timeout=40).content
                with open("bg.mp4", "wb") as f:
                    f.write(vid_data)
                return
    raise RuntimeError("Could not download background video.")

def render_short():
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", "bg.mp4",
        "-i", "voice.mp3",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.05",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", "final_short.mp4"
    ]
    subprocess.run(cmd, check=True)

def upload_to_youtube(title):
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
    asyncio.run(make_voiceover(data["narration"]))
    download_bg_video(data["search_query"])
    render_short()
    upload_to_youtube(data["title"])
    history.append(vid_id)
    save_history(history)
  
