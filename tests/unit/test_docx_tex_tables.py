"""Unit tests for rendering {{tex}} tables as images in DOCX export.

Covers the three pure layers of the feature:
  * the preprocessor emitting a recoverable sentinel (not a placeholder) for tables,
  * the content processor turning that sentinel into a ``tex_table`` section with
    its ``\\cite`` commands resolved to the DOCX citation numbers, and
  * the LaTeX-preparation helper that normalises a float/longtable down to a
    standalone-renderable ``tabular``.

The actual pdflatex -> png render is exercised in the integration suite (it needs
a LaTeX toolchain) and against the real manuscripts.
"""

import pytest

from rxiv_maker.exporters.docx_content_processor import (
    DocxContentProcessor,
    resolve_latex_citations,
)
from rxiv_maker.exporters.docx_writer import prepare_table_latex
from rxiv_maker.processors.markdown_preprocessor import MarkdownPreprocessor
from rxiv_maker.utils.label_extractor import LabelExtractor

STABLE_BLOCK = """Intro paragraph.

{{tex:
\\begin{stable}[h!]
\\small
\\begin{tabular}{|l|l|}
\\hline
\\textbf{Feature} & \\textbf{Tool} \\\\
\\hline
Input & PDB~\\cite{smith2020} \\\\
\\hline
\\end{tabular}
\\caption{\\textbf{A comparison.}}
\\label{stable:comparison}
\\end{stable}
}}

Outro paragraph.
"""

LONGTABLE_BLOCK = """{{tex:
\\small
\\begin{longtable}{|p{0.3\\textwidth}|p{0.3\\textwidth}|}
\\hline
\\textbf{A} & \\textbf{B} \\\\
\\hline
\\endfirsthead
\\hline
\\textbf{A} & \\textbf{B} \\\\
\\hline
\\endhead
one & two \\\\
\\hline
\\end{longtable}
}}
"""

INLINE_TEX = "See `{{tex:\\alpha}}` inline.\n\nText with {{tex:\\alpha}} mention.\n"


class TestStripTexBlocksEmitsSentinel:
    def test_table_block_becomes_sentinel_not_placeholder(self):
        out = MarkdownPreprocessor().process(STABLE_BLOCK, target_format="docx")
        assert "<<TEX_TABLE_START>>" in out
        assert "<<TEX_TABLE_END>>" in out
        # the raw tabular survives for later rendering
        assert "\\begin{tabular}" in out
        # the old placeholder is gone
        assert "refer to the PDF version" not in out

    def test_longtable_block_becomes_sentinel(self):
        out = MarkdownPreprocessor().process(LONGTABLE_BLOCK, target_format="docx")
        assert "<<TEX_TABLE_START>>" in out
        assert "\\begin{longtable}" in out

    def test_inline_block_unchanged(self):
        # An inline mention must not be treated as a table.
        out = MarkdownPreprocessor().process(INLINE_TEX, target_format="docx")
        assert "<<TEX_TABLE_START>>" not in out


def _word_content(markdown: str) -> list[str]:
    """Return what the Word file shows: the words of a paragraph, the code of a listing."""
    processed = MarkdownPreprocessor().process(markdown, target_format="docx")
    sections = DocxContentProcessor().parse(processed, {})["sections"]
    return [
        "".join(run["text"] for run in section["runs"]) if "runs" in section else section["content"]
        for section in sections
    ]


