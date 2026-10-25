"""Place STEM Visual acceptance SVGs and their questions on review sheets."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont, ImageOps
from tools.acceptance_catalog_eval import load_cases

CELL_WIDTH = 720
CELL_HEIGHT = 740
COLUMNS = 3
ROWS = 3
MARGIN = 18
VISUAL_TOP = 62
VISUAL_HEIGHT = 390


def _review_text(value: str) -> str:
    value = value.replace("$", "")
    value = re.sub(r"\\+overrightarrow\{([^{}]+)\}", r"vectơ \1", value)
    value = re.sub(r"\\+widehat\{([^{}]+)\}", r"góc \1", value)
    value = re.sub(r"\\+widehat\s+([A-Za-z])", r"góc \1", value)
    value = re.sub(r"\\+sqrt\{([^{}]+)\}", r"√(\1)", value)
    value = re.sub(r"\\+frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", value)
    value = re.sub(r"\\+frac(\d)(\d)", r"\1/\2", value)
    value = re.sub(r"\^\s*\{?\\+circ\}?", "°", value)
    for command, symbol in (
        ("circ", "°"),
        ("pi", "π"),
        ("infty", "∞"),
        ("cap", "∩"),
        ("cup", "∪"),
        ("le", "≤"),
        ("ge", "≥"),
        ("times", "×"),
        ("setminus", "∖"),
    ):
        value = re.sub(rf"\\+{command}(?![A-Za-z])", symbol, value)
    return value.replace(r"\{", "{").replace(r"\}", "}")


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "arialbd.ttf" if bold else "arial.ttf"
    return ImageFont.truetype(f"C:/Windows/Fonts/{name}", size)


def _wrapped_lines(
    draw: ImageDraw.ImageDraw, value: str, font: ImageFont.FreeTypeFont, width: int
) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in value.split():
        candidate = f"{current} {word}" if current else word
        if current and draw.textlength(candidate, font=font) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _draw_field(
    draw: ImageDraw.ImageDraw,
    label: str,
    value: str,
    left: int,
    top: int,
    font: ImageFont.FreeTypeFont,
    label_font: ImageFont.FreeTypeFont,
) -> int:
    draw.text((left, top), label, font=label_font, fill="#263b53")
    top += 25
    for line in _wrapped_lines(draw, value, font, CELL_WIDTH - 2 * MARGIN):
        draw.text((left, top), line, font=font, fill="#222222")
        top += 23
    return top + 8


def render_sheets(
    report_path: Path, artifact_dir: Path, catalog_path: Path
) -> list[Path]:
    """Render every catalog SVG beside its input and review oracle."""
    report = json.loads(report_path.read_text(encoding="utf-8"))
    cases = report["cases"]
    catalog = {case["test_id"]: case for case in load_cases(catalog_path)}
    output_dir = artifact_dir / "contact_sheets"
    output_dir.mkdir(parents=True, exist_ok=True)
    body_font = _font(18)
    label_font = _font(18, bold=True)
    title_font = _font(23, bold=True)
    paths = []
    per_sheet = COLUMNS * ROWS
    for offset in range(0, len(cases), per_sheet):
        image = Image.new("RGB", (COLUMNS * CELL_WIDTH, ROWS * CELL_HEIGHT), "white")
        draw = ImageDraw.Draw(image)
        for index, case in enumerate(cases[offset : offset + per_sheet]):
            column = index % COLUMNS
            row = index // COLUMNS
            left = column * CELL_WIDTH
            top = row * CELL_HEIGHT
            test_id = case["test_id"]
            source = catalog[test_id]
            draw.rectangle(
                (left, top, left + CELL_WIDTH - 1, top + CELL_HEIGHT - 1),
                outline="gray",
            )
            draw.text(
                (left + MARGIN, top + 14),
                f"{test_id}  |  {case['acceptance']}",
                font=title_font,
                fill="#142c46",
            )
            visual_box = (
                left + MARGIN,
                top + VISUAL_TOP,
                left + CELL_WIDTH - MARGIN,
                top + VISUAL_TOP + VISUAL_HEIGHT,
            )
            draw.rectangle(visual_box, outline="#d0d7de")
            svg_path = artifact_dir / test_id / "visual.svg"
            if not svg_path.is_file():
                draw.text(
                    (left + MARGIN + 16, top + VISUAL_TOP + 16),
                    case["pipeline_status"],
                    font=label_font,
                    fill="#586574",
                )
            else:
                with fitz.open(svg_path) as document:
                    pixmap = document[0].get_pixmap(
                        matrix=fitz.Matrix(2, 2), alpha=False
                    )
                visual = Image.frombytes(
                    "RGB", (pixmap.width, pixmap.height), pixmap.samples
                )
                visual = ImageOps.contain(
                    visual, (CELL_WIDTH - 2 * MARGIN - 20, VISUAL_HEIGHT - 20)
                )
                image.paste(
                    visual,
                    (
                        left + (CELL_WIDTH - visual.width) // 2,
                        top + VISUAL_TOP + (VISUAL_HEIGHT - visual.height) // 2,
                    ),
                )
            text_top = top + VISUAL_TOP + VISUAL_HEIGHT + 12
            for label, field in (
                ("Đề", "request"),
                ("Hình kỳ vọng", "expected_output"),
                ("Oracle đối chiếu", "oracle"),
            ):
                text_top = _draw_field(
                    draw,
                    label,
                    _review_text(source[field]),
                    left + MARGIN,
                    text_top,
                    body_font,
                    label_font,
                )
            if text_top > top + CELL_HEIGHT:
                raise ValueError(f"Review text exceeds cell for {test_id}")
        path = output_dir / f"sheet_{offset // per_sheet + 1:02d}.png"
        image.save(path)
        paths.append(path)
    return paths


def main() -> None:
    """Create contact sheets from a completed local acceptance evidence pack."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        default=(
            Path("artifacts/acceptance_catalog_eval.json")
            if Path("artifacts/acceptance_catalog_eval.json").exists()
            else Path("artifacts/acceptance_catalog_tikz_current.json")
        ),
    )
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=Path("artifacts/acceptance_catalog_current"),
    )
    parser.add_argument(
        "--catalog", type=Path, default=Path("docs/acceptance_catalog.md")
    )
    args = parser.parse_args()
    for path in render_sheets(args.report, args.artifact_dir, args.catalog):
        print(path)


if __name__ == "__main__":
    main()
