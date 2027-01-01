r"""Table processing for markdown to LaTeX conversion.

This module handles conversion of markdown tables to LaTeX table environments,
including table formatting, rotation, and special syntax handling.

CRITICAL ESCAPING NOTES:
========================
This module contains critical fixes for LaTeX special character escaping in tables,
particularly for the "%" character which starts LaTeX comments. Key issues resolved:

1. LaTeX Comments in Code Spans: Content like `% comment` in markdown tables
   must be escaped as `\\% comment` inside \texttt{} environments to prevent
   LaTeX from treating "%" as the start of a comment, which would consume
   everything after it including closing braces.

2. Detection Logic: The _format_markdown_syntax_cell function checks for both
   "\" AND "%" at the start of code content to determine if it's LaTeX syntax.
   Previously only checked for "\", causing "% comment" to be misclassified.

3. ContentProcessor Bypass: The new ContentProcessor is temporarily disabled
   in md2tex.py because it doesn't use the same table processing pipeline
   and would bypass these critical escaping fixes.

These fixes are essential for markdown syntax tables that demonstrate LaTeX
comment syntax. Without proper escaping, the LaTeX compilation fails with
unmatched brace errors.
"""

import re

from .citation_processor import convert_citations_to_latex
from .math_processor import protect_math_expressions, restore_math_expressions
from .text_formatters import BOLD_CONSTRAINED_PATTERN, escape_unescaped
from .types import (
    LatexContent,
    MarkdownContent,
    ProtectedContent,
    TableData,
    TableHeaders,
)


def convert_tables_to_latex(
    text: MarkdownContent,
    protected_backtick_content: ProtectedContent | None = None,
    is_supplementary: bool = False,
    citation_style: str = "numbered",
    side_rules: bool = True,
) -> LatexContent:
    r"""Convert markdown tables to LaTeX table environments.

    Args:
        text: The text containing markdown tables
        protected_backtick_content: Dict of protected backtick content
        is_supplementary: If True, enables supplementary content processing
        citation_style: Citation style to use ("numbered" or "author-date")
        side_rules: Draw vertical lines beside the columns

    Returns:
        Text with tables converted to LaTeX format
    """
    if protected_backtick_content is None:
        protected_backtick_content = {}

    lines = text.split("\n")
    result_lines: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]

        # Check for table caption before the table
        table_caption = None
        table_width = "single"  # default to single column

        # Look for a caption line before the table (allowing for blank line between)
        # (format: "Table 1: Caption text", "Table* 1: Caption text", etc.)
        caption_line_index = None
        if i > 0:
            # Check line immediately before
            if re.match(r"^Table\*?\s+\d+[\s:.]\s*", lines[i - 1].strip(), re.IGNORECASE):
                caption_line_index = i - 1
            # Check line two positions back (in case of blank line)
            elif (
                i > 1
                and lines[i - 1].strip() == ""
                and re.match(r"^Table\*?\s+\d+[\s:.]\s*", lines[i - 2].strip(), re.IGNORECASE)
            ):
                caption_line_index = i - 2

        if caption_line_index is not None:
            caption_line = lines[caption_line_index].strip()
            # Check if it's a two-column table (Table* format)
            if caption_line.lower().startswith("table*"):
                table_width = "double"
            # Extract caption text after "Table X:" or "Table* X:" etc.
            caption_match = re.match(r"^Table\*?\s+\d+[\s:.]?\s*(.*)$", caption_line, re.IGNORECASE)
            if caption_match:
                table_caption = caption_match.group(1).strip()

        # Check if current line starts a table (contains pipe symbols)
        if _is_table_start(line, lines, i):
            # Found a table! Extract it
            header_line = line.strip()

            # Parse header
            headers = _split_table_row_respecting_backticks(header_line)
            num_cols = len(headers)

            # Skip header and separator
            i += 2

            # Collect data rows
            data_rows: TableData = []
            while i < len(lines) and lines[i].strip():
                current_line = lines[i].strip()
                if _is_table_row(current_line):
                    cells = _split_table_row_respecting_backticks(current_line)
                    if len(cells) != num_cols:
                        _warn_about_row_length(current_line, cells, num_cols)
                    # Pad cells if needed
                    while len(cells) < num_cols:
                        cells.append("")
                    data_rows.append(cells[:num_cols])  # Truncate if too many
                    i += 1
                else:
                    break

            # Remove the caption line from result_lines if it was added
            if table_caption and caption_line_index is not None:
                # Calculate how many lines to remove based on caption position
                lines_back = i - caption_line_index
                # Remove the appropriate number of lines from result_lines
                if lines_back == 1:  # Caption was immediately before table
                    if result_lines and result_lines[-1].strip().lower().startswith("table"):
                        result_lines.pop()
                elif (
                    lines_back == 2
                    and len(result_lines) >= 2
                    and result_lines[-1].strip() == ""
                    and result_lines[-2].strip().lower().startswith("table")
                ):
                    # Remove blank line and caption line
                    result_lines.pop()  # Remove blank line
                    result_lines.pop()  # Remove caption line

            # Check for new format table caption after the table
            new_format_caption, table_id, rotation_angle, lines_to_skip, attributes = _parse_table_caption(lines, i)
            if new_format_caption and lines_to_skip:
                i += lines_to_skip  # Skip blank lines, comments, and caption line

            # Generate LaTeX table with the processed caption
            latex_table = generate_latex_table(
                headers,
                data_rows,
                new_format_caption or table_caption,
                table_width,
                table_id,
                protected_backtick_content,
                rotation_angle,
                is_supplementary,
                citation_style,
                side_rules,
                attributes.get("widths"),
                attributes.get("fontsize"),
            )
            result_lines.extend(latex_table.split("\n"))

            # Continue with next line (i is already incremented)
            continue

        # Not a table, add line as-is
        result_lines.append(line)
        i += 1

    # Clean up double escaping that may have occurred during processing
    result = "\n".join(result_lines)
    result = _cleanup_double_escaping(result)
    return result


