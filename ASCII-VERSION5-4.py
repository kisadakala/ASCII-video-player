# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Kisada Kala
# Licensed under the MIT License. See LICENSE file for details.

import atexit
import hashlib
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import time
import tty
import cv2
import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

ASCII_CHARS = np.array(list(" .:-=+*#%@"))
ANSI_ESCAPE_RE = re.compile(r'\033\[[0-9;]*m')

try:
    import pygame
    HAS_PYGAME = True
except ImportError:
    HAS_PYGAME = False


class _TermiosState:
    def __init__(self):
        self.fd = None
        self.old = None
        self.active = False

    def enable(self):
        if self.active or not sys.stdin.isatty():
            return
        self.fd = sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        self.active = True

    def restore(self):
        if not self.active or self.fd is None or self.old is None:
            return
        try:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)
        except Exception:
            pass
        self.active = False


_TERM = _TermiosState()


def kbhit():
    _TERM.enable()
    if not _TERM.active:
        return False
    rlist, _, _ = select.select([sys.stdin], [], [], 0)
    return bool(rlist)


def getch():
    _TERM.enable()
    if not _TERM.active:
        return ''
    ch = os.read(_TERM.fd, 1)
    if ch == b'\x1b':
        rlist, _, _ = select.select([sys.stdin], [], [], 0.05)
        if rlist:
            seq = os.read(_TERM.fd, 2)
            if seq == b'[D':
                return 'LEFT'
            if seq == b'[C':
                return 'RIGHT'
        return ''
    return ch.decode('utf-8', errors='ignore')


def extract_audio_wav(input_video):
    """Extract audio to a cached temp WAV via ffmpeg. Returns path or None."""
    if shutil.which("ffmpeg") is None:
        print("Audio disabled: 'ffmpeg' was not found in PATH.", flush=True)
        return None

    abs_path = os.path.abspath(input_video)
    digest = hashlib.sha256(abs_path.encode("utf-8")).hexdigest()[:12]
    wav_path = os.path.join(tempfile.gettempdir(), f"ascii_player_{digest}.wav")

    if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
        return wav_path

    print("Extracting audio track with ffmpeg...", flush=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", abs_path,
        "-vn", "-ac", "2", "-ar", "44100",
        wav_path,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, check=False)
    except OSError:
        return None

    if res.returncode != 0 or not os.path.exists(wav_path) or os.path.getsize(wav_path) == 0:
        if os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass
        return None

    return wav_path


class AudioController:
    """Thin wrapper around pygame.mixer.music (pygame-ce) with manual clock anchor."""

    def __init__(self, wav_path):
        self.enabled = False
        self.paused = False
        self.muted_for_speed = False
        self.wav_path = wav_path
        self.anchor_sec = 0.0
        self.anchor_wall = time.perf_counter()

        if not wav_path or not HAS_PYGAME:
            if wav_path and not HAS_PYGAME:
                print("Audio disabled: install 'pygame-ce' to enable sound playback.", flush=True)
            return

        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
            pygame.mixer.music.load(wav_path)
            self.enabled = True
        except Exception as exc:
            print(f"Audio disabled: mixer init failed ({exc}).", flush=True)
            self.enabled = False

    def current_sec(self):
        if not self.enabled:
            return 0.0
        if self.paused:
            return self.anchor_sec
        return self.anchor_sec + max(0.0, time.perf_counter() - self.anchor_wall)

    def play_at(self, seconds):
        sec = max(0.0, float(seconds))
        self.anchor_sec = sec
        self.anchor_wall = time.perf_counter()
        if not self.enabled or self.muted_for_speed:
            return
        try:
            pygame.mixer.music.play(start=sec)
            self.paused = False
        except TypeError:
            pygame.mixer.music.play()
            pygame.mixer.music.set_pos(sec)
            self.paused = False
        except Exception:
            pass

    def set_paused(self, pause):
        if not self.enabled:
            return
        try:
            if pause and not self.paused:
                self.anchor_sec = self.current_sec()
                pygame.mixer.music.pause()
                self.paused = True
            elif not pause and self.paused:
                self.anchor_wall = time.perf_counter()
                pygame.mixer.music.unpause()
                self.paused = False
        except Exception:
            pass

    def set_speed_mode(self, frame_rate, base_fps, current_sec):
        """Mute audio when speed != 1.0x to avoid pitch/drift mismatch."""
        if not self.enabled:
            return
        at_normal_speed = abs(frame_rate - base_fps) < 0.05
        if not at_normal_speed and not self.muted_for_speed:
            self.anchor_sec = max(0.0, float(current_sec))
            self.muted_for_speed = True
            self.stop()
        elif at_normal_speed and self.muted_for_speed:
            self.muted_for_speed = False
            if not self.paused:
                self.play_at(current_sec)

    def stop(self):
        if not self.enabled:
            return
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass

    def close(self):
        if not self.enabled:
            return
        try:
            pygame.mixer.music.stop()
            pygame.mixer.quit()
        except Exception:
            pass
        self.enabled = False


def build_ascii_frames_color(input_video, target_fps=24, columns=80):
    video = cv2.VideoCapture(input_video)
    if not video.isOpened():
        raise FileNotFoundError(f"Could not open video: {input_video}")

    video_fps = video.get(cv2.CAP_PROP_FPS) or 30
    frame_count = video.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration_sec = (frame_count / video_fps) if (video_fps > 0 and frame_count > 0) else 0.0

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
    effective_fps = (len(ascii_frames) / duration_sec) if (duration_sec > 0 and ascii_frames) else float(target_fps)
    print(f"\nDone! {len(ascii_frames)} frames loaded in RAM (effective FPS: {effective_fps:.2f}).", flush=True)
    return ascii_frames, effective_fps


