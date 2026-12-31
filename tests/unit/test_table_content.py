"""Tests for how the cells and the caption of a Markdown table reach LaTeX.

A value that lands under the wrong header is worse than a failed build, because
nothing tells the author. These tests pin each cell to its column, whatever the
cell holds: nothing at all, special characters or inline maths.
"""

import logging
import re

import pytest

from rxiv_maker.converters.md2tex import convert_markdown_to_latex
from rxiv_maker.converters.table_processor import convert_tables_to_latex


def latex_rows(latex: str) -> list[list[str]]:
    """Return the cells of every row of the LaTeX table, header row first."""
    rows = [line[: -len("\\\\")] for line in latex.split("\n") if line.endswith("\\\\")]
    return [[cell.strip() for cell in re.split(r"(?<!\\)&", row)] for row in rows]


def table_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Return the warnings about table rows that were logged."""
    return [record.getMessage() for record in caplog.records if "Table row" in record.getMessage()]


class TestEmptyCells:
    """An empty cell keeps its place, so the other cells stay under their headers."""

    @pytest.mark.parametrize(
        ("row", "expected"),
        [
            pytest.param("| | round | 0.5 |", ["", "round", "0.5"], id="first"),
            pytest.param("| kite | | 0.5 |", ["kite", "", "0.5"], id="middle"),
            pytest.param("| kite | round | |", ["kite", "round", ""], id="last"),
            pytest.param("| | | 0.5 |", ["", "", "0.5"], id="first two"),
            pytest.param("| kite | | |", ["kite", "", ""], id="last two"),
            pytest.param("| | | |", ["", "", ""], id="all"),
            pytest.param("||round|0.5|", ["", "round", "0.5"], id="first, no spaces"),
        ],
    )
    def test_empty_data_cell_keeps_its_column(self, row, expected, caplog):
        """Empty cells at the start, middle and end of a row stay where they are."""
        table = f"| Toy | Shape | Mass |\n|---|---|---|\n{row}\n"

        assert latex_rows(convert_tables_to_latex(table)) == [["Toy", "Shape", "Mass"], expected]
        assert table_warnings(caplog) == []

    @pytest.mark.parametrize(
        ("header", "expected"),
        [
            pytest.param("| | Red | Blue |", ["", "Red", "Blue"], id="first"),
            pytest.param("| Toy | | Blue |", ["Toy", "", "Blue"], id="middle"),
            pytest.param("| Toy | Red | |", ["Toy", "Red", ""], id="last"),
        ],
    )
    def test_blank_heading_keeps_its_column(self, header, expected):
        """A blank header cell, common above row names, still counts as a column."""
        table = f"{header}\n|---|---|---|\n| kite | 3 | 4 |\n"

        assert latex_rows(convert_tables_to_latex(table)) == [expected, ["kite", "3", "4"]]

    def test_grouped_rows_with_blank_first_cells(self):
        """Rows that leave the group name blank keep their values in place."""
        table = """| Toy | Shape | Mass |
