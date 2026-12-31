"""Equations export as editable Office Math, which journals ask for."""

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from rxiv_maker.exporters.docx_content_processor import DocxContentProcessor
from rxiv_maker.exporters.docx_writer import DocxWriter

SCHRODINGER = r"i\hbar\frac{\partial}{\partial t}\Psi(\mathbf{r},t) = \hat{H}\Psi(\mathbf{r},t)"


def _writer():
    return DocxWriter.__new__(DocxWriter)


def test_display_equation_becomes_centred_office_math():
    paragraph = Document().add_paragraph()

    assert _writer()._add_display_equation_omml(paragraph, SCHRODINGER) is True

    wrapper = paragraph._element.find(qn("m:oMathPara"))
    assert wrapper is not None
    assert wrapper.find(qn("m:oMathParaPr")).find(qn("m:jc")).get(qn("m:val")) == "center"

    math = etree.tostring(wrapper, encoding="unicode")
    assert "<m:f>" in math, "fraction lost"
    assert "<m:acc>" in math, "hat accent lost"
    assert "\u2202" in math and "\u03a8" in math


def test_inline_equation_keeps_its_superscript():
    paragraph = Document().add_paragraph()

    _writer()._add_inline_equation(paragraph, "E = mc^2")

    math = etree.tostring(paragraph._element, encoding="unicode")
    assert "<m:sSup>" in math, "superscript flattened to text"


def test_exponent_without_a_base_shows_no_empty_box():
    """Word draws a box where the base is missing, as in ``10$^{-5}$``."""
    paragraph = Document().add_paragraph("10")

    _writer()._add_inline_equation(paragraph, "^{-5}")

    (base,) = paragraph._element.iter(qn("m:e"))
    assert "".join(node.text or "" for node in base.iter(qn("m:t"))) == "\N{NO-BREAK SPACE}"


def test_flat_conversion_defers_to_the_image_path():
    paragraph = Document().add_paragraph()

    assert _writer()._add_display_equation_omml(paragraph, "x") is False
    assert paragraph._element.find(qn("m:oMathPara")) is None


def test_unconvertible_latex_defers_to_the_image_path():
    paragraph = Document().add_paragraph()

    assert _writer()._add_display_equation_omml(paragraph, "") is False


def test_tables_keep_equations_and_links():
    """A power of ten used to lose its exponent: ``10$^{-5}$`` showed 10."""
    markdown = (
        "| $\\rho$ value | Source |\n|---|---|\n| 10$^{-5}$ | [toys](https://example.org) |\n\n"
        "{#stable:kites} **Kites at $x = 0.5$.** From [toys](https://example.org).\n"
    )
    document = Document()
    writer = DocxWriter()
    writer.table_map = {"kites": 1}
    writer._add_table(document, DocxContentProcessor().parse(markdown, {})["sections"][0])

    def shown(element):
        return "".join(node.text or "" for node in element.iter(qn("w:t"), qn("m:t")))

    cells = [shown(cell._element) for row in document.tables[0].rows for cell in row.cells]
    assert cells == ["ρ value", "Source", "10\N{NO-BREAK SPACE}−5", "toys"]
    assert shown(document.paragraphs[0]._element) == "Supp. Table S1. Kites at x=0.5. From toys."


def test_escaped_percent_in_title_and_table_caption():
    r"""``\%`` is the way to write a percent sign for the PDF; Word shows the sign alone."""
    document = Document()
    writer = DocxWriter()
    writer.table_map = {"kites": 1}
    writer._add_title_page(document, {"title": {"long": "Kites in 5\\% wind"}})
    writer._add_table_caption(document, {"label": "stable:kites", "caption": "**95\\% intervals.** At 5\\%."})

    shown = [paragraph.text for paragraph in document.paragraphs]
    assert shown == ["Kites in 5% wind", "Supp. Table S1. 95% intervals. At 5%."]