class TestBlocksThatTypesetNothing:
    """Blocks that only define macros or set layout have nothing to show in Word."""

    @pytest.mark.parametrize(
        "code",
        [
            pytest.param(
                "\\newcommand{\\kite}[1][red]{\\textbf{#1 kite}}\n"
                "\\renewcommand*\\arraystretch{1.3}\n"
                "\\providecommand\\bell{Bell}\n"
                "\\newenvironment{toys}[1]{\\begin{center}#1}{\\end{center}}",
                id="macros",
            ),
            pytest.param(
                "\\makeatletter\n"
                "\\long\\def\\kite#1{\\textbf{#1}}\n"
                "\\let\\toy=\\kite\n"
                "\\@namedef{u8:\\detokenize{−}}{\\ensuremath{-}}\n"
                "\\expandafter\\gdef\\csname u8:\\detokenize{≤}\\endcsname{\\ensuremath{\\leq}}\n"
                "\\makeatother",
                id="plain definitions",
            ),
            pytest.param(
                "\\DeclareUnicodeCharacter{2264}{\\ensuremath{\\leq}}\n"
                "\\DeclareUnicodeCharacter{2265}{\\ensuremath{\\geq}}",
                id="characters",
            ),
            pytest.param(
                "\\def\\sign#1#2{\\expandafter\\gdef\\csname u8:\\detokenize{#1}\\endcsname{#2}}\n"
                "\\sign{≤}{\\ensuremath{\\leq}}\\sign{−}{\\ensuremath{-}}",
                id="characters through a helper",
            ),
            pytest.param(
                "\\newcommand{\\sign}[2]{\\expandafter\\gdef\\csname u8:#1\\endcsname{#2}}\n"
                "\\newcommand{\\tight}{\\setlength{\\parskip}{0pt}}\n"
                "\\sign{≤}{\\ensuremath{\\leq}}\n\\tight",
                id="new commands as helpers",
            ),
            pytest.param(
                "\\setlength{\\parindent}{0pt}\n"
                "\\addtolength\\parskip{1ex}\n"
                "\\setcounter{figure}{0}\n"
                "\\parskip=6pt plus 1pt minus 1pt\n"
                "\\hyphenpenalty=1000",
                id="lengths and counters",
            ),
            pytest.param(
                "\\titlespacing*{\\section}{0pt}{1ex plus .2ex}{0.5ex}\n"
                "\\titleformat{\\section}[block]{\\large\\bfseries}{\\thesection}{1em}{}\n"
                "\\titleformat*{\\subsection}{\\itshape}\n"
                "\\captionsetup[figure]{font=small}",
                id="headings and captions",
            ),
            pytest.param("\\vspace*{-1ex}\n\\pagebreak[4]\n\\thispagestyle{empty}", id="page layout"),
            pytest.param("% kites come first\n\\clearpage % and bells later", id="remarks"),
            pytest.param("\\clearpage", id="single command"),
        ],
    )
    def test_block_is_left_out(self, code):
        assert _word_content(f"Before.\n\n{{{{tex:\n{code}\n}}}}\n\nAfter.\n") == ["Before.", "After."]
        assert _word_content(f"Before.\n\n{{{{tex: {code}}}}}\n\nAfter.\n") == ["Before.", "After."]

    @pytest.mark.parametrize(
        "code",
        [
            pytest.param("\\begin{quote}\nKites\n\\end{quote}", id="environment"),
            pytest.param("\\newcommand{\\kite}{Kite}\n\\kite{} and bell", id="macro and its use"),
            pytest.param("\\def\\show#1{\\textbf{#1}}\n\\show{Kites}", id="helper that prints"),
            pytest.param("\\def\\sign#1{\\gdef\\kite{#1}}\n\\sign{Kite}{and bell}", id="words after a helper"),
            pytest.param("\\setlength{\\parindent}{0pt}\nKites fly.", id="setting and words"),
            pytest.param("\\clearpage\n{\\small Kites}", id="group"),
            pytest.param("\\twocolumn[Kites]\n\\clearpage", id="wide heading"),
        ],
    )
    def test_block_with_content_is_still_listed(self, code):
        listing = "[LaTeX Content] (See PDF for proper rendering)"
        assert _word_content(f"Before.\n\n{{{{tex:\n{code}\n}}}}\n\nAfter.\n") == ["Before.", listing, code, "After."]

    @pytest.mark.parametrize(
        ("code", "shown"),
        [
            pytest.param("\\begin{center}\nKites\n\\end{center}", ["Kites"], id="centred"),
            pytest.param("\\newpage\n\\{\\}", ["\\{\\}"], id="printed braces"),
            pytest.param("\\clearpage\\section*{Kites}\nThey fly.", ["Kites", "They fly."], id="heading"),
            pytest.param("\\textbf{Red \\emph{kites}} at 5~m, 10\\%.", ["Red kites at 5\u00a0m, 10%."], id="text"),
        ],
    )
    def test_block_with_only_text_becomes_text(self, code, shown):
        processed = MarkdownPreprocessor().process(f"Before.\n\n{{{{tex:\n{code}\n}}}}\n", target_format="docx")
        sections = DocxContentProcessor().parse(processed, {})["sections"][1:]
        words = ["".join(run["text"] for run in s["runs"]) if "runs" in s else s["text"] for s in sections]
        assert words == shown

    def test_inline_reference_and_citation(self):
        markdown = (
            "See {{tex:Table~\\ref{stable:kites}}} and {{tex:\\cite{kite2020,bell2021}}}, not `{{tex:\\ref{fig:a}}}`."
        )
        processed = MarkdownPreprocessor().process(markdown, target_format="docx")
        assert processed.split() == "See @stable:kites and [@kite2020;@bell2021], not `{{tex:\\ref{fig:a}}}`.".split()

    def test_italics_in_bold_header(self):
        sections = DocxContentProcessor().parse("| **A *red* kite** |\n|---|\n| One |\n\nA **big *red* kite**.\n", {})[
            "sections"
        ]
        assert [(run["text"], run["bold"], run["italic"]) for run in sections[1]["runs"]][1:4] == [
            ("big ", True, False),
            ("red", True, True),
            (" kite", True, False),
        ]

    def test_table_attributes_do_not_reach_word(self):
        markdown = '| A |\n|---|\n| 1 |\n\n{#stable:kites widths="1" fontsize="8"} **Kites.** Made up.\n'
        table = DocxContentProcessor().parse(markdown, {})["sections"][0]
        assert (table["label"], table["caption"]) == ("stable:kites", "**Kites.** Made up.")
        assert LabelExtractor().extract_supplementary_table_labels(markdown) == {"kites": 1}

    def test_example_in_a_code_listing_is_kept(self):
        example = "{{tex:\n\\newcommand{\\kite}{Kite}\n\\setlength{\\parindent}{0pt}\n}}"
        assert _word_content(f"Before.\n\n```\n{example}\n```\n\nAfter.\n") == ["Before.", example, "After."]

    def test_words_between_two_blocks_are_kept(self):
        """The first block used to run on to the end of the second one."""
        first, second = "{{tex: \\textbf{Kites}}}", "{{tex:\n\\textbf{Bells}\n\\textbf{Drums}\n}}"
        assert "Kites fly high." in _word_content(f"{first}\n\nKites fly high.\n\n{second}\n")


