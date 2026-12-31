"""Compile Unicode characters with the real document class, wherever text can appear.

The function names contain "latex", so conftest skips these tests where LaTeX is not
installed.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader

from rxiv_maker.converters.md2tex import convert_markdown_to_latex

CLASS_FILE = Path(__file__).parents[2] / "src" / "tex" / "style" / "rxiv_maker_style.cls"

# pdflatex reports each of these and then leaves the character out
DROPPED = re.compile(r"Unicode character .*|Command \\\S+ invalid in math mode.*|Missing character.*")


@pytest.fixture
def compile_markdown(tmp_path):
    """Return a function that gives the dropped characters and the printed text."""

    def compile_(markdown: str) -> tuple[list[str], str]:
        shutil.copy(CLASS_FILE, tmp_path)
        source = f"\\documentclass{{rxiv_maker_style}}\n\\begin{{document}}\n{convert_markdown_to_latex(markdown)}\n"
        (tmp_path / "toys.tex").write_text(source + "\\end{document}\n", encoding="utf-8")
        for _ in range(2):  # the second run reads the headings and captions written by the first
            subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "toys.tex"], cwd=tmp_path, capture_output=True, timeout=120
            )
        log = (tmp_path / "toys.log").read_text(encoding="utf-8", errors="replace")
        printed = "".join(page.extract_text() for page in PdfReader(tmp_path / "toys.pdf").pages)
        return DROPPED.findall(log), re.sub(r"\s", "", printed)

    return compile_


def test_latex_prints_characters_in_every_place(compile_markdown):
    """Body, heading, caption, table cells and maths all accept the same characters."""
    typed = "−×±≤≥≈∞ραλσΔ⁻²⁴⁵ᵃ₂′‴→↑⇔↦⟶⩽≲≳∉∪∅✓\u2003\u200a\u2060"
    dropped, _ = compile_markdown(f"""## Kites {typed}

Kites {typed}, **bold {typed}**, *italic {typed}* and $x {typed}$.

| **Toy {typed}** | Maths |
|---|---|
| kite {typed} | $x {typed}$ |

{{#table:kites}} **Kites {typed}.** At {typed}.
""")

    assert dropped == []


def test_latex_prints_what_was_typed(compile_markdown):
    """A Greek letter in maths used to print the Latin letter in the same font slot."""
    _, printed = compile_markdown("Text ρ = −4.71, maths $σ = −8.62$, power 10⁻⁵, gas CO₂, range ≤ 7.")

    assert "Textρ=−4.71" in printed
    assert "mathsσ=−8.62" in printed
    assert "power10−5" in printed
    assert "gasCO2" in printed
    assert "range≤7" in printed


def test_latex_keeps_the_declarations_of_a_manuscript(compile_markdown):
    """Definitions in a {{tex:...}} block replace those of the class."""
    dropped, printed = compile_markdown(r"""{{tex:
\makeatletter
\expandafter\gdef\csname u8:\detokenize{≤}\endcsname{[own]}
\@namedef{u8:\detokenize{−}}{\ensuremath{-}}
\makeatother
}}

Range ≤ 7 and −4.71.
""")

    assert dropped == []
    assert "Range[own]7and−4.71" in printed


def test_latex_builds_despite_a_late_declaration(compile_markdown):
    r"""LaTeX refuses ``\DeclareUnicodeCharacter`` in the body, but the build goes on."""
    dropped, printed = compile_markdown(r"""{{tex:
\DeclareUnicodeCharacter{2264}{\ensuremath{\leq}}
}}

Range ≤ 7.
""")

    assert dropped == []
    assert "Range≤7" in printed
