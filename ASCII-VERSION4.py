# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Kisada Kala 
# Licensed under the MIT License. See LICENSE file for details.

import time
import sys
import os
import re
import cv2
import numpy as np
import msvcrt

# Enable ANSI escape codes in Windows CMD/PowerShell
os.system("")

ASCII_CHARS = np.array(list(" .:-=+*#%@"))
ANSI_ESCAPE_RE = re.compile(r'\033\[[0-9;]*m')


def kbhit():
    return msvcrt.kbhit()


def getch():
    ch = msvcrt.getch()
    if ch in (b'\x00', b'\xe0'):
        arrow = msvcrt.getch()
        if arrow == b'K':
            return 'LEFT'
        elif arrow == b'M':
            return 'RIGHT'
        return ''
    return ch.decode('utf-8', errors='ignore')


def build_ascii_frames_color(input_video, target_fps=24, columns=80):
    video = cv2.VideoCapture(input_video)
    if not video.isOpened():
        raise FileNotFoundError(f"Could not open video: {input_video}")

    video_fps = video.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(video_fps / target_fps))

    raw_index = 0
    ascii_frames = []

    while True:
        if raw_index % step == 0:
            success, frame = video.read()
            if not success:
                break

            orig_h, orig_w = frame.shape[:2]
            rows = max(1, int(orig_h * (columns / orig_w) * 0.55))

            small_bgr = cv2.resize(frame, (columns, rows), interpolation=cv2.INTER_AREA)
            small_rgb = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2RGB)
            gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)

            indices = (gray.astype(np.uint16) * (len(ASCII_CHARS) - 1)) // 255
            char_grid = ASCII_CHARS[indices]

            lines = []
            for r in range(rows):
                line_parts = []
                last_color = None
                row_chars = char_grid[r]
                row_colors = small_rgb[r]
                for c in range(columns):
                    ch = row_chars[c]
                    if ch == ' ':
                        if last_color is not None:
                            line_parts.append("\033[0m ")
                            last_color = None
                        else:
                            line_parts.append(" ")
                    else:
                        rgb = (int(row_colors[c, 0]), int(row_colors[c, 1]), int(row_colors[c, 2]))
                        if rgb != last_color:
                            line_parts.append(f"\033[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{ch}")
                            last_color = rgb
                        else:
                            line_parts.append(ch)
                lines.append("".join(line_parts) + "\033[0m")

            ascii_frames.append("\n".join(lines) + "\n")
            if len(ascii_frames) % 100 == 0:
                print(f"\rLoading frames into RAM: {len(ascii_frames)}...", end="", flush=True)
        else:
            if not video.grab():
                break
        raw_index += 1

    video.release()
    print(f"\nDone! {len(ascii_frames)} frames loaded in RAM.")
    return ascii_frames


def play_ascii_video(frames_data, frame_rate=24):
    total_frames = len(frames_data)
    if total_frames == 0:
        print("No frames to play.")
        return

    os.system('cls' if os.name == 'nt' else 'clear')

    idx = 0
    paused = False
    color_mode = True

    while idx < total_frames:
        start_time = time.time()

        frame_output = frames_data[idx] if color_mode else ANSI_ESCAPE_RE.sub('', frames_data[idx])

        state_icon = "PAUSED " if paused else "PLAYING"
        mode_label = "COLOR" if color_mode else "MONO "
        cur_sec = int(idx / frame_rate)
        tot_sec = int(total_frames / frame_rate)
        status = (
            f"\033[0m[{state_icon} | {mode_label}] Frame: {idx + 1}/{total_frames} "
            f"({cur_sec // 60:02d}:{cur_sec % 60:02d} / {tot_sec // 60:02d}:{tot_sec % 60:02d}) "
            f"| Speed: {frame_rate:.1f} fps   \n"
            f"Controls: [Space] Pause/Play | [C] Color/Mono | [<- / ->] -/+ 5s | [+/-] Speed | [R] Restart | [Q] Quit   "
        )

        sys.stdout.write("\033[H" + frame_output + status)
        sys.stdout.flush()

        while paused or (time.time() - start_time < 1.0 / frame_rate):
            if kbhit():
                key = getch()
                if key == ' ':
                    paused = not paused
                    break
                elif key.lower() == 'c':
                    color_mode = not color_mode
                    break
                elif key == 'LEFT':
                    idx = max(0, idx - int(frame_rate * 5))
                    break
                elif key == 'RIGHT':
                    idx = min(total_frames - 1, idx + int(frame_rate * 5))
                    break
                elif key in ('+', '='):
                    frame_rate = min(frame_rate * 1.25, 60)
                    break
                elif key in ('-', '_'):
                    frame_rate = max(frame_rate / 1.25, 1)
                    break
                elif key.lower() == 'r':
                    idx = 0
                    paused = False
                    break
                elif key.lower() == 'q':
                    print("\033[0m\n\nQuitting...")
                    return
            time.sleep(0.01)

        if not paused:
            idx += 1

    print("\033[0m\n\nPlayback finished!")


def main():
    if len(sys.argv) < 2:
        raise FileNotFoundError("Please provide the path to the video file")

    input_video = sys.argv[1]
    frames = build_ascii_frames_color(input_video, target_fps=24, columns=80)
    play_ascii_video(frames, frame_rate=24)


if __name__ == "__main__":
    main()
