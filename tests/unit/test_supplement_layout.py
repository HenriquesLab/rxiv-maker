"""The supplement_layout option, table widths and type size, and the faults fixed with them."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from rxiv_maker.config.validator import ConfigValidator
from rxiv_maker.converters.md2tex import convert_markdown_to_latex
from rxiv_maker.converters.section_processor import map_section_title_to_key
from rxiv_maker.engines.operations.build_manager import BuildManager
from rxiv_maker.processors.supplement_layout import caption_title, wants_one_per_page
from rxiv_maker.processors.template_processor import generate_supplementary_tex
from rxiv_maker.validators.citation_validator import CitationValidator
from rxiv_maker.validators.latex_error_parser import LaTeXErrorParser
from rxiv_maker.validators.reference_validator import ReferenceValidator

SUPPLEMENT = """# Supplementary Information

## Supplementary Note

{#snote:wind} **Wind and *red* kites**

The wind blew. This table moves:

| Kite | Wind |
|---|---|
| One | Two |

{#stable:moved} **A table in a note.** See @snote:wind.

| No | caption |
|---|---|
| One | Two |

## Supplementary Tables

| Kite | Remarks |
|---|---|
| One | Flew |

{#stable:widths widths="1 3" fontsize="8"} **Widths.** Made up.

{{tex:
\\begin{stable*}[ht]
\\begin{tabular}{|l|l|}
A & B
\\end{tabular}
\\caption{Kites in \\textit{E. coli} blue \\cite{kite2020}. More words.}
\\label{stable:raw}
\\end{stable*}
}}

## Supplementary Figures

![Kites](FIGURES/kites.pdf)
{#sfig:kites} **Kites.** Made up.
"""

VIDEOS = """
## Supplementary Videos

Words above the first video.

![Kites](FIGURES/kites.pdf)
{#svideo:rise url="https://example.com/rise"} **Kites rise. Strings hold.** Made up.

{#svideo:fall} **Kites fall.** No still.
"""


@pytest.fixture
def build_tex(tmp_path):
    """Return a function that gives Supplementary.tex for a supplement and a layout."""

    def build(supplement=SUPPLEMENT, **config):
        (tmp_path / "02_SUPPLEMENTARY_INFO.md").write_text(supplement, encoding="utf-8")
        generate_supplementary_tex(tmp_path, {"title": "Kites", **config}, str(tmp_path))
        return (tmp_path / "Supplementary.tex").read_text(encoding="utf-8")

    return build


class TestOnePage:
    """supplement_layout: one_per_page."""

    def test_default_is_flow(self, build_tex):
        plain = build_tex()
        assert plain == build_tex(supplement_layout="flow")
        assert "rxivoneperpage" not in plain and "rxivcontents" not in plain

    def test_unknown_layout_falls_back_to_flow(self):
        assert not wants_one_per_page({"supplement_layout": "sideways"})
        assert not wants_one_per_page(None)

    def test_figures_then_tables_then_notes(self, build_tex):
        tex = build_tex(supplement_layout="one_per_page")
        places = [
            tex.index(text)
            for text in (
                "\\rxivsupplementsection{Supplementary Figures}",
                "\\label{sfig:kites}",
                "\\rxivsupplementsection{Supplementary Tables}",
                "\\label{stable:moved}",
                "\\label{stable:widths}",
                "\\label{stable:raw}",
                "\\rxivsupplementnotes{Supplementary Note}",
                "The wind blew.",
            )
        ]
        assert places == sorted(places)

    def test_contents_list(self, build_tex):
        tex = build_tex(supplement_layout="one_per_page")
        contents = tex.split("\\begin{rxivcontents}\n")[1].split("\n\\end{rxivcontents}")[0]
        assert contents.splitlines() == [
            "\\rxivcontentsheading{Supplementary Figures}",
            "\\rxivcontentsline{rxivsi:sfigure:1}{Figure~}{Kites}",
            "\\rxivcontentsheading{Supplementary Tables}",
            "\\rxivcontentsline{rxivsi:stable:1}{Table~}{A table in a note}",
            "\\rxivcontentsline{rxivsi:stable:2}{Table~}{Widths}",
            "\\rxivcontentsline{rxivsi:stable:3}{Table~}{Kites in \\textit{E. coli} blue}",
            "\\rxivcontentsheading{Supplementary Note}",
            "\\rxivcontentsline{rxivsi:note:1}{}{Wind and \\textit{red} kites}",
        ]

    def test_videos_stand_between_figures_and_tables(self, build_tex):
        tex = build_tex(SUPPLEMENT + VIDEOS, supplement_layout="one_per_page")
        places = [
            tex.index(text)
            for text in (
                "\\label{sfig:kites}",
                "\\rxivsupplementsection{Supplementary Videos}\n",
                "Words above the first video.",
                "\\label{svideo:rise}",
                "\\label{svideo:fall}",
                "\\rxivsupplementsection{Supplementary Tables}",
            )
        ]
        assert places == sorted(places)
        assert tex.count("\\begin{svideo}") == 2
        assert (
            "\\rxivcontentsline{rxivsi:sfigure:1}{Figure~}{Kites}\n"
            "\\rxivcontentsheading{Supplementary Videos}\n"
            "\\rxivcontentsline{rxivsi:svideo:1}{Video~}{Kites rise. Strings hold}\n"
            "\\rxivcontentsline{rxivsi:svideo:2}{Video~}{Kites fall}\n"
            "\\rxivcontentsheading{Supplementary Tables}\n"
        ) in tex

    def test_video_in_a_note_moves_to_the_videos(self, build_tex):
        tex = build_tex(
            "## Supplementary Notes\n\n{#snote:a} **Note**\n\nWords.\n\n{#svideo:fall} **Kites fall.** Made up.\n",
            supplement_layout="one_per_page",
        )
        assert tex.index("\\rxivsupplementsection{Supplementary Videos}") < tex.index("\\label{svideo:fall}")
        assert tex.index("\\label{svideo:fall}") < tex.index("Words.")

    @pytest.mark.parametrize("layout", ["flow", "one_per_page"])
    def test_video_legend_converts_citations_and_references(self, build_tex, layout):
        tex = build_tex(
            "## Supplementary Videos\n\n{#svideo:a} **Kites [@title2022].** From [@kite2020;@wind2021] and \\cite{old2019}; "
            "see @sfig:kites, @stable:kites, @snote:wind and @svideo:a. Write to a@example.com.\n",
            supplement_layout=layout,
        )
        assert "\\cite{kite2020,wind2021} and \\cite{old2019}" in tex
        for label in ("sfig:kites", "stable:kites", "snote:wind", "svideo:a"):
            assert f"\\ref{{{label}}}" in tex
            assert f"@{label}" not in tex
        assert "a@example.com" in tex
        assert "\\suppvideo{Kites \\cite{title2022}.}" in tex
        if layout == "one_per_page":
            assert "{Video~}{Kites}" in tex

    def test_flow_keeps_videos_in_the_section_above(self, build_tex):
        tex = build_tex(SUPPLEMENT + VIDEOS)
        assert "{svideo}" not in tex
        assert tex.index("\\label{sfig:kites}") < tex.index("\\section*{Supplementary Videos}")
        assert "\\needspace{0.5\\textheight}" in tex

    def test_table_without_caption_stays_in_its_note(self, build_tex):
        note = build_tex(supplement_layout="one_per_page").split("The wind blew.")[1]
        assert "\\begin{rxivuncaptioned}" in note and "stable" not in note

    def test_side_rules_go_except_in_latex_tables(self, build_tex):
        tex = build_tex(supplement_layout="one_per_page")
        assert "{@{}ll@{}}" in tex
        assert "\\begin{tabular}{|l|l|}" in tex
        assert "{|l|l|}" in build_tex()

    def test_example_in_a_listing_is_no_element(self, build_tex):
        listing = "```latex\n\\begin{figure}\n\\caption{Example}\n\\end{figure}\n```"
        tex = build_tex(
            f"## Supplementary Notes\n\n{{#snote:a}} **Note**\n\nWords.\n\n{listing}\n",
            supplement_layout="one_per_page",
        )
        assert "rxivsupplementsection" not in tex
        assert tex.index("Words.") < tex.index("{Example}")

    def test_section_given_twice_keeps_all_its_text(self, build_tex):
        twice = "## Supplementary Notes\n\nFirst kite.\n\n## Supplementary Notes\n\nSecond kite.\n"
        assert all(words in build_tex(twice) for words in ("First kite.", "Second kite."))

    @pytest.mark.parametrize(
        ("caption", "title"),
        [
            ("\\caption{\\textbf{Red kites.} Words.}", "Red kites"),
            ("\\caption{\\textbf{a)} Red kites. Words.}", "Red kites"),
            ("\\caption{Do red kites fly? Words.}", "Do red kites fly?"),
            ("\\caption[Short]{\\textbf{Long.} Words.}", "Short"),
            ("\\caption[]{Continued.}", ""),
            ("\\centering", None),
        ],
    )
    def test_title(self, caption, title):
        assert caption_title(caption) == title

    def test_config_schema_knows_the_option(self, tmp_path):
        schema = str(ConfigValidator()._load_validation_schemas())
        assert "one_per_page" in schema

    @pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex is not installed")
    def test_pages_of_the_pdf(self, build_tex, tmp_path):
        """Every element has a page, and one that is too tall is shrunk and keeps its caption."""
        rows = "\n".join(f"| Kite {number} | Flew |" for number in range(90))
        table = f"| Kite | Remarks |\n|---|---|\n{rows}\n\n{{#stable:LABEL}} **Tall.** Made up.\n\n"
        full_page = "{{tex:\n\\begin{stable*}\n\\rule{1pt}{0.93\\textheight}\n\\caption{Fits.}\n\\end{stable*}\n}}\n\n"
        head, tail = SUPPLEMENT.split("## Supplementary Figures")
        build_tex(
            head
            + table.replace("LABEL", "tall")
            + full_page
            + table.replace("LABEL", "turned rotate=90")
            + "## Supplementary Figures"
            + tail
            + VIDEOS,
            supplement_layout="one_per_page",
        )
        shutil.copy(Path(__file__).parents[2] / "src/tex/style/rxiv_maker_style.cls", tmp_path)
        (tmp_path / "kites.tex").write_text(
            "\\documentclass{rxiv_maker_style}\\leadauthor{Kite}\\shorttitle{Kites}\\setkeys{Gin}{draft}\n"
            "\\begin{document}\\onecolumn\n\\input{Supplementary.tex}\n\\end{document}\n",
            encoding="utf-8",
        )
        figure = tmp_path / "FIGURES"
        figure.mkdir()
        (figure / "kites.tex").write_text("\\documentclass{standalone}\\begin{document}Kites\\end{document}")
        subprocess.run(["pdflatex", "kites.tex"], cwd=figure, capture_output=True, check=True, timeout=60)
        for _ in range(2):
            subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "kites.tex"], cwd=tmp_path, capture_output=True, timeout=60
            )

        log = (tmp_path / "kites.log").read_text(encoding="utf-8", errors="replace")
        assert not re.findall(r"^!.*", log, flags=re.MULTILINE)
        pages = dict(
            re.findall(r"newlabel\{rxivsi:([\w:]+)\}\{\{[^}]*\}\{(\d+)\}", (tmp_path / "kites.aux").read_text())
        )
        assert pages == {
            "sfigure:1": "2",
            "svideo:1": "3",
            "svideo:2": "4",
            **{f"stable:{number}": str(number + 4) for number in range(1, 7)},
            "note:1": "11",
        }
        assert re.search(r"newlabel\{svideo:fall\}\{\{2\}\{4\}", (tmp_path / "kites.aux").read_text())
        assert "rxiv-maker: table S4 printed at" in log
        assert "rxiv-maker: table S5 printed at" not in log
        assert "Output written on kites.pdf (11 pages" in log


class TestTableAttributes:
    """widths and fontsize in the line under a table."""

    TABLE = "| A | B | C |\n|---|---|---|\n| 1 | 2 | 3 |\n\n{{#table:kites {}}} **Kites.** Made up.\n"

    def test_shares_add_up_to_the_column_count(self):
        tex = convert_markdown_to_latex(self.TABLE.format('widths="1, 3 40pt" fontsize="7.5"'))
        assert re.findall(r"hsize=([\d.]+)", tex) == ["0.5000", "1.5000"]
        assert "p{40pt}" in tex
        assert "\\fontsize{7.5}{9.0}\\selectfont\n\\begin{tabularx}" in tex

    def test_fixed_widths_alone(self):
        tex = convert_markdown_to_latex(self.TABLE.format('widths="2cm 30pt 1in"'))
        assert tex.count("p{") == 3 and "tabularx" not in tex

    @pytest.mark.parametrize("widths", ["1 2", "1 2 wide", "0 1 1"])
    def test_unusable_widths_are_left_out(self, widths):
        assert "{|l|l|l|}" in convert_markdown_to_latex(self.TABLE.format(f'widths="{widths}"'))


def test_italics_inside_bold():
    tex = convert_markdown_to_latex(
        "A **big *red* kite** and **two** more.\n\n| **A *red* kite** |\n|---|\n| **all *red*** |\n\n"
        "{#table:a} **Tiny *red* kites.** See @snote:wind.\n"
    )
    assert "\\textbf{big \\textit{red} kite} and \\textbf{two} more" in tex
    assert "\\textbf{A \\textit{red} kite}" in tex
    assert "\\textbf{all \\textit{red}}" in tex
    assert "\\textbf{Tiny \\textit{red} kites.} See \\ref{snote:wind}." in tex


@pytest.mark.parametrize("title", ["Acknowledgements", "Acknowledgments", "Acknowledgement", "Acknowledgment"])
def test_both_spellings_of_acknowledgements(title):
    assert map_section_title_to_key(title) == "acknowledgements"


def test_oversized_elements_are_named(tmp_path):
    log = tmp_path / "kites.log"
    log.write_text(
        "LaTeX Warning: Float too large for page by 115.2pt on input line 2.\n"
        "rxiv-maker: table S3 printed at 64 percent\n"
    )
    manager = BuildManager.__new__(BuildManager)
    messages = []
    manager.log = lambda message, level: messages.append((level, message))
    manager._warn_about_oversized_elements(log)
    assert [level for level, _ in messages] == ["WARNING", "WARNING"]
    assert "115pt" in messages[0][1]
    assert "table S3" in messages[1][1] and "64%" in messages[1][1]


class TestValidation:
    """Faults of rxiv validate."""

    def test_at_sign_in_latex_code_is_no_citation(self, tmp_path):
        (tmp_path / "03_REFERENCES.bib").write_text("@article{kite2020, title={Kites}}\n")
        (tmp_path / "01_MAIN.md").write_text(
            "# Kites\n\n{{tex:\n\\makeatletter\\def\\@captype{table}\n\\LT@hline\n}}\n\nSee @missing2020.\n"
        )
        messages = [(e.message, e.line_number) for e in CitationValidator(str(tmp_path)).validate().errors]
        assert [m for m in messages if "Undefined" in m[0]] == [("Undefined citation: 'missing2020'", 8)]

    def test_label_of_a_latex_table_counts(self, tmp_path):
        (tmp_path / "01_MAIN.md").write_text("# Kites\n\nSee @stable:raw and @stable:missing.\n")
        (tmp_path / "02_SUPPLEMENTARY_INFO.md").write_text("{{tex:\n\\label{stable:raw}\n}}\n")
        messages = [e.message for e in ReferenceValidator(str(tmp_path)).validate().errors]
        assert messages == ["Undefined stable reference: 'missing'"]

    def test_log_of_an_old_build_is_not_read(self, tmp_path):
        manuscript = tmp_path / "01_MAIN.md"
        manuscript.write_text("# Kites\n")
        log = tmp_path / "output" / f"{tmp_path.name}.log"
        log.parent.mkdir()
        log.write_text("! Undefined control sequence.\nl.4 \\kite\n")
        os.utime(manuscript, (1, 1))
        assert LaTeXErrorParser(str(tmp_path)).validate().has_errors
        os.utime(manuscript)
        os.utime(log, (1, 1))
        assert not LaTeXErrorParser(str(tmp_path)).validate().has_errors
