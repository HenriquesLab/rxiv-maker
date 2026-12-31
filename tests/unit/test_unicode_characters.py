"""The document class declares the Unicode characters that scientific text contains.

pdflatex drops a character that is not declared and carries on, so an undeclared
minus sign turns -5 into 5. This test needs no LaTeX installation; the integration
test of the same name compiles the characters.
"""

import re
from pathlib import Path

import pytest

CLASS_FILE = Path(__file__).parents[2] / "src" / "tex" / "style" / "rxiv_maker_style.cls"


@pytest.mark.parametrize(
    "characters",
    [
        pytest.param("−×±∓÷·≤≥≠≈∼∝≪≫∞∂∇√∑∫∈∉⊂∪∩∅⩽⩾≲≳✓", id="signs and relations"),
        pytest.param("αβγδεζηθικλμνξοπρςστυφχψω", id="small Greek"),
        pytest.param("ΓΔΘΛΞΠΣΥΦΨΩ", id="capital Greek"),
        pytest.param("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾", id="superscripts"),
        pytest.param("ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", id="superscript letters"),
        pytest.param("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₙₘ", id="subscripts"),
        pytest.param("µ°′″‴\u2002\u2003\u2005\u2009\u200a\u202f\u2060", id="units and spaces"),
        pytest.param("←↑→↓↔⇐⇒⇔↦⟶", id="arrows"),
    ],
)
def test_characters_are_declared(characters):
    """Every character has a declaration of its own in the class file."""
    source = CLASS_FILE.read_text(encoding="utf-8")
    declared = {int(code, 16) for code in re.findall(r"^\s*\\[\w@]+\{([0-9A-F]{4})\}\{", source, flags=re.MULTILINE)}

    assert [character for character in characters if ord(character) not in declared] == []
