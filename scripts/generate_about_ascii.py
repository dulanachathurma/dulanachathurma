#!/usr/bin/env python3
"""Generate a dark glassmorphism neofetch-style SVG with an ASCII portrait.

Reads `assets/dulana-profile.jpg`, performs background masking, contrast/detail
enhancement, and aspect-ratio-corrected ASCII mapping, and writes
`assets/about-me-neofetch.svg` with exact monospace alignment.
"""

from __future__ import annotations

from collections import deque
from html import escape
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

ROOT_DIR = Path(__file__).resolve().parent.parent
INPUT_IMAGE = ROOT_DIR / "assets" / "dulana-profile.jpg"
OUTPUT_SVG = ROOT_DIR / "assets" / "about-me-neofetch.svg"

# Dense-to-sparse ASCII ramp for high-clarity portrait rendering
ASCII_RAMP = "@%#*+=-:."

# Portrait grid geometry (monospace char aspect ratio ~1.85 height/width)
ASCII_COLS = 64
CHAR_ASPECT = 1.85
FONT_SIZE = 9.2
LINE_HEIGHT = 10.2
CHAR_WIDTH = 5.55


def detect_background_mask(rgb: np.ndarray, threshold: int = 232) -> np.ndarray:
    """Flood-fill from image borders to isolate the white studio background."""
    h, w, _ = rgb.shape
    is_bright = (
        (rgb[:, :, 0] >= threshold)
        & (rgb[:, :, 1] >= threshold)
        & (rgb[:, :, 2] >= threshold)
        & ((np.max(rgb, axis=2) - np.min(rgb, axis=2)) <= 22)
    )

    bg_mask = np.zeros((h, w), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for x in range(w):
        if is_bright[0, x]:
            bg_mask[0, x] = True
            queue.append((0, x))
        if is_bright[h - 1, x] and not bg_mask[h - 1, x]:
            bg_mask[h - 1, x] = True
            queue.append((h - 1, x))

    for y in range(h):
        if is_bright[y, 0] and not bg_mask[y, 0]:
            bg_mask[y, 0] = True
            queue.append((y, 0))
        if is_bright[y, w - 1] and not bg_mask[y, w - 1]:
            bg_mask[y, w - 1] = True
            queue.append((y, w - 1))

    while queue:
        cy, cx = queue.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not bg_mask[ny, nx] and is_bright[ny, nx]:
                bg_mask[ny, nx] = True
                queue.append((ny, nx))

    return bg_mask


def stylize_pixel_color(r: int, g: int, b: int, lum: float) -> tuple[str, str]:
    """Return (ascii_char, hex_color) tuned for dark glassmorphism terminal."""
    # White shirt / bright collar highlights
    if lum > 205 and max(r, g, b) - min(r, g, b) < 28:
        char_idx = 0 if lum > 235 else 1
        return ASCII_RAMP[char_idx], "#e2e8f0"

    # Navy tie / blue accents (blue channel noticeably higher than red)
    if b > r + 14 and b > 45 and lum < 130:
        char = "%" if lum > 70 else "#"
        return char, "#60a5fa"

    # Dark hair & dark suit: keep visible with crisp slate-blue/cyan tones
    if lum < 68:
        if lum < 30:
            return ":", "#334155" if b >= r else "#3b495e"
        if lum < 48:
            return "+", "#475569"
        return "=", "#64748b" if b > r + 6 else "#7c8ea6"

    # Skin & midtones: map facial shading with warm-gold/natural highlights
    norm = (lum - 68.0) / (205.0 - 68.0)
    norm = max(0.0, min(1.0, norm))
    # Brighter skin features get denser ink so face & highlights read naturally
    ramp_idx = int((1.0 - norm) * (len(ASCII_RAMP) - 3))
    ramp_idx = max(0, min(len(ASCII_RAMP) - 1, ramp_idx))
    char = ASCII_RAMP[ramp_idx]

    # Blend subtle terminal warmth (gold/amber) with natural skin tone
    sr = int(min(255, r * 0.88 + 38))
    sg = int(min(255, g * 0.88 + 30))
    sb = int(min(255, b * 0.82 + 24))
    return char, f"#{sr:02x}{sg:02x}{sb:02x}"


def build_ascii_rows(image_path: Path) -> list[list[tuple[str, str]]]:
    """Load, crop, enhance, and convert the portrait into colored ASCII rows."""
    img = Image.open(image_path).convert("RGB")

    # Trim outer margins slightly so head, shirt, tie, and suit fill the frame
    w, h = img.size
    crop_box = (int(w * 0.03), int(h * 0.04), int(w * 0.97), int(h * 0.98))
    img = img.crop(crop_box)

    cw, ch = img.size
    rows = max(24, round(ASCII_COLS * (ch / cw) / CHAR_ASPECT))

    # Enhance local contrast & facial sharpness before downsampling
    enhanced = ImageEnhance.Contrast(img).enhance(1.22)
    enhanced = ImageEnhance.Brightness(enhanced).enhance(1.04)
    enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=1.8, percent=135, threshold=3))

    # Resize with LANCZOS for crisp downsampling
    small_rgb = np.array(enhanced.resize((ASCII_COLS, rows), Image.Resampling.LANCZOS))
    gray_img = ImageOps.autocontrast(enhanced.convert("L"), cutoff=1)
    small_gray = np.array(gray_img.resize((ASCII_COLS, rows), Image.Resampling.LANCZOS), dtype=float)

    # Detect background on the downsampled raw image
    raw_small = np.array(img.resize((ASCII_COLS, rows), Image.Resampling.LANCZOS))
    bg_mask = detect_background_mask(raw_small, threshold=230)

    ascii_rows: list[list[tuple[str, str]]] = []
    for y in range(rows):
        row_cells: list[tuple[str, str]] = []
        for x in range(ASCII_COLS):
            if bg_mask[y, x]:
                row_cells.append((" ", "#0b1120"))
            else:
                r, g, b = (int(small_rgb[y, x, 0]), int(small_rgb[y, x, 1]), int(small_rgb[y, x, 2]))
                lum = float(small_gray[y, x])
                row_cells.append(stylize_pixel_color(r, g, b, lum))
        ascii_rows.append(row_cells)

    return ascii_rows


