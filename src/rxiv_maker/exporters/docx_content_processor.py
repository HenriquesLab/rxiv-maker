"""Content processor for DOCX export.

This module parses markdown content into a structured format suitable for
DOCX generation with python-docx.
"""

import re
from typing import Any, Dict, List, Optional

from ..converters.text_formatters import BOLD_CONSTRAINED_PATTERN
from ..utils.comment_filter import is_metadata_comment

# Numeric-style LaTeX citation commands (natbib/biblatex), each a backslash
# immediately followed by the command and "{...}". Author/year-only forms
# (\citeauthor, \citeyear, \citetitle) are deliberately excluded - they do not
# resolve to a number. Escaped display forms such as "\textbackslash cite\{x\}"
# (used in syntax-reference tables) do not match, so they stay verbatim.
_CITE_RE = re.compile(r"\\(?:citep|citet|citenum|autocite|parencite|textcite|cite)\*?\{([^{}]+)\}")

# LaTeX escapes, each with a noncharacter that stands for it while text is split into
# runs, so that the "_" of "\_" and the "$" of "\$" do not start italics or maths
_ESCAPES = {"\\%": "\ufdd0", "\\&": "\ufdd1", "\\#": "\ufdd2", "\\_": "\ufdd3", "\\$": "\ufdd4"}
_AS_TYPED = str.maketrans({hidden: escape for escape, hidden in _ESCAPES.items()})
_AS_PRINTED = str.maketrans({hidden: escape[1] for escape, hidden in _ESCAPES.items()})


def _hide_escapes(text: str) -> str:
    """Replace each LaTeX escape by the noncharacter that stands for it."""
    for escape, hidden in _ESCAPES.items():
        text = text.replace(escape, hidden)
    return text


def resolve_latex_citations(latex: str, citation_map: Dict[str, int]) -> str:
    r"""Replace numeric citation commands (``\cite``/``\citep``/``\citet``/...) with numbers.

    Resolves each command to the DOCX citation numbers, e.g. ``[7, 12]``.
    Keys present in ``citation_map`` become their number; unknown keys are kept
    verbatim so attribution is never silently dropped. The standalone table render
    has no bibliography, so an unconverted command would otherwise print ``[?]``.
    """

    def _sub(match: "re.Match[str]") -> str:
        keys = [k.strip() for k in match.group(1).split(",") if k.strip()]
        parts = [str(citation_map[k]) if k in citation_map else k for k in keys]
        return "[" + ", ".join(parts) + "]"

    return _CITE_RE.sub(_sub, latex)