def _cleanup_double_escaping(text: str) -> str:
    r"""Clean up double-escaped backslashes in texttt environments.

    Fixes patterns like \\textbackslash{}textbackslash that break LaTeX parsing.
    """
    # Fix the specific pattern of double-escaped backslashes
    # Replace \\textbackslash{}textbackslash (with space) with just \\textbackslash{}
    text = re.sub(r"\\textbackslash\{\}textbackslash\s+", r"\\textbackslash{}", text)

    return text


def _columns_from_widths(widths: str, num_cols: int) -> tuple[list[str], bool] | None:
    """Turn the widths attribute of a table into LaTeX columns.

    Args:
        widths: One entry per column, as "2 1 1" (shares of the free width) or "2 1 40pt" (with fixed ones)
        num_cols: Number of columns of the table

    Returns:
        The columns and whether any of them shares the free width, or None if the attribute cannot be used
    """
    entries = re.split(r"[\s,]+", widths.strip())
    shares = [float(entry) for entry in entries if re.fullmatch(r"\d+(?:\.\d+)?", entry)]
    fixed = [entry for entry in entries if re.fullmatch(r"\d+(?:\.\d+)?(?:pt|mm|cm|in|em|ex)", entry)]
    if len(entries) != num_cols or len(shares) + len(fixed) != num_cols or 0 in shares:
        from ..core.logging_config import get_logger

        get_logger().warning(
            f'Table widths "{widths}" are left out: they need one number above 0, or one length such as 40pt, '
            f"for each of the {num_cols} columns"
        )
        return None
    columns = []
    for entry in entries:
        if entry in fixed:
            columns.append(rf">{{\raggedright\arraybackslash}}p{{{entry}}}")
        else:
            # tabularx needs factors that add up to the number of its X columns
            factor = float(entry) * len(shares) / sum(shares)
            columns.append(rf">{{\hsize={factor:.4f}\hsize\linewidth=\hsize\raggedright\arraybackslash}}X")
    return columns, bool(shares)


