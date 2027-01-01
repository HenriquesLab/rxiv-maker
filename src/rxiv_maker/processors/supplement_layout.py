r"""Supplement with one figure, video or table per page (``supplement_layout: "one_per_page"``).

This module puts the supplement in order and writes the contents list of its cover. The
LaTeX that gives each of them its page is in ``rxiv_maker_style.cls``, behind
``\rxivoneperpage``.
"""

import re

SUPPLEMENT_LAYOUTS = ("flow", "one_per_page")

DEFAULT_TITLES = {
    "figures": "Supplementary Figures",
    "videos": "Supplementary Videos",
    "tables": "Supplementary Tables",
    "notes": "Supplementary Notes",
}

# Code listings come first, so that an example inside one is never taken for a real figure or table
_ELEMENT = re.compile(
    r"\\begin\{(?P<listing>lstlisting|verbatim)\}.*?\\end\{(?P=listing)\}"
    r"|\\begin\{(?P<env>s(?:sideways)?(?P<kind>figure|table|video)\*?)\}.*?\\end\{(?P=env)\}",
    flags=re.DOTALL,
)


def wants_one_per_page(yaml_metadata: dict | None) -> bool:
    """Tell whether the manuscript asks for one figure or table per page."""
    layout = (yaml_metadata or {}).get("supplement_layout", "flow")
    if layout not in SUPPLEMENT_LAYOUTS:
        from ..core.logging_config import get_logger

        options = ", ".join(f'"{name}"' for name in SUPPLEMENT_LAYOUTS)
        get_logger().warning(f'Invalid supplement_layout "{layout}", using "flow". Options: {options}')
    return layout == "one_per_page"


def _group(text: str, start: int) -> str:
    """Return the content of the {group} that opens at a position."""
    depth = 0
    for brace in re.compile(r"\\.|[{}]", flags=re.DOTALL).finditer(text, start):
        depth += {"{": 1, "}": -1}.get(brace.group(), 0)
        if depth == 0:
            return text[start + 1 : brace.start()]
    return text[start + 1 :]


def _first_sentence(text: str) -> str:
    """Return the text up to the first full stop that is outside any {group}."""
    depth = 0
    for mark in re.finditer(r"\\.|[{}]|[.?!](?=\s)", text, flags=re.DOTALL):
        depth += {"{": 1, "}": -1}.get(mark.group(), 0)
        if depth == 0 and mark.group() in ".?!":
            return text[: mark.end()]
    return text


def caption_title(element: str) -> str | None:
    r"""Return the title of a figure, video or table for the contents list.

    The title is the bold start of the caption, or its first sentence when the caption
    starts otherwise. The short form in ``\caption[short]{...}`` wins over both, and an
    empty one, as in a continued legend, keeps the element out of the list. The title of a
    video stands alone in \suppvideo{...}.

    Returns:
        The title, "" for an element to leave out, or None if there is no caption
    """
    caption = re.search(r"\\(?:caption|(?P<video>suppvideo))\s*(?:\[([^\]]*)\]\s*)?(?=\{)", element)
    if not caption:
        return None
    if caption["video"]:
        title = _group(element, caption.end())
    elif caption.group(2) is not None:
        title = caption.group(2)
    else:
        text = _group(element, caption.end()).strip()
        # A bold panel letter, such as "a)", is not part of the title
        text = re.sub(r"^\\textbf\{\W*\w{1,2}\W*\}\s*", "", text)
        title = _group(text, len(r"\textbf")) if text.startswith(r"\textbf{") else _first_sentence(text)
    # A citation here would come before those of the supplement and change their numbers
    title = re.sub(r"[~\s]*\\cite[a-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}", "", title)
    return re.sub(r"\s+", " ", title).strip().removesuffix(".")


def _take_elements(latex: str, taken: dict[str, list[str]]) -> str:
    """Move the figures, videos and tables with a caption out of a text and return what is left."""

    def take(match: re.Match[str]) -> str:
        if match["listing"] or caption_title(match.group()) is None:
            return match.group()
        taken[match["kind"] + "s"].append(match.group())
        return ""

    return _ELEMENT.sub(take, latex)


