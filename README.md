# 24x7 YouTube Shorts Automation (`YT-Shorts-by-Sahil`)

Automated pipeline that fetches trending Indian topics, generates viral Hinglish scripts and karaoke-style captions, renders vertical 1080×1920 HD videos, and uploads Shorts every 4 hours.

## Stack
- **Trigger:** `cron-job.org` webhook + GitHub Actions (`auto_shorts.yml`)
- **Script & Captions:** Gemini API + Edge-TTS (`hi-IN-MadhurNeural`) + `.ass` word-level subtitles
- **Visuals & Rendering:** Pexels Vertical HD API + FFmpeg
- **Publishing:** YouTube Data API v3 (`history.json` deduplication)
- 