def generate_latex_table(
    headers: TableHeaders,
    data_rows: TableData,
    caption: str | None = None,
    width: str = "single",
    table_id: str | None = None,
    protected_backtick_content: ProtectedContent | None = None,
    rotation_angle: int | None = None,
    is_supplementary: bool = False,
    citation_style: str = "numbered",
    side_rules: bool = True,
    widths: str | None = None,
    fontsize: str | None = None,
) -> LatexContent:
    """Generate LaTeX table from headers and data rows.

    Uses sidewaystable for rotation.

    Args:
        headers: List of table header strings
        data_rows: List of table rows (each row is a list of cell strings)
        caption: Optional table caption
        width: Table width ("single" or "double")
        table_id: Optional table ID for labeling
        protected_backtick_content: Protected backtick content dictionary
        rotation_angle: Optional rotation angle for table
        is_supplementary: Whether this is a supplementary table
        citation_style: Citation style to use ("numbered" or "author-date")
        side_rules: Draw vertical lines beside the columns
        widths: Optional column widths, such as "2 1 1" or "2 1 40pt"
        fontsize: Optional type size in points

    Returns:
        Complete LaTeX table environment as string
    """
    if protected_backtick_content is None:
        protected_backtick_content = {}

    num_cols = len(headers)

    # Check if this is a Markdown Syntax Overview table to preserve literal
    # syntax in the first column
    # Remove markdown formatting from header for comparison
    first_header_clean = headers[0].lower().strip() if headers else ""
    first_header_clean = re.sub(r"\*\*(.*?)\*\*", r"\1", first_header_clean)  # Remove **bold**
    first_header_clean = re.sub(r"\*(.*?)\*", r"\1", first_header_clean)  # Remove *italic*
    is_markdown_syntax_table = first_header_clean == "markdown element"

    # Determine if we should use tabularx for better width handling
    # Use tabularx for:
    # 1. Markdown syntax table (special case)
    # 2. Tables with many columns (5 or more)
    # 3. Tables that would benefit from flexible column width
    use_tabularx = (
        (is_markdown_syntax_table and rotation_angle)  # Original condition
        or (num_cols >= 5)  # Wide tables with many columns
        or (any(len(header) > 15 for header in headers))  # Tables with long headers
    )

    # Create column specification
    if use_tabularx:
        if is_markdown_syntax_table:
            # Special case for markdown syntax table
            col_spec = "|l|l|X|"  # Markdown Element | LaTeX Equivalent | Description
        elif num_cols >= 6:
            # For very wide tables (6+ columns), use mix of fixed and flexible columns
            # First two columns fixed, rest flexible
            col_spec = "|l|l|" + "X|" * (num_cols - 2) + ""
        elif num_cols == 5:
            # For 5-column tables, use one flexible column in the middle or end
            col_spec = "|l|l|X|l|l|"
        else:
            # For tables with long headers, use flexible columns
            col_spec = "|" + "X|" * num_cols
    else:
        # Use regular column specification (all left-aligned with borders)
        col_spec = "|" + "l|" * num_cols

    if widths and (columns := _columns_from_widths(widths, num_cols)):
        col_spec = "|" + "|".join(columns[0]) + "|"
        # Shares need the full width; fixed widths alone make a table of their own width
        use_tabularx = columns[1]
        width = "double"
    if not side_rules:
        # Cells end at a white edge here, so text is ragged as in the columns with set widths
        if not widths:
            col_spec = col_spec.replace("X", r">{\raggedright\arraybackslash}X")
        col_spec = "@{}" + col_spec.replace("|", "") + "@{}"

    # Format headers
    formatted_headers: list[str] = []
    for i, header in enumerate(headers):
        # For markdown syntax table, treat first two columns as literal code examples
        is_code_example_column = i < 2 and is_markdown_syntax_table
        formatted_headers.append(
            _format_table_cell(
                header,
                is_code_example_column,
                is_header=True,
                protected_backtick_content=protected_backtick_content,
                citation_style=citation_style,
            )
        )

    # Format data rows
    formatted_data_rows: list[list[str]] = []
    for row in data_rows:
        formatted_row: list[str] = []
        for i, cell in enumerate(row):
            # For markdown syntax table, treat first two columns as literal code
            is_code_example_column = i < 2 and is_markdown_syntax_table
            formatted_row.append(
                _format_table_cell(
                    cell,
                    is_code_example_column,
                    is_header=False,
                    protected_backtick_content=protected_backtick_content,
                    citation_style=citation_style,
                )
            )
        # For Markdown Syntax table, ensure the LaTeX Equivalent column (index 1)
        # is always wrapped in \texttt{}, even if the source cell had no backticks
        if is_markdown_syntax_table and len(formatted_row) > 1:
            if "\\texttt{" not in formatted_row[1]:
                # Escape unescaped % to avoid LaTeX comments inside tabular
                safe_content = re.sub(r"(?<!\\)%", r"\\%", formatted_row[1])
                formatted_row[1] = f"\\texttt{{{safe_content}}}"
        formatted_data_rows.append(formatted_row)

    # Determine table environment
    if use_tabularx:
        if is_markdown_syntax_table:
            # Override rotation for markdown syntax table - use portrait with tabularx
            table_env, position = _determine_table_environment(
                "double",
                None,
                is_supplementary,  # Force double-column, no rotation
            )
        else:
            # For other wide tables, use double column layout for better fit
            table_env, position = _determine_table_environment("double", rotation_angle, is_supplementary)
    else:
        table_env, position = _determine_table_environment(width, rotation_angle, is_supplementary)

    # Build LaTeX table environment
    latex_lines = [
        f"\\begin{{{table_env}}}{position}",
        "\\centering",
    ]

    # Add rotation if specified and not already using sidewaystable or ssidewaystable
    # Skip rotation for markdown syntax tables (they use tabularx instead)
    use_rotatebox = rotation_angle and "sideways" not in table_env and not (is_markdown_syntax_table and use_tabularx)
    if use_rotatebox:
        latex_lines.append(f"\\rotatebox{{{rotation_angle}}}{{%")

    if fontsize:
        latex_lines.append(f"\\fontsize{{{fontsize}}}{{{float(fontsize) * 1.2:.1f}}}\\selectfont")

    # Add tabular environment
    if use_tabularx:
        # Use smaller font for wide tables to improve fit
        if fontsize:
            pass
        elif num_cols >= 5:
            latex_lines.append("\\footnotesize")  # Smaller font for wide tables
        else:
            latex_lines.append("\\small")  # Standard small font
        latex_lines.append(f"\\begin{{tabularx}}{{\\textwidth}}{{{col_spec}}}")
    else:
        latex_lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
    latex_lines.append("\\hline")

    # Add header row
    header_row = " & ".join(formatted_headers) + " \\\\"
    latex_lines.append(header_row)
    latex_lines.append("\\hline")

    # Add data rows
    for row in formatted_data_rows:
        data_row = " & ".join(row) + " \\\\"
        latex_lines.append(data_row)
        latex_lines.append("\\hline")

    # Close tabular environment
    if use_tabularx:
        latex_lines.append("\\end{tabularx}")
    else:
        latex_lines.append("\\end{tabular}")

    # Close rotatebox if used
    if use_rotatebox:
        latex_lines.append("}%")

    # Add caption
    if caption:
        latex_lines.append("\\raggedright")
        # A bare % would comment out the closing brace
        latex_lines.append(f"\\caption{{{escape_unescaped(caption, '%')}}}")
        label = table_id if table_id else "tab:comparison"
        latex_lines.append(f"\\label{{{label}}}")

    # Close environment
    latex_lines.append(f"\\end{{{table_env}}}")

    # Join lines to form the complete table
    table_str = "\n".join(latex_lines)

    # Final safety pass: ensure unescaped % are escaped inside any \texttt{...} blocks
    # This belt-and-suspenders step guarantees table integrity even if earlier
    # per-cell logic misses a case during complex pipeline transformations.
    try:
        parts = _split_on_latex_commands(table_str, ["texttt"])  # preserve balanced texttt blocks
        for i, part in enumerate(parts):
            if part.startswith("\\texttt{"):
                # Escape any unescaped % so they don't start LaTeX comments inside tabular/tabularx
                parts[i] = re.sub(r"(?<!\\)%", r"\\%", part)
        table_str = "".join(parts)
    except Exception:  # nosec B110
        # If anything goes wrong, return the original string (better to not alter output)
        pass

    return table_str