class DocxContentProcessor:
    """Parses markdown content into structured format for DOCX writing."""

    def parse(self, markdown: str, citation_map: Dict[str, int], tables_as_images: bool = False) -> Dict[str, Any]:
        """Parse markdown into structured sections for DOCX.

        Args:
            markdown: Markdown content to parse
            citation_map: Mapping from citation keys to numbers
            tables_as_images: Render Markdown tables as images too (as ``tex_table``
                sections), so every table shares one style with ``{{tex}}`` tables

        Returns:
            Document structure with sections and formatting metadata

        Example structure:
            {
                'sections': [
                    {'type': 'heading', 'level': 1, 'text': 'Introduction'},
                    {'type': 'paragraph', 'runs': [
                        {'type': 'text', 'text': 'Some ', 'bold': False},
                        {'type': 'text', 'text': 'bold', 'bold': True},
                        {'type': 'citation', 'number': 1}
                    ]},
                    {'type': 'list', 'list_type': 'bullet', 'items': [...]}
                ]
            }
        """
        sections = []
        lines = markdown.split("\n")

        # Track if we've seen the first H1 heading (title) to skip it
        seen_first_h1 = False

        i = 0
        while i < len(lines):
            line = lines[i]

            # Skip empty lines
            if not line.strip():
                i += 1
                continue

            # Check for page break BEFORE skipping comments
            if line.strip() == "<!-- PAGE_BREAK -->":
                sections.append({"type": "page_break"})
                i += 1
                continue

            # Check for a preserved {{tex}} table block (emitted by the preprocessor).
            if line.strip() == "<<TEX_TABLE_START>>":
                tex_lines = []
                i += 1
                while i < len(lines) and lines[i].strip() != "<<TEX_TABLE_END>>":
                    tex_lines.append(lines[i])
                    i += 1
                i += 1  # skip the <<TEX_TABLE_END>> line
                latex = resolve_latex_citations("\n".join(tex_lines).strip(), citation_map)
                section = {"type": "tex_table", "latex": latex}
                # A caption authored just above the {{tex}} block (the common
                # %{#stable:label} convention) is attached here so the writer renders
                # it BELOW the image - matching Markdown-table/PDF caption placement and
                # keeping caption and image on the same page.
                if sections and sections[-1].get("type") == "table_caption":
                    cap = sections.pop()
                    section["caption_label"] = cap["label"]
                    section["caption_text"] = cap["caption"]
                sections.append(section)
                continue

            # Parse HTML/markdown comments (single-line and multi-line)
            # Skip informational/metadata comments (those starting with "Note:")
            if line.strip().startswith("<!--"):
                # Check if it's a single-line comment
                if line.strip().endswith("-->"):
                    # Single-line comment
                    comment_text = line.strip()[4:-3].strip()
                    # Skip metadata comments (e.g., "note that...", "Comment: ...")
                    if comment_text and not is_metadata_comment(comment_text):
                        sections.append({"type": "comment", "text": comment_text})
                    i += 1
                    continue
                else:
                    # Multi-line comment - collect all lines until -->
                    comment_lines = [line.strip()[4:]]  # Remove <!--
                    i += 1
                    while i < len(lines):
                        if lines[i].strip().endswith("-->"):
                            # Last line of comment
                            comment_lines.append(lines[i].strip()[:-3])  # Remove -->
                            i += 1
                            break
                        else:
                            comment_lines.append(lines[i].strip())
                            i += 1

                    # Join and add comment
                    comment_text = " ".join(comment_lines).strip()
                    # Skip metadata comments (e.g., "note that...", "Comment: ...")
                    if comment_text and not is_metadata_comment(comment_text):
                        sections.append({"type": "comment", "text": comment_text})
                    continue

            # Skip LaTeX commands like <clearpage>
            if line.strip().startswith("<") and line.strip().endswith(">") and " " not in line.strip():
                i += 1
                continue

            # Check for supplementary note title: {#snote:label} Title
            snote_title_match = re.match(r"^\{#snote:(\w+)\}\s+(.+)$", line.strip())
            if snote_title_match:
                label = snote_title_match.group(1)
                title_text = snote_title_match.group(2).strip()
                # Remove bold markers if present
                title_text = re.sub(r"^\*\*(.+?)\*\*$", r"\1", title_text)
                # Treat as a heading with special formatting
                title_text = _hide_escapes(title_text).translate(_AS_PRINTED)
                sections.append({"type": "snote_title", "label": label, "text": title_text})
                i += 1
                continue

            # Check for a standalone table-caption line: {#stable:label} Caption or
            # %{#stable:label} Caption (the % variant hides the marker from LaTeX when
            # the real caption lives inside a following {{tex}} block). Captions that
            # directly follow a Markdown table are consumed by _parse_table instead, so
            # anything reaching here is an orphaned caption that would otherwise leak.
            table_caption_match = re.match(r"^%?\{#(stable|table):([\w-]+)(?:\s[^}]*)?\}\s*(.+)$", line.strip())
            if table_caption_match:
                sections.append(
                    {
                        "type": "table_caption",
                        "label": f"{table_caption_match.group(1)}:{table_caption_match.group(2)}",
                        "caption": table_caption_match.group(3).strip(),
                    }
                )
                i += 1
                continue

            # Check for heading
            heading_match = re.match(r"^(#{1,6})\s+(.+?)(?:\s*\{#.*?\})?\s*$", line)
            if heading_match:
                level = len(heading_match.group(1))
                text = _hide_escapes(heading_match.group(2).strip()).translate(_AS_PRINTED)

                # Skip the first H1 heading (it's the title, added from metadata)
                if level == 1 and not seen_first_h1:
                    seen_first_h1 = True
                    i += 1
                    continue

                sections.append({"type": "heading", "level": level, "text": text})
                i += 1
                continue

            # Check for unordered list
            if re.match(r"^\s*[-*]\s+", line):
                list_items, next_i = self._parse_list(lines, i, "bullet")
                sections.append({"type": "list", "list_type": "bullet", "items": list_items})
                i = next_i
                continue

            # Check for ordered list
            if re.match(r"^\s*\d+\.\s+", line):
                list_items, next_i = self._parse_list(lines, i, "number")
                sections.append({"type": "list", "list_type": "number", "items": list_items})
                i = next_i
                continue

            # Check for display equation ($$...$$)
            if line.strip().startswith("$$"):
                equation_data, next_i = self._parse_equation(lines, i)
                if equation_data:
                    sections.append(equation_data)
                    i = next_i
                    continue

            # Check for code block
            if line.strip().startswith("```"):
                code_content, next_i = self._parse_code_block(lines, i)
                sections.append({"type": "code_block", "content": code_content})
                i = next_i
                continue

            # Check for figure (markdown image syntax)
            if line.strip().startswith("!["):
                figure_data, next_i = self._parse_figure(lines, i)
                if figure_data:
                    sections.append(figure_data)
                    i = next_i
                    continue

            # Check for table (starts with |)
            if line.strip().startswith("|"):
                table_data, next_i = self._parse_table(lines, i, citation_map, tables_as_images)
                if table_data:
                    sections.append(table_data)
                    i = next_i
                    continue

            # Otherwise, it's a paragraph - accumulate until empty line or special element
            paragraph_lines = []
            while i < len(lines):
                current_line = lines[i]

                # Stop at empty line
                if not current_line.strip():
                    break

                # Stop at heading
                if re.match(r"^#{1,6}\s+", current_line):
                    break

                # Stop at list
                if re.match(r"^\s*[-*]\s+", current_line) or re.match(r"^\s*\d+\.\s+", current_line):
                    break

                # Stop at code block
                if current_line.strip().startswith("```"):
                    break

                paragraph_lines.append(current_line)
                i += 1

            if paragraph_lines:
                paragraph_text = " ".join(paragraph_lines)
                runs = self._parse_inline_formatting(paragraph_text, citation_map)
                sections.append({"type": "paragraph", "runs": runs})

        return {"sections": sections}

    def _parse_list(self, lines: List[str], start_idx: int, list_type: str) -> tuple[List[List[Dict[str, Any]]], int]:
        """Parse a list (bullet or numbered) with inline formatting.

        Args:
            lines: All lines of content
            start_idx: Starting line index
            list_type: 'bullet' or 'number'

        Returns:
            Tuple of (list items with runs, next line index)
        """
        items = []
        i = start_idx

        # Determine the pattern based on list type
        if list_type == "bullet":
            pattern = re.compile(r"^\s*[-*]\s+(.+)$")
        else:  # number
            pattern = re.compile(r"^\s*\d+\.\s+(.+)$")

        while i < len(lines):
            line = lines[i]
            match = pattern.match(line)

            if match:
                # Parse inline formatting for list item text
                item_text = match.group(1).strip()
                item_runs = self._parse_inline_formatting(item_text, {})
                items.append(item_runs)
                i += 1
            else:
                # Stop if we hit a non-list line (unless it's empty and next line continues)
                if not line.strip():
                    # Peek ahead
                    if i + 1 < len(lines) and pattern.match(lines[i + 1]):
                        i += 1  # Skip empty line
                        continue
                break

        return items, i

    def _parse_equation(self, lines: List[str], start_idx: int) -> tuple[Optional[Dict[str, Any]], int]:
        """Parse a display equation block.

        Expected format:
            $$ equation content $$
            {#eq:label}

        Args:
            lines: All lines of content
            start_idx: Starting line index (at $$)

        Returns:
            Tuple of (equation dict or None, next line index)
        """
        equation_line = lines[start_idx].strip()

        # Check for single-line equation: $$ ... $$ or $$ ... $$ {#eq:label}
        if equation_line.startswith("$$"):
            # Check if label is on the same line
            label = None
            label_match = re.search(r"\{#eq:(\w+)\}\s*$", equation_line)
            if label_match:
                label = f"eq:{label_match.group(1)}"
                # Remove label from equation line
                equation_line = equation_line[: label_match.start()].strip()

            # Check if equation closes on the same line
            if "$$" in equation_line[2:]:  # Look for closing $$ after opening $$
                # Find the closing $$
                close_idx = equation_line.rfind("$$")
                if close_idx > 2:  # Make sure it's not the opening $$
                    # Extract equation content (between the two $$)
                    latex_content = equation_line[2:close_idx].strip()
                    next_i = start_idx + 1

                    # If no label on same line, check next line
                    if label is None and next_i < len(lines):
                        label_line = lines[next_i].strip()
                        label_match = re.match(r"^\{#eq:(\w+)\}$", label_line)
                        if label_match:
                            label = f"eq:{label_match.group(1)}"
                            next_i += 1

                    return {
                        "type": "equation",
                        "content": latex_content,
                        "label": label,
                    }, next_i

        # Multi-line equation (starts with $$, content on next lines, closes with $$)
        if equation_line == "$$":
            i = start_idx + 1
            equation_lines = []

            while i < len(lines):
                line = lines[i].strip()
                if line == "$$":
                    # Found closing marker
                    latex_content = " ".join(equation_lines).strip()
                    next_i = i + 1

                    # Check for label
                    label = None
                    if next_i < len(lines):
                        label_line = lines[next_i].strip()
                        label_match = re.match(r"^\{#eq:(\w+)\}$", label_line)
                        if label_match:
                            label = f"eq:{label_match.group(1)}"
                            next_i += 1

                    return {
                        "type": "equation",
                        "content": latex_content,
                        "label": label,
                    }, next_i

                equation_lines.append(line)
                i += 1

        return None, start_idx + 1

    def _parse_code_block(self, lines: List[str], start_idx: int) -> tuple[str, int]:
        """Parse a fenced code block.

        Args:
            lines: All lines of content
            start_idx: Starting line index (at opening ```)

        Returns:
            Tuple of (code content, next line index)
        """
        i = start_idx + 1  # Skip opening ```
        code_lines = []

        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("```"):
                # Found closing marker
                return "\n".join(code_lines), i + 1
            code_lines.append(line)
            i += 1

        # Unclosed code block - return what we have
        return "\n".join(code_lines), i

    def _parse_inline_formatting(self, text: str, citation_map: Dict[str, int]) -> List[Dict[str, Any]]:
        r"""Parse inline formatting (bold, italic, code, citations, links).

        This is complex as we need to handle:
        - **bold**
        - *italic*
        - `code`
        - [text](url) links
        - [1] citations
        - LaTeX escapes such as \%, which show the character they print

        Args:
            text: Text to parse
            citation_map: Citation mapping (already replaced in text)

        Returns:
            List of run dictionaries with formatting
        """
        runs: List[Dict[str, Any]] = []
        text = _hide_escapes(text)

        # Find all formatting markers, links, and citations
        # Pattern to match: <<HIGHLIGHT_YELLOW>>text<</HIGHLIGHT_YELLOW>>, <<XREF:type>>text<</XREF>>, <!-- comment -->, [text](url), **bold**, __underlined__, *italic*, _italic_, ~subscript~, ^superscript^, `code`, $math$, [number]
        pattern = re.compile(
            r"(<<HIGHLIGHT_YELLOW>>([^<]+)<</HIGHLIGHT_YELLOW>>)"  # Yellow highlight (must be first)
            r"|(<<XREF:(\w+)>>([^<]+)<</XREF>>)"  # Cross-reference with type
            r"|(<!--\s*(.+?)\s*-->)"  # HTML comments (inline)
            r"|(\[([^\]]+)\]\(([^)]+)\))"  # Markdown link [text](url) (before citations)
            rf"|({BOLD_CONSTRAINED_PATTERN.pattern})"  # Bold, which may hold *italics*
            r"|(__([^_]+)__)"  # Underline with double underscores (must come before single underscore)
            r"|(\*([^*]+)\*)"  # Italic with asterisks
            r"|(_([^_]+)_)"  # Italic with underscores
            r"|(~([^~(),;:.!?]+)~)"  # Subscript (exclude punctuation to avoid matching "approximately" usage)
            r"|(\^([^^(),;:.!?]+)\^)"  # Superscript (same restriction)
            r"|(`([^`]+)`)"  # Code
            r"|(\$([^\$]+)\$)"  # Inline math
            r"|(\[(\d+(?:[-,]\s*\d+)*)\])"  # Citation numbers (supports both ranges [1-3] and lists [1, 2])
        )

        last_end = 0

        for match in pattern.finditer(text):
            # Add text before this match
            if match.start() > last_end:
                before_text = text[last_end : match.start()]
                if before_text:
                    runs.append(
                        {
                            "type": "text",
                            "text": before_text,
                            "bold": False,
                            "italic": False,
                            "underline": False,
                            "code": False,
                            "xref": False,
                        }
                    )

            # Determine what was matched
            if match.group(1):  # Yellow highlight
                # Recursively parse inner text for bold/italic/other formatting
                inner_text = match.group(2)
                inner_runs = self._parse_inline_formatting(inner_text, citation_map)
                # Add yellow highlight to all inner runs
                for run in inner_runs:
                    if run["type"] == "text":
                        run["highlight_yellow"] = True
                    runs.append(run)
            elif match.group(3):  # Cross-reference with type
                runs.append(
                    {
                        "type": "text",
                        "text": match.group(5),  # Text is now in group 5
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": False,
                        "xref": True,
                        "xref_type": match.group(4),  # Type is in group 4
                    }
                )
            elif match.group(6):  # Inline HTML comment
                comment_text = match.group(7).strip()
                # Skip metadata comments (e.g., "note that...", "Comment: ...")
                if comment_text and not is_metadata_comment(comment_text):
                    runs.append({"type": "inline_comment", "text": comment_text})
            elif match.group(8):  # Markdown link [text](url)
                runs.append(
                    {
                        "type": "hyperlink",
                        "text": match.group(9),
                        "url": match.group(10),
                    }
                )
            elif match.group(11):  # Bold
                # Recursively parse inner text for underline/italic/other formatting
                inner_text = match.group(12)
                inner_runs = self._parse_inline_formatting(inner_text, citation_map)
                # Add bold to all inner runs
                for run in inner_runs:
                    if run["type"] == "text":
                        run["bold"] = True
                    runs.append(run)
            elif match.group(13):  # Underline
                # Recursively parse inner text for bold/italic/other formatting
                inner_text = match.group(14)
                inner_runs = self._parse_inline_formatting(inner_text, citation_map)
                # Add underline to all inner runs
                for run in inner_runs:
                    if run["type"] == "text":
                        run["underline"] = True
                    runs.append(run)
            elif match.group(15):  # Italic with asterisks
                # Recursively parse inner text for bold/underline/other formatting
                inner_text = match.group(16)
                inner_runs = self._parse_inline_formatting(inner_text, citation_map)
                # Add italic to all inner runs
                for run in inner_runs:
                    if run["type"] == "text":
                        run["italic"] = True
                    runs.append(run)
            elif match.group(17):  # Italic with underscores
                # Recursively parse inner text for bold/underline/other formatting
                inner_text = match.group(18)
                inner_runs = self._parse_inline_formatting(inner_text, citation_map)
                # Add italic to all inner runs
                for run in inner_runs:
                    if run["type"] == "text":
                        run["italic"] = True
                    runs.append(run)
            elif match.group(19):  # Subscript
                runs.append(
                    {
                        "type": "text",
                        "text": match.group(20),
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": False,
                        "xref": False,
                        "subscript": True,
                    }
                )
            elif match.group(21):  # Superscript
                runs.append(
                    {
                        "type": "text",
                        "text": match.group(22),
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": False,
                        "xref": False,
                        "superscript": True,
                    }
                )
            elif match.group(23):  # Code
                runs.append(
                    {
                        "type": "text",
                        "text": match.group(24),
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": True,
                        "xref": False,
                    }
                )
            elif match.group(25):  # Inline math
                runs.append({"type": "inline_equation", "latex": match.group(26)})
            elif match.group(27):  # Citation
                # Keep citation as formatted text with yellow highlighting
                # The citation mapper has already formatted ranges (e.g., [1-3], [1, 4-6, 8])
                citation_text = match.group(0)  # Full match including brackets
                runs.append(
                    {
                        "type": "text",
                        "text": citation_text,
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": False,
                        "highlight_yellow": True,  # Highlight citations in yellow
                    }
                )

            last_end = match.end()

        # Add remaining text
        if last_end < len(text):
            remaining = text[last_end:]
            if remaining:
                runs.append(
                    {
                        "type": "text",
                        "text": remaining,
                        "bold": False,
                        "italic": False,
                        "underline": False,
                        "code": False,
                        "xref": False,
                    }
                )

        if not runs:
            runs = [
                {
                    "type": "text",
                    "text": text,
                    "bold": False,
                    "italic": False,
                    "underline": False,
                    "code": False,
                    "xref": False,
                }
            ]

        for run in runs:
            typed = run["type"] == "inline_equation" or run.get("code")
            for key in run.keys() & {"text", "url", "latex"}:
                run[key] = run[key].translate(_AS_TYPED if typed else _AS_PRINTED)

        return runs

    def _parse_figure(self, lines: List[str], start_idx: int) -> tuple[Optional[Dict[str, Any]], int]:
        """Parse a figure with image path and caption.

        Expected format:
            ![alt text](path/to/image.pdf)
            {#fig:label width="100%"} **Caption text**

        Args:
            lines: All lines of content
            start_idx: Starting line index (at ![...])

        Returns:
            Tuple of (figure dict or None, next line index)
        """
        line = lines[start_idx]

        # Parse image markdown: ![alt](path)
        img_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", line.strip())
        if not img_match:
            return None, start_idx + 1

        alt_text = img_match.group(1)
        image_path = img_match.group(2)

        # Look ahead for caption line (skip empty lines)
        caption = ""
        label = ""
        is_supplementary = False  # Default to main figure
        next_i = start_idx + 1

        # Skip empty lines to find caption
        while next_i < len(lines) and not lines[next_i].strip():
            next_i += 1

        # Collect multi-line caption
        caption_lines = []
        if next_i < len(lines):
            next_line = lines[next_i].strip()

            # Check for {#fig:label ...} or {#sfig:label ...} **Caption**
            if next_line and (next_line.startswith("{#fig:") or next_line.startswith("{#sfig:")):
                # Detect if it's a supplementary figure
                is_supplementary = next_line.startswith("{#sfig:")

                # Extract label if present
                label_match = re.match(r"\{#s?fig:(\w+)[^}]*\}", next_line)
                if label_match:
                    label = label_match.group(1)
                    # Remove the {#fig:...} or {#sfig:...} part
                    next_line = re.sub(r"\{#s?fig:[^}]*\}\s*", "", next_line)

                # Add first line of caption
                caption_lines.append(next_line)
                next_i += 1

                # Continue reading caption lines until empty line or next section
                while next_i < len(lines):
                    line = lines[next_i].strip()

                    # Stop at empty line
                    if not line:
                        break

                    # Stop at next figure
                    if line.startswith("!["):
                        break

                    # Stop at heading
                    if re.match(r"^#{1,6}\s+", line):
                        break

                    # Stop at label (new figure/table/note)
                    if re.match(r"\{#(fig|sfig|stable|snote):", line):
                        break

                    caption_lines.append(line)
                    next_i += 1

                # Combine caption lines - keep markdown for inline formatting
                caption = " ".join(caption_lines)

        return {
            "type": "figure",
            "path": image_path,
            "alt": alt_text,
            "caption": caption,
            "label": label,
            "is_supplementary": is_supplementary,
        }, next_i

    def _parse_table(
        self,
        lines: List[str],
        start_idx: int,
        citation_map: Optional[Dict[str, int]] = None,
        tables_as_images: bool = False,
    ) -> tuple[Optional[Dict[str, Any]], int]:
        """Parse a markdown table.

        Expected format:
            | Header 1 | Header 2 |
            |----------|----------|
            | Cell 1   | Cell 2   |

        Args:
            lines: All lines of content
            start_idx: Starting line index (at first |)
            citation_map: Mapping from citation keys to numbers (for image conversion)
            tables_as_images: When True, emit a ``tex_table`` (image) section instead of
                a native Word table

        Returns:
            Tuple of (table/tex_table dict or None, next line index)
        """
        table_lines = []
        i = start_idx

        # Collect all consecutive table lines
        while i < len(lines) and lines[i].strip().startswith("|"):
            table_lines.append(lines[i].strip())
            i += 1

        if len(table_lines) < 2:
            return None, start_idx + 1

        # Parse header row
        header_row = table_lines[0]
        headers = [cell.strip() for cell in header_row.split("|")[1:-1]]

        # Skip separator row (line with dashes)
        data_start = 2 if len(table_lines) > 1 and re.match(r"^\|[\s\-:|]+\|$", table_lines[1]) else 1

        # Parse data rows
        rows = []
        for line in table_lines[data_start:]:
            cells = [cell.strip() for cell in line.split("|")[1:-1]]
            if cells:  # Skip empty rows
                rows.append(cells)

        # Check for table caption after the table (format: {#stable:label} Caption text)
        caption = None
        label = None

        # Skip blank line if present
        if i < len(lines) and not lines[i].strip():
            i += 1

        # Check for caption line
        if i < len(lines):
            caption_line = lines[i].strip()
            # Match {#stable:label} Caption or {#table:label} Caption
            # Allow hyphens and underscores in label names (e.g., "tool-comparison")
            caption_match = re.match(r"^\{#(stable|table):([\w-]+)(?:\s[^}]*)?\}\s*(.+)$", caption_line)
            if caption_match:
                label = f"{caption_match.group(1)}:{caption_match.group(2)}"
                caption = caption_match.group(3).strip()
                i += 1  # Move past caption line

        # When every table is rendered as an image (for one consistent style), convert
        # the Markdown table to LaTeX and emit a tex_table section instead.
        if tables_as_images:
            section = self._markdown_table_to_tex_section(table_lines, label, caption, citation_map or {})
            if section is not None:
                return section, i
            # conversion failed -> fall back to a native Word table

        return {
            "type": "table",
            "headers": headers,
            "rows": rows,
            "caption": caption,
            "label": label,
        }, i

    @staticmethod
    def _strip_docx_markers(text: str) -> str:
        """Remove DOCX-internal <<XREF>>/<<HIGHLIGHT>> markers, keeping the inner text."""
        text = re.sub(r"<<XREF:[a-z]+>>(.*?)<</XREF>>", r"\1", text, flags=re.S)
        text = re.sub(r"<<HIGHLIGHT_[A-Z]+>>(.*?)<</HIGHLIGHT_[A-Z]+>>", r"\1", text, flags=re.S)
        return text

    def _markdown_table_to_tex_section(
        self, table_lines: List[str], label: Optional[str], caption: Optional[str], citation_map: Dict[str, int]
    ) -> Optional[Dict[str, Any]]:
        """Convert a Markdown table to a ``tex_table`` section (rendered as an image).

        Reuses the PDF-path Markdown->LaTeX converter so the image matches the PDF.
        Cross-references and citations in cells are already resolved to plain text in the
        DOCX stream, so only the DOCX-internal markers are stripped before converting.
        Returns ``None`` if conversion does not yield a tabular (caller falls back).
        """
        from ..converters.table_processor import convert_tables_to_latex

        cleaned = self._strip_docx_markers("\n".join(table_lines))
        try:
            latex = convert_tables_to_latex(cleaned)
        except Exception:  # pragma: no cover - defensive, fall back to native table
            return None
        if "\\begin{tabular" not in latex:
            return None
        latex = resolve_latex_citations(latex, citation_map)  # defensive; cells are usually pre-resolved
        section: Dict[str, Any] = {"type": "tex_table", "latex": latex}
        if caption:
            section["caption_label"] = label
            section["caption_text"] = caption  # keep markers; the writer formats the caption
        return section