class TestResolveLatexCitations:
    def test_single_cite_to_number(self):
        assert resolve_latex_citations("PDB~\\cite{smith2020}", {"smith2020": 7}) == "PDB~[7]"

    def test_multi_key_cite_to_numbers(self):
        out = resolve_latex_citations("\\cite{a,b}", {"a": 3, "b": 9})
        assert out == "[3, 9]"

    def test_unknown_key_kept_verbatim(self):
        out = resolve_latex_citations("\\cite{ghost}", {"smith2020": 7})
        assert "ghost" in out and "\\cite" not in out

    def test_escaped_cite_is_not_touched(self):
        # The syntax-reference table shows "\textbackslash cite\{x\}" literally.
        text = "\\textbackslash cite\\{mycitation\\}"
        assert resolve_latex_citations(text, {"mycitation": 1}) == text

    def test_cite_family_commands_resolved(self):
        cmap = {"a": 4, "b": 9}
        assert resolve_latex_citations("\\citep{a}", cmap) == "[4]"
        assert resolve_latex_citations("\\citet{a,b}", cmap) == "[4, 9]"
        assert resolve_latex_citations("\\autocite{b}", cmap) == "[9]"
        assert resolve_latex_citations("\\citep*{a}", cmap) == "[4]"

    def test_nonnumeric_cite_kept(self):
        # \citeauthor / \citeyear do not resolve to a number; leave them verbatim.
        cmap = {"a": 4}
        assert resolve_latex_citations("\\citeauthor{a}", cmap) == "\\citeauthor{a}"
        assert resolve_latex_citations("\\citeyear{a}", cmap) == "\\citeyear{a}"


class TestPrepareTableLatex:
    def test_strips_float_and_caption(self):
        raw = STABLE_BLOCK.split("{{tex:")[1].split("}}")[0].strip()
        out = prepare_table_latex(raw)
        assert out is not None
        assert "\\begin{tabular}" in out and "\\end{tabular}" in out
        assert "\\begin{stable}" not in out
        assert "\\caption" not in out and "\\label" not in out
        # size command preserved
        assert "\\small" in out

    def test_longtable_converted_to_tabular(self):
        raw = LONGTABLE_BLOCK.split("{{tex:")[1].split("}}")[0].strip()
        out = prepare_table_latex(raw)
        assert out is not None
        assert "\\begin{tabular}" in out
        assert "longtable" not in out
        # repeated-header machinery removed
        assert "\\endhead" not in out and "\\endfirsthead" not in out
        # exactly one header row kept
        assert out.count("\\textbf{A}") == 1

    def test_plain_prose_yields_none(self):
        assert prepare_table_latex("\\textbf{just text, no table}") is None