def _format_table_cell(
    cell: str,
    is_markdown_example_column: bool = False,
    is_header: bool = False,
    protected_backtick_content: ProtectedContent | None = None,
    citation_style: str = "numbered",
) -> str:
    """Format a table cell for LaTeX output.

    Args:
        cell: Cell content to format
        is_markdown_example_column: Whether this is a markdown syntax example column
        is_header: Whether this is a header cell
        protected_backtick_content: Protected backtick content dictionary
        citation_style: Citation style to use ("numbered" or "author-date")

    Returns:
        Formatted cell content for LaTeX
    """
    if protected_backtick_content is None:
        protected_backtick_content = {}

    # First restore any protected backtick content
    for placeholder, original in protected_backtick_content.items():
        cell = cell.replace(placeholder, original)

    # If this is the "Markdown Element" column, preserve literal syntax
    if is_markdown_example_column:
        return _format_markdown_syntax_cell(cell)

    # Regular cell formatting (including headers)
    return _format_regular_table_cell(cell, citation_style)


def _format_markdown_syntax_cell(cell: str) -> str:
    """Format a cell in markdown syntax overview table to preserve literal syntax."""

    # First, process backticks to preserve literal syntax
    def process_code_only(match: re.Match[str]) -> str:
        code_content = match.group(1)

        # Check if this looks like LaTeX syntax (starts with backslash or % for comments)
        # CRITICAL FIX: Must include "%" check for LaTeX comments like "% comment"
        # Previously only checked for "\", causing "% comment" to be treated as markdown
        # This resulted in unescaped % inside \texttt{} breaking LaTeX parsing
        if code_content.startswith("\\") or code_content.startswith("%"):
            # This is LaTeX syntax - use special LaTeX escaping
            code_content = _escape_latex_syntax_for_texttt(code_content)
        else:
            # This is markdown syntax - use regular literal escaping
            code_content = _escape_literal_markdown_for_texttt(code_content)

        return f"\\texttt{{{code_content}}}"

    # Process backticks first to protect literal syntax
    cell = re.sub(r"`([^`]+)`", process_code_only, cell)

    # Now apply markdown formatting only to text outside of \texttt{} blocks
    # Convert **bold** to \textbf{...} and *italic* to \textit{...} if not in \texttt
    def apply_markdown_formatting(text: str) -> str:
        # Don't apply formatting inside \texttt{} blocks
        if "\\texttt{" in text:
            return text
        text = re.sub(r"\*\*([^*]+)\*\*", r"\\textbf{\1}", text)
        text = re.sub(r"\*([^*]+)\*", r"\\textit{\1}", text)
        return text

    # Split by \texttt blocks and apply formatting only to the non-texttt parts
    parts = _split_on_latex_commands(cell, ["texttt"])
    for i in range(len(parts)):
        if not parts[i].startswith("\\texttt{"):
            parts[i] = apply_markdown_formatting(parts[i])

    # Also ensure percent signs inside \texttt blocks are escaped so they don't start comments
    for i in range(len(parts)):
        if parts[i].startswith("\\texttt{"):
            # Escape unescaped % inside texttt
            parts[i] = re.sub(r"(?<!\\)%", r"\\%", parts[i])

    return "".join(parts)


