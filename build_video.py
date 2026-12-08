#!/usr/bin/env python3
"""ASTRAL AGE — One Minute of Star Magic.

Builds video.mp4 (1080x1920, 30 fps, 60 s, H.264 + AAC) from the 8
original generative scene stills in assets/ plus an original synthesized
ambient soundtrack (pure-Python sine pads + arpeggio, no samples).

Pipeline:
  1. synth_audio()  -> soundtrack.wav (60 s, 44.1 kHz stereo)
  2. one Ken Burns segment per scene (ffmpeg zoompan, 8.2 s each)
  3. xfade chain (0.8 s crossfades) -> exactly 60.0 s
  4. title card on scene 1 + end card on scene 8 (drawtext), fades
  5. mux soundtrack.wav as AAC -> video.mp4

Only the standard library + ffmpeg/ffprobe are used.
"""

import math
import os
import struct
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
WORK = os.path.join(HERE, ".build")
FPS = 30
WIDTH, HEIGHT = 1080, 1920
SEG_DUR = 8.2          # seconds per scene segment
SEG_FRAMES = int(SEG_DUR * FPS)   # 246
FADE_DUR = 0.8         # crossfade seconds
N_SCENES = 8
TOTAL_DUR = N_SCENES * SEG_DUR - (N_SCENES - 1) * FADE_DUR  # 60.0 s
SR = 44100