class TestStandaloneTableCaption:
    def test_percent_caption_becomes_section(self):
        # %{#stable:label} caption (the % hides it from LaTeX) must not leak.
        parsed = DocxContentProcessor().parse("%{#stable:comparison} **Comparison of tools.**\n", {})
        caps = [s for s in parsed["sections"] if s["type"] == "table_caption"]
        assert len(caps) == 1
        assert caps[0]["label"] == "stable:comparison"
        assert "Comparison of tools" in caps[0]["caption"]

    def test_plain_caption_becomes_section(self):
        parsed = DocxContentProcessor().parse("{#stable:vm_params} **Optical parameters.**\n", {})
        caps = [s for s in parsed["sections"] if s["type"] == "table_caption"]
        assert len(caps) == 1 and caps[0]["label"] == "stable:vm_params"

    def test_caption_above_table_attaches_below(self):
        # A %{#stable:x} caption authored above a {{tex}} block is attached to the
        # tex_table (rendered below the image), not left as a standalone section.
        md = (
            "%{#stable:comparison} **Comparison of tools.**\n\n"
            "{{tex:\n\\begin{stable}[h!]\n\\begin{tabular}{|l|l|}\n\\hline\n"
            "A & B \\\\\n\\hline\n\\end{tabular}\n\\end{stable}\n}}\n"
        )
        pre = MarkdownPreprocessor().process(md, target_format="docx")
        parsed = DocxContentProcessor().parse(pre, {})
        tex = [s for s in parsed["sections"] if s["type"] == "tex_table"]
        caps = [s for s in parsed["sections"] if s["type"] == "table_caption"]
        assert len(tex) == 1
        assert tex[0]["caption_label"] == "stable:comparison"
        assert "Comparison of tools" in tex[0]["caption_text"]
        assert len(caps) == 0  # attached, not left standalone

    def test_caption_below_md_table_not_double_emitted(self):
        md = "| A | B |\n|---|---|\n| 1 | 2 |\n\n{#stable:t} Caption text.\n"
        parsed = DocxContentProcessor().parse(md, {})
        tables = [s for s in parsed["sections"] if s["type"] == "table"]
        caps = [s for s in parsed["sections"] if s["type"] == "table_caption"]
        # The caption is consumed by the table, not emitted as a standalone section.
        assert len(tables) == 1 and tables[0]["caption"] == "Caption text."
        assert len(caps) == 0


class TestTableLabelMerge:
    def test_mixed_label_forms_numbered_in_order(self):
        content = "{#stable:a} x\n{#stable:b} y\n\\label{stable:c}\n"
        assert LabelExtractor().extract_supplementary_table_labels(content) == {"a": 1, "b": 2, "c": 3}

    def test_same_label_in_both_forms_deduped(self):
        content = "{#stable:comp} x\n\\label{stable:comp}\n"
        assert LabelExtractor().extract_supplementary_table_labels(content) == {"comp": 1}


class TestTablesAsImages:
    MD = "| **A** | B |\n|---|---|\n| 1 | x |\n\n{#stable:demo} **Demo caption.**\n"

    def test_markdown_table_becomes_image_when_enabled(self):
        parsed = DocxContentProcessor().parse(self.MD, {}, tables_as_images=True)
        types = [s["type"] for s in parsed["sections"]]
        assert "tex_table" in types and "table" not in types
        tex = next(s for s in parsed["sections"] if s["type"] == "tex_table")
        assert "\\begin{tabular" in tex["latex"]
        assert tex["caption_label"] == "stable:demo"
        assert tex["caption_text"] == "**Demo caption.**"

    def test_markdown_table_stays_native_when_disabled(self):
        parsed = DocxContentProcessor().parse(self.MD, {})
        assert [s["type"] for s in parsed["sections"]] == ["table"]

    def test_docx_markers_stripped_before_conversion(self):
        md = "| A | B |\n|---|---|\n| <<XREF:sfig>>Supp. Fig. 3<</XREF>> | 2 |\n"
        parsed = DocxContentProcessor().parse(md, {}, tables_as_images=True)
        tex = next(s for s in parsed["sections"] if s["type"] == "tex_table")
        assert "<<XREF" not in tex["latex"]  # marker stripped, not leaked into the image
        assert "Supp. Fig. 3" in tex["latex"]


class TestContentProcessorTexTableSection:
    def test_sentinel_becomes_table_section_with_numbers(self):
        preprocessed = MarkdownPreprocessor().process(STABLE_BLOCK, target_format="docx")
        parsed = DocxContentProcessor().parse(preprocessed, {"smith2020": 7})
        tex_tables = [s for s in parsed["sections"] if s["type"] == "tex_table"]
        assert len(tex_tables) == 1
        latex = tex_tables[0]["latex"]
        assert "[7]" in latex
        assert "\\cite" not in latex
        # surrounding paragraphs still present, table sits between them
        types = [s["type"] for s in parsed["sections"]]
        ti = types.index("tex_table")
        assert "paragraph" in types[:ti]  # intro before
        assert "paragraph" in types[ti + 1 :]  # outro after