def _format_regular_table_cell(cell: str, citation_style: str = "numbered") -> str:
    """Format a regular table cell with markdown processing.

    Args:
        cell: Table cell content
        citation_style: Citation style to use ("numbered" or "author-date")

    Returns:
        Formatted cell content
    """

    # First, process code blocks to protect them from markdown formatting
    def process_code_in_table(match: re.Match[str]) -> str:
        code_content = match.group(1)

        # Check if content contains LaTeX commands (backslashes) and use proper escaping
        if "\\" in code_content:
            # For LaTeX syntax examples, use manual escaping mechanism
            if _is_latex_command(code_content):
                code_content = _escape_latex_syntax_for_texttt(code_content)
            else:
                code_content = _escape_literal_markdown_for_texttt(code_content)
        else:
            # For regular code spans, use conservative texttt escaping so % doesn't start a comment
            # and other table-breaking characters are safe inside \texttt{}
            code_content = _escape_literal_markdown_for_texttt(code_content)

        # For multiline code in tables, replace newlines with spaces
        code_content = code_content.replace("\n", " ")
        # Remove multiple spaces
        code_content = re.sub(r"\s+", " ", code_content).strip()
        return f"\\texttt{{{code_content}}}"

    # Process code blocks - use simple approach that handles all cases
    # First handle the specific case of `` `code` `` (double backticks with
    # inner backticks)
    cell = re.sub(
        r"``\s*`([^`]+)`\s*``",
        process_code_in_table,
        cell,
    )
    # Then handle regular double backticks
    cell = re.sub(r"``([^`]+)``", process_code_in_table, cell)
    # Finally handle single backticks
    cell = re.sub(r"`([^`]+)`", process_code_in_table, cell)

    # Set inline math aside, by the same rule as body text. The dollars of code spans
    # are escaped by now, so they do not count as math.
    cell, protected_math = protect_math_expressions(cell)

    # Apply formatting outside texttt blocks
    cell = _apply_formatting_outside_texttt(cell)

    # Process cross-references BEFORE citations (to avoid @fig/@sfig being treated as citation keys)
    from .figure_processor import (
        convert_equation_references_to_latex,
        convert_figure_references_to_latex,
    )
    from .supplementary_note_processor import process_supplementary_note_references

    cell = convert_figure_references_to_latex(cell)
    cell = convert_table_references_to_latex(cell)
    cell = convert_equation_references_to_latex(cell)
    cell = process_supplementary_note_references(cell)

    # Process citations after cross-references but before escaping
    cell = convert_citations_to_latex(cell, citation_style)

    # Escape remaining special characters outside LaTeX commands
    cell = _escape_outside_latex_commands(cell)

    # A bare % would comment out the rest of the row, even inside math
    return escape_unescaped(restore_math_expressions(cell, protected_math), "%")


def _escape_latex_special_chars(text: str) -> str:
    """Escape LaTeX special characters in text."""
    # Skip processing if text already contains any form of textbackslash
    if "textbackslash" in text:
        return text
    text = text.replace("\\", "\\textbackslash{}")
    text = text.replace("{", "\\{")
    text = text.replace("}", "\\}")
    text = text.replace("&", "\\&")
    text = text.replace("%", "\\%")
    text = text.replace("$", "\\$")
    text = text.replace("#", "\\#")
    text = text.replace("^", "\\textasciicircum{}")
    text = text.replace("~", "\\textasciitilde{}")
    text = text.replace("_", "\\_")
    text = text.replace("[", "\\lbrack{}")
    text = text.replace("]", "\\rbrack{}")
    text = text.replace("@", "\\@")
    return text


def _is_latex_command(text: str) -> bool:
    """Check if text contains LaTeX commands that should use manual escaping."""
    # Look for LaTeX command patterns like \textbf{}, \emph{}, etc.
    import re

    latex_command_pattern = r"\\[a-zA-Z]+\{"
    return bool(re.search(latex_command_pattern, text))


def _escape_latex_syntax_for_texttt(text: str) -> str:
    r"""Escape LaTeX syntax examples for display in texttt using conservative escaping.

    This function is specifically for LaTeX command examples (like \textbf{bold})
    that should be displayed literally in tables without breaking LaTeX parsing.
    Uses conservative manual escaping to prevent double-escaping by later processors and
    avoid table structure issues.
    """
    # Use very conservative escaping for texttt environment
    # In texttt, most characters are literal, so we only escape what's absolutely necessary
    escaped_content = text

    # Replace backslashes - this is the most important one for LaTeX commands
    escaped_content = escaped_content.replace("\\", "\\textbackslash{}")

    # Handle ellipsis that might cause parsing issues
    escaped_content = escaped_content.replace("...", "\\ldots{}")

    # Don't escape braces inside texttt - they should be literal
    # Only escape characters that would actually break LaTeX parsing
    # Important: escape percent so it doesn't start a comment inside \texttt
    escaped_content = escaped_content.replace("%", "\\%")
    escaped_content = escaped_content.replace("#", "\\#")
    escaped_content = escaped_content.replace("$", "\\$")

    return escaped_content


def _escape_literal_markdown_for_texttt(text: str) -> str:
    r"""Escape literal markdown syntax for display in texttt using conservative escaping.

    This function is specifically for markdown syntax examples that should be displayed
    literally in tables (e.g., showing `**bold**` instead of converting to LaTeX).
    Uses conservative manual escaping to prevent issues in texttt environment.
    """
    # Use very conservative escaping for texttt environment
    # For markdown, we usually don't need much escaping since most chars are literal in texttt
    escaped_content = text

    # Only escape characters that would actually break LaTeX parsing
    # Important: escape percent so it doesn't start a comment inside \texttt
    escaped_content = escaped_content.replace("%", "\\%")
    escaped_content = escaped_content.replace("#", "\\#")
    escaped_content = escaped_content.replace("$", "\\$")
    escaped_content = escaped_content.replace("^", "\\^{}")
    escaped_content = escape_unescaped(escaped_content, "&_")

    return escaped_content


