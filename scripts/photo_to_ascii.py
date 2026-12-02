from pathlib import Path
from PIL import Image, ImageOps
import html

ASCII_RAMP = "@%#*+=-:. "

INFO_LINES = [
    ("dulana@kelaniya", "──────────────────────────────"),
    ("Role", "AI-Integrated Full-Stack & UI/UX"),
    ("Degree", "BSc (Hons) Software Eng. @ UoK '29"),
    ("Target", "2027 SE & AI-ML Intern"),
    ("Mobile", "Kotlin, Jetpack Compose"),
    ("Web/API", "React, Next.js, Node, Express"),
    ("Systems", "Python, Go, Ballerina, C, x86"),
    ("AI/ML", "Gemini, OpenCV, MediaPipe"),
    ("Builds", "SuwaGo Mobile, NextHalt, VoxBridge"),
    ("OSS/Rank", "#34 Sri Lanka • 2K+ Commits"),
    ("Base", "Beliatta / Kelaniya, Sri Lanka"),
]


def build_ascii(photo_path: str, width: int = 52) -> list[str]:
    img = Image.open(photo_path).convert("L")
    img = ImageOps.autocontrast(img, cutoff=2)
    w, h = img.size
    # Monospace characters are roughly twice as tall as they are wide
    aspect = h / w
    height = max(16, int(width * aspect * 0.5))
    resized = img.resize((width, height), Image.Resampling.LANCZOS)

    lines: list[str] = []
    pixels = resized.load()
    for y in range(height):
        row_chars = []
        for x in range(width):
            val = pixels[x, y]  # 0 (dark) .. 255 (light)
            idx = int((val / 255) * (len(ASCII_RAMP) - 1))
            row_chars.append(ASCII_RAMP[idx])
        lines.append("".join(row_chars))
    return lines


def write_svg(ascii_lines: list[str], out_svg: str) -> None:
    ascii_cols = max(len(line) for line in ascii_lines)
    ascii_x = 24
    info_x = ascii_x + ascii_cols * 7 + 28
    total_w = info_x + 360
    total_h = max(len(ascii_lines) * 12 + 96, len(INFO_LINES) * 24 + 110)

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}">',
        '<rect width="100%" height="100%" rx="14" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>',
        '<circle cx="24" cy="22" r="6" fill="#ff5f56"/>',
        '<circle cx="44" cy="22" r="6" fill="#ffbd2e"/>',
        '<circle cx="64" cy="22" r="6" fill="#27c93f"/>',
        '<text x="86" y="26" fill="#8b949e" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13">about-me — neofetch --ascii</text>',
        '<g font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" xml:space="preserve">',
    ]

    for idx, line in enumerate(ascii_lines):
        y = 54 + idx * 12
        escaped = html.escape(line)
        svg_parts.append(f'<text x="{ascii_x}" y="{y}" fill="#58a6ff">{escaped}</text>')

    svg_parts.append("</g>")
    svg_parts.append('<g font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13">')

    for idx, (label, val) in enumerate(INFO_LINES):
        y = 66 + idx * 24
        esc_label = html.escape(label)
        esc_val = html.escape(val)
        if idx == 0:
            svg_parts.append(
                f'<text x="{info_x}" y="{y}" fill="#3fb950" font-weight="700">{esc_label}</text>'
            )
            svg_parts.append(
                f'<text x="{info_x}" y="{y + 14}" fill="#484f58">{esc_val}</text>'
            )
        else:
            svg_parts.append(
                f'<text x="{info_x}" y="{y}" fill="#d2a8ff" font-weight="600">{esc_label}: <tspan fill="#e6edf3" font-weight="400">{esc_val}</tspan></text>'
            )

    svg_parts.append("</g>")
    svg_parts.append("</svg>")

    Path(out_svg).parent.mkdir(parents=True, exist_ok=True)
    Path(out_svg).write_text("\n".join(svg_parts), encoding="utf-8")


if __name__ == "__main__":
    photo = "assets/dulana-profile.jpg"
    lines = build_ascii(photo, width=54)
    print("\n".join(lines))
    write_svg(lines, "assets/about-ascii-neofetch.svg")
    print("\nSaved -> assets/about-ascii-neofetch.svg")