def play_ascii_video(frames_data, frame_rate=24.0, audio=None):
    total_frames = len(frames_data)
    if total_frames == 0:
        print("No frames to play.")
        return

    base_fps = float(frame_rate)
    os.system('clear')

    idx = 0
    paused = False
    color_mode = True
    seg_start_wall = time.perf_counter()
    seg_start_idx = 0
    paused_elapsed = 0.0

    if audio and audio.enabled:
        audio.play_at(0.0)

    def sync_clock_to_idx(new_idx, restart_audio=True):
        nonlocal seg_start_wall, seg_start_idx, paused_elapsed
        new_idx = max(0, min(total_frames - 1, new_idx))
        seg_start_idx = new_idx
        seg_start_wall = time.perf_counter()
        paused_elapsed = 0.0
        if audio and audio.enabled and restart_audio and not audio.muted_for_speed:
            audio.play_at(new_idx / base_fps)
            if paused:
                audio.set_paused(True)
        return new_idx

    try:
        while idx < total_frames:
            frame_output = frames_data[idx] if color_mode else ANSI_ESCAPE_RE.sub('', frames_data[idx])

            state_icon = "PAUSED " if paused else "PLAYING"
            mode_label = "COLOR" if color_mode else "MONO "
            audio_label = "AUDIO:OFF"
            if audio and audio.enabled:
                audio_label = "AUDIO:MUTE" if audio.muted_for_speed else "AUDIO:ON "

            pct = ((idx + 1) / total_frames) * 100
            cur_sec = idx / base_fps
            tot_sec = total_frames / base_fps
            status = (
                f"\033[0m[{state_icon} | {mode_label} | {audio_label}] "
                f"Frame: {idx + 1}/{total_frames} ({pct:.1f}%) "
                f"({int(cur_sec) // 60:02d}:{int(cur_sec) % 60:02d} / {int(tot_sec) // 60:02d}:{int(tot_sec) % 60:02d}) "
                f"| Speed: {frame_rate:.1f} fps   \n"
                f"Controls: [Space] Pause/Play | [C] Color/Mono | [<- / ->] -/+ 5s | [+/-] Speed | [R] Restart | [Q] Quit   "
            )

            sys.stdout.write("\033[H" + frame_output + status)
            sys.stdout.flush()

            target_frame_time = seg_start_wall + ((idx - seg_start_idx) / frame_rate)

            while True:
                now = time.perf_counter()
                if not paused and now >= target_frame_time:
                    break

                if kbhit():
                    key = getch()
                    if key == ' ':
                        if not paused:
                            paused = True
                            paused_elapsed = now - seg_start_wall
                            if audio:
                                audio.set_paused(True)
                        else:
                            paused = False
                            seg_start_wall = now - paused_elapsed
                            if audio:
                                audio.set_paused(False)
                        break
                    elif key.lower() == 'c':
                        color_mode = not color_mode
                        break
                    elif key == 'LEFT':
                        idx = sync_clock_to_idx(idx - int(base_fps * 5), restart_audio=True)
                        break
                    elif key == 'RIGHT':
                        idx = sync_clock_to_idx(idx + int(base_fps * 5), restart_audio=True)
                        break
                    elif key in ('+', '='):
                        frame_rate = min(frame_rate * 1.25, 60.0)
                        if audio:
                            audio.set_speed_mode(frame_rate, base_fps, idx / base_fps)
                        idx = sync_clock_to_idx(idx, restart_audio=False)
                        break
                    elif key in ('-', '_'):
                        frame_rate = max(frame_rate / 1.25, 1.0)
                        if audio:
                            audio.set_speed_mode(frame_rate, base_fps, idx / base_fps)
                        idx = sync_clock_to_idx(idx, restart_audio=False)
                        break
                    elif key.lower() == 'r':
                        paused = False
                        frame_rate = base_fps
                        if audio and audio.enabled:
                            audio.muted_for_speed = False
                        idx = sync_clock_to_idx(0, restart_audio=True)
                        break
                    elif key.lower() == 'q':
                        if audio:
                            audio.close()
                        print("\033[0m\n\nQuitting...")
                        return

                time.sleep(0.01)

            if not paused:
                now = time.perf_counter()
                if audio and audio.enabled and not audio.muted_for_speed and abs(frame_rate - base_fps) < 0.05:
                    desired_idx = int(audio.current_sec() * base_fps)
                else:
                    elapsed = now - seg_start_wall
                    desired_idx = seg_start_idx + int(elapsed * frame_rate)

                max_jump = max(1, int(frame_rate * 0.5))
                next_idx = min(desired_idx, idx + max_jump)
                idx = max(idx + 1, next_idx)

        if audio:
            audio.close()
        print("\033[0m\n\nPlayback finished!")
    finally:
        _TERM.restore()


def main():
    if len(sys.argv) < 2:
        raise FileNotFoundError("Please provide the path to the video file")

    input_video = sys.argv[1]
    target_fps = 24

    wav_path = extract_audio_wav(input_video)
    audio = AudioController(wav_path)
    atexit.register(audio.close)
    atexit.register(_TERM.restore)

    frames, effective_fps = build_ascii_frames_color(input_video, target_fps=target_fps, columns=80)
    play_ascii_video(frames, frame_rate=effective_fps, audio=audio)


if __name__ == "__main__":
    main()