def _escape_latex_for_texttt_safe(text: str) -> str:
    """Escape LaTeX special characters safely for use in texttt environments.

    This function uses a more robust approach to prevent LaTeX from interpreting
    escaped characters as commands when they appear inside texttt environments.
    """
    # For texttt content, use a simpler approach that doesn't break LaTeX parsing
    # Only escape the minimal set of characters that actually cause problems

    # Replace backslashes with a safer representation
    # Skip processing if text already contains any form of textbackslash
    if "textbackslash" in text:
        return text
    text = text.replace("\\", "\\textbackslash{}")

    # Use simpler curly brace escaping that doesn't break parsing
    text = text.replace("{", "\\{")
    text = text.replace("}", "\\}")

    # Handle other special characters
    text = text.replace("&", "\\&")
    text = text.replace("%", "\\%")
    text = text.replace("$", "\\$")
    text = text.replace("#", "\\#")
    text = text.replace("^", "\\textasciicircum{}")
    text = text.replace("~", "\\textasciitilde{}")
    text = text.replace("_", "\\_")
    text = text.replace("@", "\\@")

    return text


def _escape_for_texttt(text: str) -> str:
    r"""Escape special characters for use inside \\texttt{} environment.

    In texttt, most characters are literal, but we need to escape:
    - Special unicode characters like arrows
    - ASCII arrow sequences that can trigger math mode
    """
    # Handle special characters that don't work well in texttt
    # Replace unicode arrows with text equivalents for texttt environment
    text = text.replace("→", " to ")
    text = text.replace("←", " from ")
    text = text.replace("↑", " up ")
    text = text.replace("↓", " down ")
    # Replace ASCII arrow sequences that can cause math mode issues
    text = text.replace("->", " to ")
    text = text.replace("<-", " from ")
    text = text.replace("=>", " implies ")

    # For texttt, only escape characters that really need it
    # Most characters are literal in texttt, so avoid over-escaping

    # Check if this contains problematic patterns that need special handling
    if "$(" in text or "$)" in text or "\\" in text or "^" in text:
        # Use conservative manual escaping for complex cases
        escaped_content = text
        # Replace backslashes - this is the most important one
        escaped_content = escaped_content.replace("\\", "\\textbackslash{}")
        # Only escape characters that would actually break LaTeX parsing in texttt
        escaped_content = escaped_content.replace("#", "\\#")
        escaped_content = escaped_content.replace("$", "\\$")
        escaped_content = escaped_content.replace("^", "\\^{}")
        return escaped_content

    return text


def _apply_formatting_outside_texttt(text: str) -> str:
    """Apply markdown formatting outside texttt blocks."""

    # Handle bold first (double asterisks) - but only outside \texttt{}
    def replace_bold_outside_texttt(text: str) -> str:
        parts = _split_on_latex_commands(text, ["texttt"])  # protect code spans
        result: list[str] = []
        for _i, part in enumerate(parts):
            if part.startswith("\\texttt{"):
                result.append(part)
            else:
                part = BOLD_CONSTRAINED_PATTERN.sub(r"\\textbf{\1}", part)
                result.append(part)
        return "".join(result)

    # Handle italic (single asterisks) - but only outside \texttt{}
    def replace_italic_outside_texttt(text: str) -> str:
        parts = _split_on_latex_commands(text, ["texttt"])  # protect code spans
        result: list[str] = []
        for _i, part in enumerate(parts):
            if part.startswith("\\texttt{"):
                result.append(part)
            else:
                part = re.sub(
                    r"(?<!\*)\*([^*\s][^*]*[^*\s]|\w)\*(?!\*)",
                    r"\\textit{\1}",
                    part,
                )
                result.append(part)
        return "".join(result)

    text = replace_bold_outside_texttt(text)
    text = replace_italic_outside_texttt(text)
    return text


def _split_on_latex_commands(text: str, commands: list[str]) -> list[str]:
    r"""Split text preserving LaTeX command blocks with balanced braces.

    Safely extracts blocks like \texttt{...}, \textbf{...}, \textit{...}
    even when their content contains nested brace groups or literal braces (\{, \}).
    Returns parts in order, with command blocks intact.
    """
    parts: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            matched = None
            for cmd in commands:
                prefix = "\\" + cmd + "{"
                if text.startswith(prefix, i):
                    matched = cmd
                    break
            if matched is None:
                # Not a tracked command, consume until next backslash or end
                start = i
                i += 1
                while i < n and text[i] != "\\":
                    i += 1
                parts.append(text[start:i])
                continue

            # Capture full balanced block for the matched command
            start = i
            i += len(matched) + 2  # skip \cmd{
            depth = 1
            while i < n and depth > 0:
                ch = text[i]
                if ch == "\\" and i + 1 < n and text[i + 1] in "{}":
                    # skip escaped braces like \{ or \}
                    i += 2
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                i += 1
            parts.append(text[start:i])
        else:
            # Accumulate plain text until next backslash or end
            start = i
            while i < n and text[i] != "\\":
                i += 1
            parts.append(text[start:i])
    return parts


