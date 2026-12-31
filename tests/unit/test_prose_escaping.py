"""``&``, ``#`` and ``_`` typed in running text reach the PDF."""

import pytest

from rxiv_maker.converters.md2tex import convert_markdown_to_latex
from rxiv_maker.converters.text_formatters import escape_prose

TYPED = "R&D kite_string #3"
PRINTED = r"R\&D kite\_string \#3"


@pytest.mark.parametrize(
    "markdown",
    [
        "{} flies.",
        "**{}** flies.",
        "*{}* flies.",
        "## {}\n\nIt flies.",
        "- {}\n- wind",
        "[{}](https://example.org/a_b)",
        "![](FIGURES/kite_photo.png)\n{{#fig:kite_photo}} **{}.** It flies.",
        "| Toy |\n|---|\n| kite |\n\n{{#table:kite_toys}} **{}.** It flies.",
    ],
    ids=["body", "bold", "italic", "heading", "list", "link text", "figure caption", "table caption"],
)
def test_characters_are_escaped_in_running_text(markdown):
    """Every place that holds prose escapes the three characters."""
    latex = convert_markdown_to_latex(markdown.format(TYPED))
    assert PRINTED in latex
    assert "kite_string" not in latex


@pytest.mark.parametrize(
    "latex",
    [
        PRINTED,
        r"\ref{fig:red_kite} \cite{kite_2020,wind_2021} \label{tab:a_b}",
        r"\url{https://example.org/a_b?c=1&d=2} \includegraphics[width=1cm]{FIGURES/red_kite.png}",
        r"$a_1 & b$ and \(a_1\) and \[a_1 & b\] and \ensuremath{x_{a_b}}",
        r"\texttt{\detokenize{a_b & {c} #1}} \verb|a_b & #|",
        r"\begin{tabular}{ll} a & \begin{tabular}{l} b & c \end{tabular} & d \\ \end{tabular}",
        r"\begin{align*} a_1 &= b \\ c &= d \end{align*}",
        r"\newcommand{\kite}[2][x]{#1 & #2} \def\wind#1{#1_2}",
        r"\hyperref[sec:red_kite]{kite}",
    ],
    ids=["escaped", "references", "addresses", "maths", "code", "nested table", "align", "definitions", "hyperref"],
)
def test_latex_that_needs_the_characters_is_unchanged(latex):
    """Escaping these would break the build, a link or a reference."""
    assert escape_prose(latex) == latex


def test_prose_around_protected_latex_is_escaped():
    """The text of a link and the words after a table row environment are still prose."""
    assert escape_prose(r"\href{https://example.org/a_b}{a_b} \\[2pt] c_d") == (
        r"\href{https://example.org/a_b}{a\_b} \\[2pt] c\_d"
    )
    assert escape_prose(r"\begin{table}\begin{tabular}{l}a & b\end{tabular}\caption{a_b}\end{table}") == (
        r"\begin{table}\begin{tabular}{l}a & b\end{tabular}\caption{a\_b}\end{table}"
    )
