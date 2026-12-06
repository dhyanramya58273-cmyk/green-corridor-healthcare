# Local Traffic Videos (`videos/`)

This directory is preserved in Git so the FastAPI backend can discover local recorded traffic footage at runtime without committing large or restricted media files.

## 1. Supported Video Formats
- `.mp4` (recommended)
- `.avi`
- `.mov`
- `.mkv`
- `.webm`
- `.m4v`

## 2. Recommended Specifications
- **Resolution:** `720p` (`1280x720`, H.264) for fast CPU inference and low memory usage
- **Frame Rate:** `15–20 FPS`
- **Audio:** Not required (audio tracks can be stripped with `-an`)

## 3. How to Add & Assign Traffic Videos
1. Obtain road-traffic video clips that **you have legal permission or a valid license to use** (for example, royalty-free Pexels traffic clips or your own recorded test footage).
2. Place the video files directly inside this `videos/` directory.
3. Start the server (`python run_server.py`), sign in to the **Officer Dashboard** (`/`), open **Junction Control**, select a junction and approach (`North`, `South`, `East`, `West`), and choose the video file from the **Demo footage assignment** dropdown.

## 4. Important Notices
- **Not Live CCTV:** All videos processed from this folder are **recorded demonstration footage**, never live municipal CCTV streams.
- **No Videos Configured:** If this directory contains no video files, the system still starts normally, displays **"No camera footage configured"** in Junction Control, and never fabricates vehicle counts or queue predictions.
- **Licensing Responsibility:** Users must ensure they hold appropriate rights/permission for any videos they place in this directory. All video extensions above are excluded by `.gitignore` so local media is not accidentally pushed to GitHub.
