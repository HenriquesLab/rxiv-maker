"""The build warns when pdflatex leaves a character out of the PDF."""

import pytest

from rxiv_maker.engines.operations.build_manager import BuildManager


@pytest.fixture
def warnings_for(tmp_path):
    """Return a function that gives the messages logged for a pdflatex log."""

    def warnings_(log_text: str) -> list[tuple[str, str]]:
        log_file = tmp_path / "toys.log"
        log_file.write_text(log_text, encoding="utf-8")
        manager = BuildManager.__new__(BuildManager)
        messages: list[tuple[str, str]] = []
        manager.log = lambda message, level="INFO": messages.append((level, message))
        manager._warn_about_lost_characters(log_file)
        return messages

    return warnings_


def test_lost_characters_are_named_once(warnings_for):
    """Both forms of the pdflatex message count, and repeats are merged."""
    undeclared = "! LaTeX Error: Unicode character ♞ (U+265E)\n               not set up for use with LaTeX.\n"
    no_glyph = "Missing character: There is no ^^A in font cmr10!\n"

    assert warnings_for(undeclared * 2 + no_glyph) == [("WARNING", "Characters missing from the PDF: ♞ (U+265E), ^^A")]


def test_clean_log_gives_no_warning(warnings_for):
    """TikZ writes nullfont messages for text that was never meant to print."""
    assert warnings_for("Missing character: There is no ; in font nullfont!\nOutput written on toys.pdf\n") == []
