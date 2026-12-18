# ASCII Video Player

A lightweight terminal-based video player in Python using OpenCV and NumPy to render videos as ASCII art with optional ANSI color. Built and tested on Windows (`cmd.exe`) with low RAM usage (~144 MB while playing)

## Features
- Color and monochrome ANSI rendering directly in the terminal
- Interactive playback controls (pause/play, seek, speed adjustment, restart)
- Pre-buffers low-resolution frames into RAM (`target_fps=24`, `columns=80` by default)
- Note: No audio support yet; Windows-only keyboard input (`msvcrt`) for now

## Requirements
- Python 3
- `opencv-python`
- `numpy`
- Windows (`cmd.exe` / PowerShell) — uses `msvcrt` for keyboard controls

Install dependencies:
```bash
pip install opencv-python numpy
```

## Development & Test Hardware
Developed and benchmarked on a Lenovo ThinkPad L460 (20FV) I3-6100U 4GB DDR3L windows 10

## Usage
```bash
python ASCII-VERSION4.py "path/to/video.mp4"
```

## Controls
- Space Pause / Play 
- C Toggle Color / Monochrome
- Left / Right Seek -5s / +5s
- + / - Adjust playback speed
- R Restart
- Q Quit

## Resolution & Aspect Ratio

If you want a sharper image and your terminal window can hold it without wrapping lines, edit columns=80 inside main():

- 16:9 widescreen: ~80 × 24 characters

- 4:3 video: ~80 × 30–33 characters (leave room for the status and control lines so the console doesn't scroll)

## License

- MIT License — see [LICENSE](LICENSE) for details.