def render_ascii_svg_lines(
    ascii_rows: list[list[tuple[str, str]]],
    start_x: float,
    start_y: float,
) -> list[str]:
    """Group adjacent same-color characters into <tspan> runs per SVG <text> row."""
    svg_lines: list[str] = []
    for row_idx, row in enumerate(ascii_rows):
        y_pos = start_y + row_idx * LINE_HEIGHT
        runs: list[tuple[str, str]] = []
        cur_color = ""
        cur_chars: list[str] = []

        for ch, color in row:
            if ch == " ":
                # Spaces don't need color changes; keep in current run to minimize spans
                cur_chars.append(" ")
                continue
            if color == cur_color or not cur_chars:
                if not cur_color:
                    cur_color = color
                cur_chars.append(ch)
            else:
                runs.append((cur_color, "".join(cur_chars)))
                cur_color = color
                cur_chars = [ch]

        if cur_chars:
            runs.append((cur_color or "#94a3b8", "".join(cur_chars)))

        tspans = "".join(
            f'<tspan fill="{color}">{escape(text.replace(" ", "\u00a0"))}</tspan>'
            for color, text in runs
            if text
        )
        svg_lines.append(
            f'  <text x="{start_x:.1f}" y="{y_pos:.1f}" class="ascii" xml:space="preserve">{tspans}</text>'
        )
    return svg_lines


