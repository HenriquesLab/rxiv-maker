"""PDF handling utilities for Rxiv-Maker."""

import os
import re
import shutil
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

from .platform import safe_print

# Common Latin letters that do not decompose under NFKD normalization and so
# need an explicit ASCII transliteration (e.g. ø, ß, ł).
_NON_DECOMPOSABLE_TRANSLITERATIONS = {
    "ø": "o",
    "Ø": "O",
    "ß": "ss",
    "ł": "l",
    "Ł": "L",
    "đ": "d",
    "Đ": "D",
    "ð": "d",
    "Ð": "D",
    "þ": "th",
    "Þ": "Th",
    "æ": "ae",
    "Æ": "Ae",
    "œ": "oe",
    "Œ": "Oe",
    "ı": "i",
}


def _strip_accents(text: str) -> str:
    """Transliterate accented characters to plain ASCII.

    Converts characters like ``í`` -> ``i`` and ``ñ`` -> ``n`` so that generated
    filenames are portable to systems that cannot handle non-ASCII (e.g. latin1)
    filenames. Letters that do not decompose under NFKD (ø, ß, ł, ...) are mapped
    explicitly; any remaining non-ASCII characters are dropped.

    Args:
        text: The text to transliterate.

    Returns:
        An ASCII-only version of the input text.
    """
    # Handle explicit transliterations first (these do not decompose via NFKD).
    text = "".join(_NON_DECOMPOSABLE_TRANSLITERATIONS.get(ch, ch) for ch in text)
    # Decompose remaining accented characters and drop the combining marks.
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Drop any non-ASCII characters that still remain.
    return without_marks.encode("ascii", "ignore").decode("ascii")


def get_custom_pdf_filename(yaml_metadata: dict[str, Any]) -> str:
    """Generate custom PDF filename from metadata.

    Args:
        yaml_metadata: The YAML metadata dictionary.

    Returns:
        Custom PDF filename in format: year__lead_author_et_al__rxiv.pdf
    """
    current_year = str(datetime.now().year)

    # Extract date (year only)
    date = yaml_metadata.get("date", current_year)
    year = date[:4] if isinstance(date, str) and len(date) >= 4 else current_year

    # Extract lead_author from title metadata
    title_info = yaml_metadata.get("title", {})
    if isinstance(title_info, list):
        # Find lead_author in the list
        lead_author = None
        for item in title_info:
            if isinstance(item, dict) and "lead_author" in item:
                lead_author = item["lead_author"]
                break
        if not lead_author:
            lead_author = "unknown"
    elif isinstance(title_info, dict):
        lead_author = title_info.get("lead_author", "unknown")
    else:
        lead_author = "unknown"

    # Clean the lead author name: strip accents (for filesystem portability),
    # turn a LaTeX ampersand into "and" and drop other LaTeX escapes and braces
    # (co-first authors such as "Smith \& Jones"), remove spaces, make lowercase.
    lead_author_clean = re.sub(r"\\?&", " and ", _strip_accents(lead_author))
    lead_author_clean = re.sub(r"[\\{}]", "", lead_author_clean)
    lead_author_clean = re.sub(r"\s+", " ", lead_author_clean).strip()
    lead_author_clean = lead_author_clean.lower().replace(".", "")
    # Any other run of unsafe characters (commas, apostrophes, spaces) becomes one underscore.
    lead_author_clean = re.sub(r"[^a-z0-9-]+", "_", lead_author_clean).strip("_") or "unknown"

    # Generate filename: year__lead_author_et_al__rxiv.pdf
    filename = f"{year}__{lead_author_clean}_et_al__rxiv.pdf"

    return filename


def copy_pdf_to_manuscript_folder(
    output_dir: str, yaml_metadata: dict[str, Any], manuscript_dir: str | None = None
) -> Path | None:
    """Copy the generated PDF to the manuscript folder with proper naming.

    Args:
        output_dir: Directory containing the generated PDF.
        yaml_metadata: Metadata dictionary from YAML config.
        manuscript_dir: Optional path to the manuscript directory. If not provided,
                       uses MANUSCRIPT_PATH environment variable.

    Returns:
        Path to the copied PDF file, or None if copy failed.
    """
    # Determine manuscript directory and name
    if manuscript_dir:
        manuscript_path = manuscript_dir
        manuscript_name = os.path.basename(manuscript_path.rstrip("/"))
    else:
        # Fallback to environment variable for backward compatibility
        manuscript_path = os.getenv("MANUSCRIPT_PATH", "MANUSCRIPT")
        manuscript_name = os.path.basename(manuscript_path.rstrip("/"))

    # The LaTeX build generates PDF with the same name as the .tex file
    # Check for both the manuscript_name.pdf and default MANUSCRIPT.pdf
    output_pdf = Path(output_dir) / f"{manuscript_name}.pdf"
    if not output_pdf.exists():
        # Fallback to MANUSCRIPT.pdf (default LaTeX output name)
        output_pdf = Path(output_dir) / "MANUSCRIPT.pdf"
    if not output_pdf.exists():
        print(f"Warning: PDF not found at {output_pdf}")
        return None

    # Generate custom filename
    custom_filename = get_custom_pdf_filename(yaml_metadata)

    # Check if we're already in the manuscript directory by looking for 01_MAIN.md
    current_dir = Path.cwd()
    if (current_dir / "01_MAIN.md").exists():
        # We're already in the manuscript directory
        manuscript_pdf_path = current_dir / custom_filename
    else:
        # We're in the parent directory, use the manuscript_path subdirectory
        manuscript_pdf_path = Path(manuscript_path).resolve() / custom_filename

    try:
        shutil.copy2(output_pdf, manuscript_pdf_path)
        safe_print(f"PDF copied to manuscript folder: {manuscript_pdf_path}", "✅", "[OK]")
        return manuscript_pdf_path
    except Exception as e:
        print(f"Error copying PDF: {e}")
        return None


def copy_pdf_to_base(output_dir: str, yaml_metadata: dict[str, Any]) -> Path | None:
    """Backward compatibility function - delegates to copy_pdf_to_manuscript_folder.

    Args:
        output_dir: Directory containing the generated PDF.
        yaml_metadata: Metadata dictionary from YAML config.

    Returns:
        Path to the copied PDF file, or None if copy failed.
    """
    return copy_pdf_to_manuscript_folder(output_dir, yaml_metadata)
