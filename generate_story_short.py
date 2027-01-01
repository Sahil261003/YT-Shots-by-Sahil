import asyncio
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
import edge_tts
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ---------------------------------------------------------
# 1. Gemini se 4-scene story + voiceover + Character Lock
# ---------------------------------------------------------
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

prompt = """
Write a 4-scene emotional Indian visual metaphor story for a YouTube Short (like "log kya kahenge", parents' sacrifices, or quiet self-belief).
Return ONLY valid JSON with this exact format:
{
  "title": "Short catchy Hinglish title #shorts",
  "description": "2-line emotional Hinglish description with 5 relevant hashtags",
  "voiceover": "Full heartfelt Hindi narration in Devanagari script (around 45-55 words total, takes ~20-24 seconds to speak slowly).",
  "character_lock": "Exact character appearance and outfit to repeat in every prompt",
  "scenes": [
    "Detailed 2D textured hand-drawn Indian storybook art prompt for scene 1",
    "Detailed 2D textured hand-drawn Indian storybook art prompt for scene 2",
    "Detailed 2D textured hand-drawn Indian storybook art prompt for scene 3",
    "Detailed 2D textured hand-drawn Indian storybook art prompt for scene 4"
  ]
}
"""

response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=prompt,
    config={"response_mime_type": "application/json"},
)
data = json.loads(response.text)

print("Title:", data["title"])
print("Voiceover:", data["voiceover"])

with open("metadata.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

# ---------------------------------------------------------
# 2. Free Hindi Voiceover generate karo (edge-tts)
# ---------------------------------------------------------
async def make_voiceover(text, out_path="voice.mp3"):
    # Hindi Male: hi-IN-MadhurNeural | Hindi Female: hi-IN-SwaraNeural
    communicate = edge_tts.Communicate(text, "hi-IN-MadhurNeural", rate="-5%")
    await communicate.save(out_path)

asyncio.run(make_voiceover(data["voiceover"]))

# Audio ki exact duration nikalo taaki 4 scenes barabar match hon
dur_out = subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", "voice.mp3"
]).decode().strip()
total_duration = max(float(dur_out) + 1.5, 20.0)
scene_duration = total_duration / 4.0
print(f"Total video duration: {total_duration:.1f}s ({scene_duration:.1f}s per scene)")

# ---------------------------------------------------------
# 3. Pollinations.ai se 4 consistent 9:16 images download karo (with Retry & Delay)
# ---------------------------------------------------------
os.makedirs("frames", exist_ok=True)
style = (
    "2D textured hand-drawn Indian storybook animation, warm earthy terracotta "
    "and deep blue palette, soft paper-grain texture, cinematic lighting, no text"
)

for idx, scene in enumerate(data["scenes"], start=1):
    full_prompt = f"{style}. {data['character_lock']}. {scene}"
    encoded = urllib.parse.quote(full_prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&nologo=true&seed=42"
    img_path = f"frames/scene_{idx}.jpg"
    print(f"Downloading Scene {idx}...")

    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=90) as resp, open(img_path, "wb") as out:
                out.write(resp.read())
            break
        except Exception as e:
            print(f"Attempt {attempt+1} failed for Scene {idx}: {e}. Retrying in 15s...")
            time.sleep(15)
    else:
        raise RuntimeError(f"Failed to download Scene {idx} after 3 attempts.")

    # Har image ke beech 12s gap taaki Pollinations rate-limit na kare
    if idx < 4:
        time.sleep(12)

# ---------------------------------------------------------
# 4. FFmpeg se har image ko smooth zoom-in clip mein badlo
# ---------------------------------------------------------
fps = 25
frames_per_scene = int(scene_duration * fps)
clips = []

for idx in range(1, 5):
    clip_path = f"frames/clip_{idx}.mp4"
    fade_out_start = max(scene_duration - 0.6, 0.5)
    vf = (
        "scale=2160:3840,"
        f"zoompan=z='min(zoom+0.0010,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames_per_scene}:s=1080x1920:fps={fps},"
        f"fade=t=in:st=0:d=0.6,fade=t=out:st={fade_out_start:.2f}:d=0.6"
    )
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", f"frames/scene_{idx}.jpg",
        "-vf", vf, "-t", f"{scene_duration:.2f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", clip_path
    ], check=True)
    clips.append(clip_path)

with open("concat.txt", "w") as f:
    for c in clips:
        f.write(f"file '{c}'\n")

# Video clips jodo
subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
    "-c", "copy", "video_only.mp4"
], check=True)

# Voiceover merge karo (output.mp4)
subprocess.run([
    "ffmpeg", "-y", "-i", "video_only.mp4", "-i", "voice.mp3",
    "-c:v", "copy", "-c:a", "aac", "-shortest", "output.mp4"
], check=True)

print("Done! output.mp4 with Hindi voiceover is ready.")

# ---------------------------------------------------------
# 5. Direct YouTube Shorts Upload (optional—uses existing Secrets)
# ---------------------------------------------------------
if all(k in os.environ for k in ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"]):
    print("Uploading to YouTube Shorts...")
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": data["title"][:95],
            "description": data["description"],
            "tags": ["shorts", "hindi", "story", "motivation", "emotional"],
            "categoryId": "22",
        },
        "status": {
            # Pehle 'private' rakha hai taaki aap check kar sako; baad mein 'public' kar dena
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload("output.mp4", chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    res = request.execute()
    print(f"Uploaded! Video ID: {res['id']}")
else:
    print("YouTube secrets not set—skipping upload, video saved as Artifact.")