def wrap_words(text: str, max_chars: int) -> list[str]:
    """Wrap text cleanly on word boundaries."""
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def build_info_block(start_x: float, start_y: float) -> list[str]:
    """Build the neofetch-style developer info block with Dulana's exact details."""
    lines: list[str] = []
    y = start_y

    # Header: user@host + full name + subtitle
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-title" xml:space="preserve">'
        f'<tspan fill="#22d3ee" font-weight="700">dulana</tspan>'
        f'<tspan fill="#94a3b8">@</tspan>'
        f'<tspan fill="#fbbf24" font-weight="700">kelaniya</tspan>'
        f'<tspan fill="#64748b">  —  </tspan>'
        f'<tspan fill="#f8fafc" font-weight="700">Dulana Chathurma</tspan>'
        f'</text>'
    )
    y += 20
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-sub" xml:space="preserve">'
        f'<tspan fill="#60a5fa">BSc (Hons) Software Engineering @ University of Kelaniya</tspan>'
        f'</text>'
    )
    y += 16
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-line" fill="#334155" xml:space="preserve">'
        f'────────────────────────────────────────────────────────────────────'
        f'</text>'
    )
    y += 24

    entries: Iterable[tuple[str, str, str]] = [
        ("Role & Focus", "#22d3ee", "AI-Integrated Full-Stack, UI/UX, Mobile & Systems Developer"),
        ("Academic / Goal", "#fbbf24", "BSc (Hons) Software Engineering (UoK '29) | 2027 SE & AI-ML Intern"),
        (
            "Languages & Stack",
            "#60a5fa",
            "Kotlin, Jetpack Compose, React, Next.js, Node.js, Express, Python, Go, Ballerina, C, Assembly (x86), Java, PHP",
        ),
        (
            "AI & Tools",
            "#22d3ee",
            "Gemini API, OpenCV, MediaPipe, TensorFlow, VS Code, Android Studio, Git/GitHub CLI",
        ),
        (
            "Projects & OSS",
            "#fbbf24",
            "SuwaGo Mobile (HealthPulse AI), NextHalt, VoxBridge AI, x86 OS, AuraTouch AI, OpenChoreo / WSO2 / Ballerina PRs",
        ),
        (
            "Location & Club",
            "#60a5fa",
            "Kelaniya & Beliatta, Sri Lanka | IEEE Student Member (#102613884), Gavel Club UoK, LED KLN",
        ),
    ]

    val_x = start_x + 148
    max_chars = 66

    for label, accent, value in entries:
        wrapped = wrap_words(value, max_chars)
        first_line = escape(wrapped[0]) if wrapped else ""
        lines.append(
            f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-kv" xml:space="preserve">'
            f'<tspan fill="{accent}" font-weight="700">{escape(label)}</tspan>'
            f'</text>'
        )
        lines.append(
            f'  <text x="{start_x + 136:.1f}" y="{y:.1f}" class="term-kv" fill="#64748b" xml:space="preserve">:</text>'
        )
        lines.append(
            f'  <text x="{val_x:.1f}" y="{y:.1f}" class="term-kv" fill="#e2e8f0" xml:space="preserve">{first_line}</text>'
        )
        y += 19
        for cont in wrapped[1:]:
            lines.append(
                f'  <text x="{val_x:.1f}" y="{y:.1f}" class="term-kv" fill="#cbd5e1" xml:space="preserve">{escape(cont)}</text>'
            )
            y += 18
        y += 8

    # Neofetch color palette swatches + prompt footer
    y += 6
    swatches = ["#0f172a", "#ef4444", "#22c55e", "#fbbf24", "#3b82f6", "#a855f7", "#22d3ee", "#f8fafc"]
    for idx, color in enumerate(swatches):
        sx = start_x + idx * 28
        lines.append(
            f'  <rect x="{sx:.1f}" y="{y:.1f}" width="22" height="12" rx="3" fill="{color}" stroke="#334155" stroke-width="0.6"/>'
        )

    y += 34
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-prompt" xml:space="preserve">'
        f'<tspan fill="#22c55e" font-weight="700">❯</tspan> '
        f'<tspan fill="#22d3ee">status</tspan> '
        f'<tspan fill="#94a3b8">--open-to</tspan> '
        f'<tspan fill="#fbbf24">"2027 Software Engineering &amp; AI-ML Internships"</tspan>'
        f'</text>'
    )
    return lines


