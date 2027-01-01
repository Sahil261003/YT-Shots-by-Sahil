import json
import os
import subprocess
import urllib.parse
import urllib.request
from google import genai

# 1. Gemini se 4-scene story + Character Lock lo
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

prompt = """
Write a 4-scene emotional Indian visual metaphor story for a 24-second YouTube Short (like "log kya kahenge" or parents' sacrifices).
Return ONLY valid JSON with this exact format:
{
  "title": "Short catchy Hinglish title #shorts",
  "punchline": "One short emotional Hinglish line (max 12 words)",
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
print("Punchline:", data["punchline"])

# Save metadata for YouTube upload script / reference
with open("metadata.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

# 2. Pollinations.ai se 4 consistent 9:16 images download karo (100% Free)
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
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=90) as resp, open(img_path, "wb") as out:
        out.write(resp.read())

# 3. FFmpeg se har image ko 6-second smooth zoom-in clip mein badlo
clips = []
for idx in range(1, 5):
    clip_path = f"frames/clip_{idx}.mp4"
    # Zoom-in effect (Ken Burns) at 25fps -> 6 seconds (150 frames)
    vf = (
        "scale=2160:3840,"
        "zoompan=z='min(zoom+0.0012,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        "d=150:s=1080x1920:fps=25,"
        "fade=t=in:st=0:d=0.6,fade=t=out:st=5.4:d=0.6"
    )
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", f"frames/scene_{idx}.jpg",
        "-vf", vf, "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        clip_path
    ], check=True)
    clips.append(clip_path)

# 4. Saare 4 clips ko jodo (24 sec final video)
with open("concat.txt", "w") as f:
    for c in clips:
        f.write(f"file '{c}'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
    "-c", "copy", "output.mp4"
], check=True)

print("Done! output.mp4 ready.")