def _escape_underscores_outside_cite(text: str) -> str:
    r"""Escape underscores but not inside citation commands.

    Citation keys frequently contain underscores (e.g. ``Xie2016_bookdown``). Those
    underscores must be preserved verbatim inside the citation command argument,
    otherwise LaTeX writes ``\citation{Xie2016\protect \T1\textunderscore bookdown}``
    to the .aux file and bibtex aborts the whole bibliography with a
    "White space in argument" error.

    Covers all citation commands the translator can emit: ``\cite`` (numbered) plus
    ``\citep``/``\citet`` (author-date style).
    """
    # Split text on citation commands to preserve them
    parts = re.split(r"(\\cite[a-zA-Z]*\{[^}]*\})", text)
    result: list[str] = []
    for part in parts:
        if re.match(r"^\\cite[a-zA-Z]*\{", part):
            # Don't escape underscores inside citation commands
            result.append(part)
        else:
            # Escape underscores in regular text
            part = escape_unescaped(part, "_")
            result.append(part)
    return "".join(result)


def _escape_outside_latex_commands(text: str) -> str:
    """Escape special characters outside LaTeX code, reference and citation commands."""
    # Split on the LaTeX commands whose argument has to stay as it is. Bold and italic
    # are not among them, because they hold ordinary text that needs escaping.
    # Include the full citation family (\cite, \citep, \citet) so underscore-bearing
    # citation keys are never escaped inside their argument.
    parts = _split_on_latex_commands(text, ["texttt", "ref", "cite", "citep", "citet"])
    result: list[str] = []
    for _i, part in enumerate(parts):
        if part.startswith(("\\texttt{", "\\ref{", "\\cite{", "\\citep{", "\\citet{")):
            # For code blocks, ensure % is escaped so it doesn't start a LaTeX comment
            if part.startswith("\\texttt{"):
                # Replace unescaped % with \%
                part = re.sub(r"(?<!\\)%", r"\\%", part)
            result.append(part)
        else:
            part = escape_unescaped(part, "&%$#^~")
            # Escape underscores but not inside \cite{} commands
            part = _escape_underscores_outside_cite(part)
            # Handle Unicode arrows that can cause LaTeX math mode issues
            part = part.replace("→", "$\\rightarrow$")
            part = part.replace("←", "$\\leftarrow$")
            part = part.replace("↑", "$\\uparrow$")
            part = part.replace("↓", "$\\downarrow$")
            result.append(part)
    # The ~ in "Eq.~\ref{...}" comes from the converter and is a space, not text
    return "".join(result).replace("\\~{}\\ref{", "~\\ref{")


def _is_table_start(line: str, lines: list[str], i: int) -> bool:
    """Check if a line starts a markdown table."""
    return (
        "|" in line
        and line.strip().startswith("|")
        and line.strip().endswith("|")
        and i + 1 < len(lines)
        and "|" in lines[i + 1]
        and "-" in lines[i + 1]
    )


def _is_table_row(line: str) -> bool:
    """Check if a line is a valid table row."""
    return "|" in line and line.startswith("|") and line.endswith("|")


def _parse_table_caption(
    lines: list[str], i: int
) -> tuple[str | None, str | None, int | None, int | None, dict[str, str]]:
    """Parse table caption in new format after table.

    Returns:
        tuple of (caption, table_id, rotation_angle, lines_to_skip, attributes)
        lines_to_skip indicates how many lines after position i should be skipped,
        attributes holds the widths and fontsize of the table if they are given
    """
    attributes: dict[str, str] = {}
    new_format_caption = None
    table_id = None
    rotation_angle = None
    lines_to_skip = None

    # Look ahead for caption, skipping blank lines and HTML comments
    # Search up to 5 lines ahead to be flexible
    search_limit = min(i + 5, len(lines))

    for offset in range(search_limit - i):
        check_line = lines[i + offset].strip()

        # Skip blank lines and HTML comments
        if check_line == "" or (check_line.startswith("<!--") and check_line.endswith("-->")):
            continue

        # Check if this is a new-format caption
        if re.match(r"^\{#[a-zA-Z0-9_:-]+.*\}\s*\*\*.*\*\*", check_line):
            caption_line = check_line

            # Parse caption with optional attributes like rotate=90
            caption_match = re.match(r"^\{#([a-zA-Z0-9_:-]+)([^}]*)\}\s*(.+)$", caption_line)
            if caption_match:
                table_id = caption_match.group(1)
                attributes_str = caption_match.group(2).strip()
                caption_text = caption_match.group(3)

                # Extract rotation attribute if present
                if attributes_str:
                    rotation_match = re.search(r"rotate=(\d+)", attributes_str)
                    if rotation_match:
                        rotation_angle = int(rotation_match.group(1))
                    if widths_match := re.search(r"""widths=(?:"([^"]*)"|'([^']*)'|(\S+))""", attributes_str):
                        attributes["widths"] = next(filter(None, widths_match.groups()), "")
                    if size_match := re.search(
                        r"""fontsize=["']?(\d+(?:\.\d+)?)(?:pt)?["']?(?=\s|$)""", attributes_str
                    ):
                        attributes["fontsize"] = size_match.group(1)

                # Process caption text to handle markdown formatting
                new_format_caption = BOLD_CONSTRAINED_PATTERN.sub(r"\\textbf{\1}", caption_text)
                new_format_caption = re.sub(r"\*([^*]+)\*", r"\\textit{\1}", new_format_caption)

                # Convert cross-references (figures, tables, equations) in caption
                from .figure_processor import (
                    convert_equation_references_to_latex,
                    convert_figure_references_to_latex,
                )
                from .supplementary_note_processor import process_supplementary_note_references
                from .supplementary_video_processor import process_supplementary_video_references

                new_format_caption = convert_figure_references_to_latex(new_format_caption)
                new_format_caption = convert_table_references_to_latex(new_format_caption)
                new_format_caption = convert_equation_references_to_latex(new_format_caption)
                new_format_caption = process_supplementary_note_references(new_format_caption)
                new_format_caption = process_supplementary_video_references(new_format_caption)

                # Return how many lines to skip (all lines from i to caption, inclusive)
                lines_to_skip = offset + 1
                break
        else:
            # Found a non-blank, non-comment, non-caption line - stop searching
            break

    return new_format_caption, table_id, rotation_angle, lines_to_skip, attributes


