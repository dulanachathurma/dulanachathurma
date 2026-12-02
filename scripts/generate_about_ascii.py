#!/usr/bin/env python3
"""Generate a clean white-card neofetch SVG with a black-and-white ASCII portrait.

Reads `assets/dulana-profile.jpg`, masks the studio background, applies
high-contrast monochrome ASCII conversion with aspect-ratio correction, and
writes `assets/about-me-neofetch.svg` with large, crisp typography.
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

# Classic high-contrast ASCII ramp (densest -> lightest)
ASCII_RAMP = "@%#*+=-:. "

# Portrait grid geometry (monospace char aspect ratio ~1.85 height/width)
ASCII_COLS = 58
CHAR_ASPECT = 1.85
FONT_SIZE = 10.2
LINE_HEIGHT = 11.4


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


def monochrome_char_and_shade(lum: float) -> tuple[str, str]:
    """Map grayscale luminance (0=black, 255=white) to B&W ASCII char & shade."""
    norm = max(0.0, min(1.0, lum / 255.0))
    # Slightly higher gamma deepens facial features (eyes, brows, nose, lips)
    gamma = norm ** 1.12
    idx = int(gamma * (len(ASCII_RAMP) - 1))
    idx = max(0, min(len(ASCII_RAMP) - 1, idx))
    ch = ASCII_RAMP[idx]

    if ch == " ":
        return " ", "#ffffff"
    if lum < 55:
        return ch, "#090d16"
    if lum < 110:
        return ch, "#1e293b"
    if lum < 165:
        return ch, "#334155"
    if lum < 210:
        return ch, "#475569"
    return ch, "#64748b"


def build_ascii_rows(image_path: Path) -> list[list[tuple[str, str]]]:
    """Load, crop, enhance, and convert the portrait into B&W ASCII rows."""
    img = Image.open(image_path).convert("RGB")

    w, h = img.size
    crop_box = (int(w * 0.04), int(h * 0.04), int(w * 0.96), int(h * 0.98))
    img = img.crop(crop_box)

    cw, ch = img.size
    rows = max(24, round(ASCII_COLS * (ch / cw) / CHAR_ASPECT))

    # Enhance contrast & edge clarity so facial features pop in B&W ASCII
    enhanced = ImageEnhance.Contrast(img).enhance(1.45)
    enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=2.0, percent=175, threshold=2))

    gray_img = ImageOps.autocontrast(enhanced.convert("L"), cutoff=1)
    small_gray = np.array(gray_img.resize((ASCII_COLS, rows), Image.Resampling.LANCZOS), dtype=float)

    raw_small = np.array(img.resize((ASCII_COLS, rows), Image.Resampling.LANCZOS))
    bg_mask = detect_background_mask(raw_small, threshold=230)

    ascii_rows: list[list[tuple[str, str]]] = []
    for y in range(rows):
        row_cells: list[tuple[str, str]] = []
        for x in range(ASCII_COLS):
            if bg_mask[y, x]:
                row_cells.append((" ", "#ffffff"))
            else:
                row_cells.append(monochrome_char_and_shade(float(small_gray[y, x])))
        ascii_rows.append(row_cells)

    return ascii_rows


def render_ascii_svg_lines(
    ascii_rows: list[list[tuple[str, str]]],
    start_x: float,
    start_y: float,
) -> list[str]:
    """Group adjacent same-shade characters into <tspan> runs per SVG <text> row."""
    svg_lines: list[str] = []
    for row_idx, row in enumerate(ascii_rows):
        y_pos = start_y + row_idx * LINE_HEIGHT
        runs: list[tuple[str, str]] = []
        cur_color = ""
        cur_chars: list[str] = []

        for ch, color in row:
            if ch == " ":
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
            runs.append((cur_color or "#1e293b", "".join(cur_chars)))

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


def build_info_block(start_x: float, start_y: float) -> tuple[list[str], float]:
    """Build the neofetch-style developer info block with larger readable fonts."""
    lines: list[str] = []
    y = start_y

    # Header: user@host + full name + subtitle
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-title" xml:space="preserve">'
        f'<tspan fill="#0284c7" font-weight="700">dulana</tspan>'
        f'<tspan fill="#64748b">@</tspan>'
        f'<tspan fill="#d97706" font-weight="700">kelaniya</tspan>'
        f'<tspan fill="#94a3b8">  —  </tspan>'
        f'<tspan fill="#0f172a" font-weight="700">Dulana Chathurma</tspan>'
        f'</text>'
    )
    y += 24
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-sub" xml:space="preserve">'
        f'<tspan fill="#1d4ed8" font-weight="600">BSc (Hons) Software Engineering @ University of Kelaniya</tspan>'
        f'</text>'
    )
    y += 18
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-line" fill="#cbd5e1" xml:space="preserve">'
        f'───────────────────────────────────────────────────────────'
        f'</text>'
    )
    y += 28

    entries: Iterable[tuple[str, str, str]] = [
        ("Role & Focus", "#0284c7", "AI-Integrated Full-Stack, UI/UX, Mobile & Systems Developer"),
        ("Academic / Goal", "#d97706", "BSc (Hons) Software Engineering (UoK '29) | 2027 SE & AI-ML Intern"),
        (
            "Languages & Stack",
            "#1d4ed8",
            "Kotlin, Jetpack Compose, React, Next.js, Node.js, Express, Python, Go, Ballerina, C, Assembly (x86), Java, PHP",
        ),
        (
            "AI & Tools",
            "#0284c7",
            "Gemini API, OpenCV, MediaPipe, TensorFlow, VS Code, Android Studio, Git/GitHub CLI",
        ),
        (
            "Projects & OSS",
            "#d97706",
            "SuwaGo Mobile (HealthPulse AI), NextHalt, VoxBridge AI, x86 OS, AuraTouch AI, OpenChoreo / WSO2 / Ballerina PRs",
        ),
        (
            "Location & Club",
            "#1d4ed8",
            "Kelaniya & Beliatta, Sri Lanka | IEEE Student Member (#102613884), Gavel Club UoK, LED KLN",
        ),
    ]

    val_x = start_x + 174
    max_chars = 52

    for label, accent, value in entries:
        wrapped = wrap_words(value, max_chars)
        first_line = escape(wrapped[0]) if wrapped else ""
        lines.append(
            f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-kv" xml:space="preserve">'
            f'<tspan fill="{accent}" font-weight="700">{escape(label)}</tspan>'
            f'</text>'
        )
        lines.append(
            f'  <text x="{start_x + 158:.1f}" y="{y:.1f}" class="term-kv" fill="#64748b" xml:space="preserve">:</text>'
        )
        lines.append(
            f'  <text x="{val_x:.1f}" y="{y:.1f}" class="term-kv" fill="#0f172a" xml:space="preserve">{first_line}</text>'
        )
        y += 22
        for cont in wrapped[1:]:
            lines.append(
                f'  <text x="{val_x:.1f}" y="{y:.1f}" class="term-kv" fill="#1e293b" xml:space="preserve">{escape(cont)}</text>'
            )
            y += 21
        y += 9

    # Neofetch color palette swatches + prompt footer
    y += 4
    swatches = ["#0f172a", "#ef4444", "#16a34a", "#f59e0b", "#2563eb", "#7c3aed", "#06b6d4", "#e2e8f0"]
    for idx, color in enumerate(swatches):
        sx = start_x + idx * 32
        lines.append(
            f'  <rect x="{sx:.1f}" y="{y:.1f}" width="24" height="14" rx="3.5" fill="{color}" stroke="#cbd5e1" stroke-width="0.8"/>'
        )

    y += 38
    lines.append(
        f'  <text x="{start_x:.1f}" y="{y:.1f}" class="term-prompt" xml:space="preserve">'
        f'<tspan fill="#16a34a" font-weight="700">❯</tspan> '
        f'<tspan fill="#0284c7" font-weight="600">status</tspan> '
        f'<tspan fill="#64748b">--open-to</tspan> '
        f'<tspan fill="#b45309" font-weight="600">"2027 Software Engineering &amp; AI-ML Internships"</tspan>'
        f'</text>'
    )
    return lines, y + 36


def generate_svg(ascii_rows: list[list[tuple[str, str]]], output_path: Path) -> None:
    """Assemble and write the complete responsive white-card SVG document."""
    width = 1140
    portrait_h = len(ascii_rows) * LINE_HEIGHT
    info_x = 428.0
    info_y = 88.0

    info_lines, info_bottom = build_info_block(info_x, info_y)
    height = max(int(portrait_h + 104), int(info_bottom))

    # Vertically center the ASCII portrait inside the left panel
    panel_top = 56.0
    panel_h = height - 74.0
    portrait_x = 32.0
    portrait_y = panel_top + max(18.0, (panel_h - portrait_h) / 2.0) + 6.0

    ascii_svg = "\n".join(render_ascii_svg_lines(ascii_rows, portrait_x, portrait_y))
    info_svg = "\n".join(info_lines)

    svg_content = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Dulana Chathurma — Black and White ASCII Portrait and Developer Profile">
  <defs>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="55%" stop-color="#f8fafc"/>
      <stop offset="100%" stop-color="#eff6ff"/>
    </linearGradient>

    <linearGradient id="panelBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.96"/>
      <stop offset="100%" stop-color="#f8fafc" stop-opacity="0.92"/>
    </linearGradient>

    <linearGradient id="borderAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.55"/>
      <stop offset="50%" stop-color="#93c5fd" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#fcd34d" stop-opacity="0.55"/>
    </linearGradient>

    <pattern id="dotGrid" width="26" height="26" patternUnits="userSpaceOnUse">
      <circle cx="13" cy="13" r="0.85" fill="#cbd5e1" fill-opacity="0.45"/>
    </pattern>

    <filter id="cardShadow" x="-4%" y="-4%" width="108%" height="108%">
      <feDropShadow dx="0" dy="4" stdDeviation="8" flood-color="#0f172a" flood-opacity="0.08"/>
    </filter>

    <style>
      .ascii {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: {FONT_SIZE}px;
        font-weight: 700;
        letter-spacing: 0px;
      }}
      .term-bar {{
        font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Roboto, sans-serif;
        font-size: 13px;
        font-weight: 600;
      }}
      .term-title {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: 19px;
      }}
      .term-sub {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: 14.5px;
      }}
      .term-line {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: 12px;
      }}
      .term-kv {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: 14.8px;
      }}
      .term-prompt {{
        font-family: 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, Courier, monospace;
        font-size: 14.2px;
      }}
    </style>
  </defs>

  <!-- Outer White Card Frame -->
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#cardBg)" stroke="url(#borderAccent)" stroke-width="1.5" filter="url(#cardShadow)"/>
  <rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="18" fill="url(#dotGrid)"/>

  <!-- Light Window Title Bar -->
  <rect x="5" y="5" width="{width - 10}" height="40" rx="17" fill="#f1f5f9" fill-opacity="0.95"/>
  <line x1="5" y1="45" x2="{width - 5}" y2="45" stroke="#e2e8f0" stroke-width="1"/>
  <circle cx="28" cy="25" r="6" fill="#ef4444"/>
  <circle cx="48" cy="25" r="6" fill="#f59e0b"/>
  <circle cx="68" cy="25" r="6" fill="#22c55e"/>
  <text x="{width / 2:.1f}" y="30" text-anchor="middle" fill="#475569" class="term-bar">dulana@kelaniya: ~/about-me — neofetch</text>
  <rect x="{width - 122}" y="14" width="100" height="22" rx="11" fill="#e0f2fe" stroke="#7dd3fc" stroke-width="1"/>
  <text x="{width - 72}" y="29" text-anchor="middle" fill="#0369a1" class="term-bar" font-size="11.5">UoK SE '29</text>

  <!-- Left White Panel: Black & White ASCII Portrait -->
  <rect x="18" y="{panel_top:.1f}" width="380" height="{panel_h:.1f}" rx="12" fill="url(#panelBg)" stroke="#e2e8f0" stroke-width="1"/>
{ascii_svg}

  <!-- Subtle Vertical Divider -->
  <line x1="411" y1="64" x2="411" y2="{height - 26}" stroke="#e2e8f0" stroke-width="1.2"/>

  <!-- Right White Panel: Developer Info Block -->
  <rect x="422" y="{panel_top:.1f}" width="{width - 440}" height="{panel_h:.1f}" rx="12" fill="url(#panelBg)" stroke="#e2e8f0" stroke-width="1"/>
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