|---|---|---|
| kite | square | 0.4 |
| | round | 0.5 |
| ball | round | 0.6 |
"""

        assert latex_rows(convert_tables_to_latex(table))[1:] == [
            ["kite", "square", "0.4"],
            ["", "round", "0.5"],
            ["ball", "round", "0.6"],
        ]


class TestRowLengthMismatch:
    """A row that does not match the header is reported and never shifted."""

    HEADER = "| Toy | Shape | Mass |\n|---|---|---|\n"

    def test_short_row_is_filled_on_the_right(self, caplog):
        """Missing cells become blanks at the end of the row, with a warning."""
        with caplog.at_level(logging.WARNING, logger="rxiv_maker"):
            latex = convert_tables_to_latex(self.HEADER + "| kite | square |\n")

        assert latex_rows(latex)[1] == ["kite", "square", ""]
        (warning,) = table_warnings(caplog)
        assert "2 instead of 3" in warning
        assert "| kite | square |" in warning

    def test_short_row_with_blank_first_cell_is_not_shifted(self, caplog):
        """A blank first cell counts as a cell when the row is also too short."""
        with caplog.at_level(logging.WARNING, logger="rxiv_maker"):
            latex = convert_tables_to_latex(self.HEADER + "| | square |\n")

        assert latex_rows(latex)[1] == ["", "square", ""]
        assert len(table_warnings(caplog)) == 1

    def test_long_row_names_what_was_left_out(self, caplog):
        """Cells beyond the header are left out, and the warning lists them."""
        with caplog.at_level(logging.WARNING, logger="rxiv_maker"):
            latex = convert_tables_to_latex(self.HEADER + "| kite | square | 0.4 | blue | new |\n")

        assert latex_rows(latex)[1] == ["kite", "square", "0.4"]
        (warning,) = table_warnings(caplog)
        assert "5 instead of 3" in warning
        assert '"blue", "new"' in warning

    def test_long_row_with_blank_first_cell_is_not_shifted(self, caplog):
        """A blank first cell is not used to absorb a surplus cell."""
        with caplog.at_level(logging.WARNING, logger="rxiv_maker"):
            latex = convert_tables_to_latex(self.HEADER + "| | square | 0.4 | blue |\n")

        assert latex_rows(latex)[1] == ["", "square", "0.4"]
        assert len(table_warnings(caplog)) == 1

    def test_warning_survives_square_brackets(self, caplog, capsys):
        """Square brackets in the row neither vanish from the log nor stop the build."""
        with caplog.at_level(logging.WARNING, logger="rxiv_maker"):
            convert_tables_to_latex(self.HEADER + "| kite [@roe2020] | end [/b] |\n")

        assert len(table_warnings(caplog)) == 1


def format_cell(cell: str, citation_style: str = "numbered") -> str:
    """Return the LaTeX of one data cell, taken from a whole converted table."""
    table = f"| Toy |\n|---|\n| {cell} |\n"
    return latex_rows(convert_tables_to_latex(table, citation_style=citation_style))[1][0]


class TestSpecialCharactersInCells:
    """Characters special to LaTeX print as typed, in bold and italic text too."""

    def test_percent_in_bold_heading_is_escaped(self):
        """A bare % in a bold heading would comment out the rest of the header row."""
        latex = convert_tables_to_latex("| **Share (%)** | **Mass** |\n|---|---|\n| 5 | 6 |\n")

        assert latex_rows(latex)[0] == [r"\textbf{Share (\%)}", r"\textbf{Mass}"]

    @pytest.mark.parametrize(
        ("cell", "expected"),
        [
            pytest.param("*Share (%)*", r"\textit{Share (\%)}", id="percent, italic"),
            pytest.param("**Nuts & bolts**", r"\textbf{Nuts \& bolts}", id="ampersand"),
            pytest.param("**Toy #4**", r"\textbf{Toy \#4}", id="hash"),
            pytest.param("**big_kite**", r"\textbf{big\_kite}", id="underscore"),
            pytest.param("**Price ($)**", r"\textbf{Price (\$)}", id="dollar"),
            pytest.param("**Price ($)** in %", r"\textbf{Price (\$)} in \%", id="percent outside"),
            pytest.param("**~5 min**", r"\textbf{\~{}5 min}", id="tilde"),
        ],
    )
    def test_bold_and_italic_words_are_escaped_too(self, cell, expected):
        """Formatting a cell does not change which characters are escaped."""
        assert format_cell(cell) == expected

    @pytest.mark.parametrize(
        "cell",
        [r"Share (\%)", r"\$5", r"big\_kite", r"Nuts \& bolts", r"Toy \#4", r"pi\~{n}ata"],
        ids=["percent", "dollar", "underscore", "ampersand", "hash", "accent"],
    )
    def test_characters_already_escaped_are_left_alone(self, cell):
        r"""A second backslash would turn ``\%`` into a line break and a comment."""
        assert format_cell(cell) == cell
        assert format_cell(rf"\textbf{{{cell}}}") == rf"\textbf{{{cell}}}"

    def test_labels_in_bold_are_not_escaped(self):
        """Citation keys and labels keep their underscores while the text is escaped."""
        assert format_cell("**[@roe_2020] at 5%**") == r"\textbf{\cite{roe_2020} at 5\%}"
        assert format_cell("**[@roe_2020] at 5%**", "author-date") == r"\textbf{\citep{roe_2020} at 5\%}"
        assert format_cell("**@fig:big_kite (%)**") == r"\textbf{Fig. \ref{fig:big_kite} (\%)}"

    def test_equation_reference_keeps_its_unbreakable_space(self):
        """The ~ that joins ``Eq.`` to its number is not text, so it is not escaped."""
        assert format_cell("see @eq:big_drop") == r"see Eq.~\ref{eq:big_drop}"
        assert format_cell("**see @eq:big_drop**") == r"\textbf{see Eq.~\ref{eq:big_drop}}"

    def test_code_spans_are_unchanged(self):
        """Code spans keep their own escaping next to bold text."""
        assert format_cell("**Share** `100%`") == r"\textbf{Share} \texttt{100\%}"

    @pytest.mark.parametrize(
        ("cell", "expected"),
        [
            pytest.param("`toy_kite.py`", r"\texttt{toy\_kite.py}", id="underscore"),
            pytest.param("`kite & bell`", r"\texttt{kite \& bell}", id="ampersand"),
            pytest.param(r"`toy\_kite.py`", r"\texttt{toy\_kite.py}", id="underscore already escaped"),
        ],
    )
    def test_code_spans_print_underscores_and_ampersands(self, cell, expected):
        """A file name in a code span used to stop the build."""
        assert format_cell(cell) == expected

    def test_compound_words_stay_hyphenated(self):
        r"""``\-`` only prints a hyphen at a line break, so the word lost it elsewhere."""
        assert format_cell("a user-friendly kite") == "a user-friendly kite"
        assert format_cell("**self-contained**") == r"\textbf{self-contained}"


class TestInlineMathsInCells:
    """Cells follow the maths rule of the body text."""

    @pytest.mark.parametrize(
        ("cell", "expected"),
        [
            pytest.param(r"$\rho$ = 0.9", r"$\rho$ = 0.9", id="Greek letter"),
            pytest.param("10$^{-5}$", "10$^{-5}$", id="exponent"),
            pytest.param(r"$x_1^2$ and $\hat{y}$", r"$x_1^2$ and $\hat{y}$", id="two formulas"),
            pytest.param("$a*b*c$", "$a*b*c$", id="asterisks"),
            pytest.param(r"**$\rho$ (%)**", r"\textbf{$\rho$ (\%)}", id="in bold"),
            pytest.param("*n* $< 5$ & 6%", r"\textit{n} $< 5$ \& 6\%", id="beside special characters"),
        ],
    )
    def test_inline_maths_is_kept(self, cell, expected):
        """Maths reaches LaTeX as written and the text around it is still escaped."""
        assert format_cell(cell) == expected

    def test_maths_in_a_heading_is_kept(self):
        """Headings use the same rule as data cells."""
        latex = convert_tables_to_latex("| $\\rho$ | **Mass ($\\mu$g)** |\n|---|---|\n| 5 | 6 |\n")

        assert latex_rows(latex)[0] == [r"$\rho$", r"\textbf{Mass ($\mu$g)}"]

    @pytest.mark.parametrize(
        ("cell", "expected"),
        [
            pytest.param("$5", r"\$5", id="alone"),
            pytest.param("costs $5 now", r"costs \$5 now", id="in words"),
            pytest.param("**$5**", r"\textbf{\$5}", id="in bold"),
            pytest.param(r"$x$ costs $5", r"$x$ costs \$5", id="next to maths"),
            pytest.param(r"\$5 at 5% to \$6", r"\$5 at 5\% to \$6", id="two, escaped"),
            pytest.param(r"\$5 at $\rho$ = 0.9", r"\$5 at $\rho$ = 0.9", id="escaped, next to maths"),
        ],
    )
    def test_literal_dollars_are_escaped(self, cell, expected):
        """A dollar sign that opens no maths is money and prints as such."""
        assert format_cell(cell) == expected

    def test_code_span_with_dollars_is_not_maths(self):
        """Code spans win over maths, as in body text."""
        assert format_cell("`$y$` and $x$") == r"\texttt{\$y\$} and $x$"

    def test_percent_inside_maths_does_not_comment_out_the_row(self):
        """The bare % is escaped even though the maths is otherwise untouched."""
        assert format_cell("$<5%$ left") == r"$<5\%$ left"


class TestPercentInTableCaption:
    """A bare % in a caption would comment out the closing brace of ``\\caption``."""

    TABLE = "| Toy | Mass |\n|---|---|\n| kite | 5 |\n"

    @pytest.mark.parametrize(
        ("caption", "expected"),
        [
            pytest.param(
                "**Kites (%).** With 95% intervals.",
                r"\caption{\textbf{Kites (\%).} With 95\% intervals.}",
                id="bare",
            ),
            pytest.param(
                r"**Kites (\%).** With 95\% intervals.",
                r"\caption{\textbf{Kites (\%).} With 95\% intervals.}",
                id="escaped",
            ),
            pytest.param(
                r"**Kites.** At $p < 5\%$ or 5%.", r"\caption{\textbf{Kites.} At $p < 5\%$ or 5\%.}", id="beside maths"
            ),
        ],
    )
    @pytest.mark.parametrize("is_supplementary", [False, True], ids=["main", "supplementary"])
    def test_percent_is_escaped_once(self, caption, expected, is_supplementary):
        r"""Both ``%`` and the common workaround ``\%`` print one percent sign."""
        markdown = f"{self.TABLE}\n{{#stable:kites}} {caption}\n"

        assert expected in convert_markdown_to_latex(markdown, is_supplementary=is_supplementary)

    @pytest.mark.parametrize("percent", ["%", r"\%"], ids=["bare", "escaped"])
    def test_percent_in_a_caption_above_the_table(self, percent):
        """Captions of the form ``Table 1: ...`` follow the same rule."""
        markdown = f"Table 1: With 95{percent} intervals\n\n{self.TABLE}"

        assert r"\caption{With 95\% intervals}" in convert_markdown_to_latex(markdown)