def _split_table_row_respecting_backticks(row: str) -> list[str]:
    """Split a table row on pipe characters while respecting backticks.

    Args:
        row: The table row string to split

    Returns:
        List of cell contents
    """
    # Find all backtick-protected regions
    backtick_ranges = []
    in_backtick = False
    start_pos = 0

    for i, char in enumerate(row):
        if char == "`":
            if not in_backtick:
                start_pos = i
                in_backtick = True
            else:
                backtick_ranges.append((start_pos, i))
                in_backtick = False

    # Split on pipes that are not inside backticks
    cells = []
    current_cell = ""

    for i, char in enumerate(row):
        if char == "|":
            # Check if this pipe is inside backticks
            inside_backticks = any(start <= i <= end for start, end in backtick_ranges)
            if not inside_backticks:
                cells.append(current_cell.strip())
                current_cell = ""
            else:
                current_cell += char
        else:
            current_cell += char

    # Add the last cell, unless the row ends with its closing pipe
    if current_cell.strip():
        cells.append(current_cell.strip())

    # The opening pipe leaves one empty string in front. Drop only that one: any
    # other empty string is an empty cell, and removing it would shift the row.
    if row.lstrip().startswith("|"):
        cells.pop(0)

    return cells


def _warn_about_row_length(row: str, cells: list[str], num_cols: int) -> None:
    """Warn that a table row has more or fewer cells than the header.

    Args:
        row: The table row as written in the manuscript
        cells: The cells found in the row
        num_cols: Number of cells in the header
    """
    from rich.markup import escape

    from ..core.logging_config import get_logger

    counts = f"({len(cells)} instead of {num_cols})"
    if len(cells) < num_cols:
        message = f"Table row has fewer cells than the header {counts}, so the last ones stay blank: {row}"
    else:
        left_out = ", ".join(f'"{cell}"' for cell in cells[num_cols:])
        message = f"Table row has more cells than the header {counts}, so these are left out: {left_out}. Row: {row}"
    # The logger reads [text] as markup, so a citation in the row has to be escaped
    get_logger().warning(escape(message))


def convert_table_references_to_latex(text: MarkdownContent) -> LatexContent:
    r"""Convert table references from @table:id and @stable:id to LaTeX.

    Converts @table:id to Table \\ref{table:id} and @stable:id to
    Table \\ref{stable:id}.

    Args:
        text: Text containing table references

    Returns:
        Text with table references converted to LaTeX format with "Table" prefix
    """
    # Convert @table:id to Table \ref{table:id} (regular tables)
    text = re.sub(r"@table:([a-zA-Z0-9_-]+)", r"Table \\ref{table:\1}", text)

    # Convert @stable:id to Table \ref{stable:id} (supplementary tables)
    text = re.sub(r"@stable:([a-zA-Z0-9_-]+)", r"Table \\ref{stable:\1}", text)

    return text


def _determine_table_environment(width: str, rotation_angle: int | None, is_supplementary: bool) -> tuple[str, str]:
    """Determine the appropriate table environment and position."""
    if rotation_angle and is_supplementary:
        # Use unified sideways table for rotated supplementary tables
        table_env = "ssidewaystable"
        position = ""  # ssidewaystable handles positioning internally
    elif is_supplementary:
        table_env = "table*" if width == "double" else "table"
        position = "[ht]"
    else:
        table_env = "table*" if width == "double" else "table"
        position = width == "double" and "[!ht]" or "[ht]"

    return table_env, position