def generate_svg(ascii_rows: list[list[tuple[str, str]]], output_path: Path) -> None:
    """Assemble and write the complete responsive SVG document."""
    width = 1140
    portrait_h = len(ascii_rows) * LINE_HEIGHT
    height = max(530, int(portrait_h + 104))

    portrait_x = 30.0
    portrait_y = 74.0
    info_x = 432.0
    info_y = 84.0

    ascii_svg = "\n".join(render_ascii_svg_lines(ascii_rows, portrait_x, portrait_y))
    info_svg = "\n".join(build_info_block(info_x, info_y))

    svg_content = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Dulana Chathurma — ASCII Portrait and Neofetch Developer Profile">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060913"/>
      <stop offset="50%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>

    <linearGradient id="glassGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1e293b" stop-opacity="0.48"/>
      <stop offset="100%" stop-color="#0f172a" stop-opacity="0.72"/>
    </linearGradient>

    <linearGradient id="borderAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#22d3ee" stop-opacity="0.75"/>
      <stop offset="50%" stop-color="#3b82f6" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="#fbbf24" stop-opacity="0.75"/>
    </linearGradient>

    <radialGradient id="cyanGlow" cx="18%" cy="28%" r="48%">
      <stop offset="0%" stop-color="#0ea5e9" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/>
    </radialGradient>

    <radialGradient id="goldGlow" cx="85%" cy="78%" r="45%">
      <stop offset="0%" stop-color="#f59e0b" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="#f59e0b" stop-opacity="0"/>
    </radialGradient>

    <pattern id="dotGrid" width="24" height="24" patternUnits="userSpaceOnUse">
      <circle cx="12" cy="12" r="0.8" fill="#38bdf8" fill-opacity="0.13"/>
    </pattern>

    <filter id="softGlow" x="-4%" y="-4%" width="108%" height="108%">
      <feDropShadow dx="0" dy="8" stdDeviation="12" flood-color="#020617" flood-opacity="0.55"/>
    </filter>

    <style>
      .ascii {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: {FONT_SIZE}px;
        letter-spacing: 0px;
      }}
      .term-bar {{
        font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Roboto, sans-serif;
        font-size: 12px;
        font-weight: 500;
      }}
      .term-title {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace;
        font-size: 15px;
      }}
      .term-sub {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace;
        font-size: 12px;
      }}
      .term-line {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace;
        font-size: 11px;
      }}
      .term-kv {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace;
        font-size: 12.2px;
      }}
      .term-prompt {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace;
        font-size: 12.2px;
      }}
    </style>
  </defs>

  <!-- Outer Glassmorphism Terminal Frame -->
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#bgGrad)" stroke="url(#borderAccent)" stroke-width="1.5" filter="url(#softGlow)"/>
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#dotGrid)"/>
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#cyanGlow)"/>
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#goldGlow)"/>

  <!-- Terminal Title Bar -->
  <rect x="5" y="5" width="{width - 10}" height="38" rx="17" fill="#0f172a" fill-opacity="0.88"/>
  <line x1="5" y1="43" x2="{width - 5}" y2="43" stroke="#1e293b" stroke-width="1"/>
  <circle cx="28" cy="24" r="6" fill="#ef4444"/>
  <circle cx="48" cy="24" r="6" fill="#f59e0b"/>
  <circle cx="68" cy="24" r="6" fill="#22c55e"/>
  <text x="{width / 2:.1f}" y="28" text-anchor="middle" fill="#94a3b8" class="term-bar">dulana@kelaniya: ~/about-me — neofetch</text>
  <rect x="{width - 118}" y="14" width="96" height="20" rx="10" fill="#0ea5e9" fill-opacity="0.14" stroke="#38bdf8" stroke-opacity="0.45" stroke-width="1"/>
  <text x="{width - 70}" y="28" text-anchor="middle" fill="#38bdf8" class="term-bar" font-size="10.5">UoK SE '29</text>

  <!-- Left Glass Panel: ASCII Portrait -->
  <rect x="18" y="55" width="382" height="{height - 73}" rx="12" fill="url(#glassGrad)" stroke="#1e293b" stroke-width="1"/>
{ascii_svg}

  <!-- Subtle Vertical Divider -->
  <line x1="414" y1="62" x2="414" y2="{height - 24}" stroke="#1e293b" stroke-width="1"/>

  <!-- Right Glass Panel: Terminal Info Block -->
  <rect x="424" y="55" width="{width - 442}" height="{height - 73}" rx="12" fill="url(#glassGrad)" stroke="#1e293b" stroke-width="1"/>
{info_svg}
</svg>
"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg_content, encoding="utf-8")


def main() -> None:
    if not INPUT_IMAGE.exists():
        raise FileNotFoundError(f"Profile photo not found: {INPUT_IMAGE}")

    ascii_rows = build_ascii_rows(INPUT_IMAGE)
    generate_svg(ascii_rows, OUTPUT_SVG)
    print(f"Generated {OUTPUT_SVG} ({len(ascii_rows)} rows x {ASCII_COLS} cols)")


if __name__ == "__main__":
    main()