def _number_as_supplementary(latex: str) -> str:
    """Give figures and tables their supplementary form, and leave those without a caption unnumbered."""
    latex = re.sub(r"\\(begin|end)\{sideways(figure|table)\*?\}", r"\\\1{ssideways\2}", latex)
    latex = re.sub(r"\\(begin|end)\{(figure|table)(\*?)\}", r"\\\1{s\2\3}", latex)

    def unnumber(match: re.Match[str]) -> str:
        if match["listing"] or caption_title(match.group()) is not None:
            return match.group()
        return match.group().replace(f"{{{match['env']}}}", "{rxivuncaptioned}")

    return _ELEMENT.sub(unnumber, latex)


def _is_blank(latex: str) -> bool:
    """Tell whether only comments and the numbering of the notes are left."""
    return not re.sub(
        r"^\s*(?:%|\\renewcommand\{\\thesubsection\}|\\setcounter\{subsection\}).*$", "", latex, flags=re.MULTILINE
    ).strip()


def arrange_supplement(parts: dict[str, str], order: list[str], titles: dict[str, str]) -> tuple[str, str]:
    """Put figures, then videos, then tables, then notes, and list them.

    A figure, video or table that stands in a note, or before the first section, moves to
    the section of its kind. The source order decides the numbers.

    Args:
        parts: LaTeX of "opening", "figures", "videos", "tables" and "notes"
        order: The sections in the order of the Markdown file
        titles: Headings of the sections as typed

    Returns:
        The LaTeX of the supplement after its cover, and that of the contents list
    """
    parts = {name: _number_as_supplementary(latex) for name, latex in parts.items()}
    # Without a paragraph end here, the ragged caption would also push the table to the left
    parts = {name: re.sub(r"\\raggedright(?=\s*\\caption)", r"\\par\\raggedright", s) for name, s in parts.items()}
    blocks: dict[str, list[str]] = {"figures": [], "videos": [], "tables": []}
    texts = {"opening": "", "notes": ""}
    for name in ["opening", *order]:
        if name in texts:
            texts[name] = _take_elements(parts[name], blocks)
        else:
            blocks[name].append(parts[name])

    sections = {name: "\n\n".join(block) for name, block in blocks.items()} | {"notes": texts["notes"]}
    titles = DEFAULT_TITLES | titles
    body = [] if _is_blank(texts["opening"]) else [texts["opening"]]
    contents: list[str] = []
    for name, latex in sections.items():
        if _is_blank(latex):
            continue
        start = "rxivsupplementnotes" if name == "notes" else "rxivsupplementsection"
        body.append(f"\\{start}{{{titles[name]}}}\n\n{latex}")

    # A table can stand among the figures, so the rows are collected over the whole text
    text = "\n\n".join(body)
    rows: dict[str, list[str]] = {"figures": [], "videos": [], "tables": [], "notes": []}
    numbers = {"figure": 0, "video": 0, "table": 0}
    for element in _ELEMENT.finditer(text):
        if element["listing"]:
            continue
        kind = element["kind"]
        numbers[kind] += 1
        if title := caption_title(element.group()):
            rows[f"{kind}s"].append(_contents_line(f"s{kind}:{numbers[kind]}", f"{kind.capitalize()}~", title))
    for number, note in enumerate(re.finditer(r"\\suppnotesection(?=\{)", text), 1):
        rows["notes"].append(_contents_line(f"note:{number}", "", _group(text, note.end())))
    for name, lines in rows.items():
        if lines:
            contents += [f"\\rxivcontentsheading{{{titles[name]}}}", *lines]
    return text, "\n".join(contents)


def _contents_line(target: str, prefix: str, title: str) -> str:
    """Return one line of the contents list."""
    return f"\\rxivcontentsline{{rxivsi:{target}}}{{{prefix}}}{{{title}}}"