TITLE_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SUB_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# Ken Burns move per scene: (zoom expression, x expression, y expression)
# on = output frame number (0..245); iw/ih = upscaled input size.
MOVES = [
    # 1 opening: slow zoom in, centred
    ("1+0.10*on/245", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    # 2 crystal forest: pan right, gentle zoom
    ("1.12", "(iw-iw/zoom)*on/245", "ih/2-(ih/zoom/2)"),
    # 3 orb close-up: slow zoom out
    ("1.15-0.12*on/245", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    # 4 sky temple: pan up
    ("1.12", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/245)"),
    # 5 beam to the stars: zoom in
    ("1+0.15*on/245", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    # 6 portal: pan left
    ("1.12", "(iw-iw/zoom)*(1-on/245)", "ih/2-(ih/zoom/2)"),
    # 7 through the portal: zoom out + drift down
    ("1.15-0.10*on/245", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*on/245"),
    # 8 dawn closing: very slow zoom in
    ("1+0.08*on/245", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
]

# Dreamy pad chords, one per scene (Hz). A-minor family, 80s New Age.
CHORDS = [
    [110.00, 164.81, 196.00, 246.94, 261.63],  # Am9
    [87.31, 174.61, 220.00, 261.63, 329.63],   # Fmaj7
    [130.81, 196.00, 246.94, 329.63, 392.00],  # Cmaj7
    [98.00, 196.00, 246.94, 293.66, 329.63],   # G6
    [73.42, 146.83, 220.00, 261.63, 293.66],   # Dm9
    [82.41, 164.81, 196.00, 246.94, 329.63],   # Em7
    [87.31, 174.61, 220.00, 261.63, 329.63],   # Fmaj7
    [110.00, 164.81, 196.00, 246.94, 261.63],  # Am9 (home)
]

# Pentatonic arpeggio notes (A minor) used across the whole minute.
ARP_NOTES = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00, 523.25, 587.33]


def run(cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def synth_audio(path):
    """Original ambient soundtrack: layered sine pads + soft arpeggio."""
    n = int(TOTAL_DUR * SR)
    # Per-chord pad: precompute phase increments once per chord.
    pad = [0.0] * n
    for ci, chord in enumerate(CHORDS):
        start = int(ci * SEG_DUR * SR)
        end = min(n, int((ci + 1) * SEG_DUR * SR))
        # smooth crossfade between chords over 1.5 s
        for idx in range(start, end):
            t = idx / SR
            local = (idx - start) / SR
            # slow attack at chord start, release at chord end
            env = min(1.0, local / 1.2)
            env *= min(1.0, max(0.0, (SEG_DUR - local) / 1.5))
            # gentle breathing LFO
            env *= 0.85 + 0.15 * math.sin(2 * math.pi * 0.07 * t)
            s = 0.0
            for f in chord:
                # two slightly detuned voices per note
                s += math.sin(2 * math.pi * f * t)
                s += math.sin(2 * math.pi * f * 1.003 * t + 0.4)
            pad[idx] += 0.055 * env * s
    # Arpeggio: one soft note every 0.45 s, alternating stereo pan.
    arp_l = [0.0] * n
    arp_r = [0.0] * n
    step = 0.45
    k = 0
    while k * step < TOTAL_DUR:
        t0 = k * step
        f = ARP_NOTES[(k * 3 + 1) % len(ARP_NOTES)]
        dur = 1.6
        i0 = int(t0 * SR)
        i1 = min(n, int((t0 + dur) * SR))
        pan_l = 0.75 if k % 2 == 0 else 0.25
        for idx in range(i0, i1):
            lt = (idx - i0) / SR
            env = math.exp(-2.2 * lt) * min(1.0, lt / 0.02)
            v = env * (math.sin(2 * math.pi * f * (idx / SR))
                       + 0.35 * math.sin(2 * math.pi * f * 2.0 * (idx / SR)))
            arp_l[idx] += 0.16 * pan_l * v
            arp_r[idx] += 0.16 * (1.0 - pan_l) * v
        k += 1
    # Mix, master fade in/out, write 16-bit stereo WAV.
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        frames = bytearray()
        for idx in range(n):
            t = idx / SR
            g = min(1.0, t / 2.0) * min(1.0, max(0.0, (TOTAL_DUR - t) / 3.0))
            l = max(-1.0, min(1.0, g * (pad[idx] + arp_l[idx])))
            r = max(-1.0, min(1.0, g * (pad[idx] + arp_r[idx])))
            frames += struct.pack("<hh", int(l * 32767), int(r * 32767))
        w.writeframes(bytes(frames))
    print("wrote", path)


def build_segment(i):
    z, x, y = MOVES[i - 1]
    src = os.path.join(ASSETS, "scene-%d.webp" % i)
    dst = os.path.join(WORK, "seg-%d.mp4" % i)
    vf = ("scale=2160:3840,"
          "zoompan=z='%s':x='%s':y='%s':d=%d:s=%dx%d:fps=%d"
          % (z, x, y, SEG_FRAMES, WIDTH, HEIGHT, FPS))
    run(["ffmpeg", "-v", "error", "-y", "-i", src,
         "-vf", vf, "-frames:v", str(SEG_FRAMES),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
         "-an", dst])
    return dst


def main():
    os.makedirs(WORK, exist_ok=True)
    wav = os.path.join(WORK, "soundtrack.wav")
    synth_audio(wav)

    segs = [build_segment(i) for i in range(1, N_SCENES + 1)]

    # xfade chain: offsets 7.4, 14.8, ... 51.8
    filt = []
    last = "0:v"
    off = SEG_DUR - FADE_DUR
    for k in range(1, N_SCENES):
        out = "x%d" % k
        filt.append("[%s][%d:v]xfade=transition=fade:duration=%.1f:offset=%.1f[%s]"
                    % (last, k, FADE_DUR, off, out))
        last = out
        off += SEG_DUR - FADE_DUR
    # Title card (scene 1) + end card (scene 8), fades in/out.
    filt.append(
        "[{last}]drawtext=fontfile={tf}:text='ASTRAL AGE':fontsize=120:"
        "fontcolor=0xFFE9B8:x=(w-text_w)/2:y=h*0.40:"
        "shadowcolor=black:shadowx=4:shadowy=4:"
        "alpha='if(lt(t,1.3),(t-0.8)/0.5,if(gt(t,6.3),(6.8-t)/0.5,1))':"
        "enable='between(t,0.8,6.8)'[titled]".format(last=last, tf=TITLE_FONT))
    filt.append(
        "[titled]drawtext=fontfile={tf}:text='ASTRAL AGE':fontsize=96:"
        "fontcolor=0xFFE9B8:x=(w-text_w)/2:y=h*0.38:"
        "shadowcolor=black:shadowx=4:shadowy=4:"
        "alpha='if(lt(t,54.7),(t-54.2)/0.5,if(gt(t,59.1),(59.6-t)/0.5,1))':"
        "enable='between(t,54.2,59.6)',"
        "drawtext=fontfile={sf}:text='A One-Minute Pilot':fontsize=46:"
        "fontcolor=white:x=(w-text_w)/2:y=h*0.44:"
        "shadowcolor=black:shadowx=3:shadowy=3:"
        "alpha='if(lt(t,54.7),(t-54.2)/0.5,if(gt(t,59.1),(59.6-t)/0.5,1))':"
        "enable='between(t,54.2,59.6)'[cards]".format(
            tf=TITLE_FONT, sf=SUB_FONT))
    filt.append("[cards]fade=t=in:st=0:d=0.6,fade=t=out:st=59.4:d=0.6[vout]")

    cmd = ["ffmpeg", "-v", "error", "-y"]
    for s in segs:
        cmd += ["-i", s]
    cmd += ["-i", wav,
            "-filter_complex", ";".join(filt),
            "-map", "[vout]", "-map", "8:a",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
            "-t", "%.1f" % TOTAL_DUR,
            os.path.join(HERE, "video.mp4")]
    run(cmd)
    print("wrote video.mp4 (%.1f s)" % TOTAL_DUR)


if __name__ == "__main__":
    main()
