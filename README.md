# RS-Clip

**Turn your own or authorized YouTube videos into vertical gaming clips.**

RS-Clip is a local Windows-first desktop web app. It opens in Google Chrome, downloads a YouTube video to your computer, scans its audio for high-energy moments, lets you choose timestamps, and renders vertical MP4 clips.

## Features

- Paste a YouTube video URL and load the video locally.
- Automatic highlight suggestions based on sustained audio energy (a useful first-pass detector, not an AI guarantee).
- Choose your own timestamps and clip duration.
- Render vertical 9:16 MP4 clips with a blurred background and centered gameplay.
- Preview the source video and open the finished clips folder.
- Dark interface with an Instagram link to [@rst.siu](https://www.instagram.com/rst.siu/).
- Setup script creates a Python environment, installs dependencies, checks FFmpeg, and launches the app in Chrome.

## Windows quick start

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/ and enable **Add Python to PATH**.
2. Download this repository (Code → Download ZIP) and extract it.
3. Double-click **START_RS_CLIP.bat**. It creates the Python environment, installs the Python packages, and attempts to install FFmpeg with Windows Package Manager if FFmpeg is missing. If FFmpeg was just installed, close the window and run the launcher again so Windows can refresh PATH.
4. Paste a YouTube URL and click **Load video**.

If the automatic FFmpeg installation is unavailable, install it manually with `winget install --id Gyan.FFmpeg --exact`, then restart the launcher.

The first setup can take a few minutes. Keep the black terminal window open while RS-Clip is running. It starts a local server on your own computer and opens Chrome at http://127.0.0.1:8765.

## Manual setup

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
``

## How highlight detection works

RS-Clip extracts a low-resolution mono audio track and measures short-window RMS loudness. It ranks sustained peaks, then spaces suggestions apart so the clips are not all from the same moment. Loudness can identify reactions, action, and other energetic sections, but it cannot understand context. Review suggestions before exporting; you can add or change timestamps yourself.

## Notes

- You need a working internet connection to load a YouTube URL.
- FFmpeg must be available on PATH.
- Video processing happens locally. Your video and clips are stored in the `media/` and `clips/` folders.
- Only download or clip videos you own, have permission to use, or are otherwise authorized to process. Respect creators' rights and YouTube's terms.
- This first release focuses on recorded YouTube videos, not live-stream chat monitoring.
- RS-Clip does not promise that every suggested moment is a highlight. Always review clips before publishing.

## Troubleshooting

- **FFmpeg not found:** run `winget install --id Gyan.FFmpeg --exact`, reopen Command Prompt, then start RS-Clip again.
- **Python not found:** reinstall Python 3.11/3.12 and tick “Add Python to PATH”.
- **Video unavailable:** check that the URL opens in your browser and that the video is public or otherwise accessible to your account. Some videos may be restricted by YouTube.
- **Chrome did not open:** visit http://127.0.0.1:8765 manually.

---
Made by **RS** · Instagram: [@rst.siu](https://www.instagram.com/rst.siu/)
