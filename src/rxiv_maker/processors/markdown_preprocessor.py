"""Centralized markdown preprocessor for rxiv-maker.

This module processes rxiv-maker-specific markdown syntax before conversion
to different output formats (PDF/DOCX). It handles:
- {{py:exec}} code execution
- {{py:get variable}} variable substitution
- {{tex:...}} LaTeX block handling (format-specific)

This preprocessor is used by both PDF and DOCX pipelines to ensure consistent
markdown processing across all output formats.
"""

import re
from pathlib import Path
from typing import Optional

from ..converters.comment_processor import filter_latex_comments
from ..converters.md2tex import _protect_tex_blocks
from ..converters.python_executor import PythonExecutor, get_python_executor
from ..core.logging_config import get_logger

logger = get_logger()

# Patterns for the arguments of a LaTeX command, once _typesets_nothing has replaced
# each {group} by a null character
_OPTIONAL = r"(?:\s*\[[^\]]*\])*"
_NAME = r"\s*(?:\0|\\csname(?:(?!\\endcsname).)*\\endcsname|\\[A-Za-z@]+)"
_SIZE = r"\s*=?\s*-?[\d.]*\s*(?:(?:pt|mm|cm|in|ex|em|bp|pc|fil+)\b|\\[A-Za-z@]+)?"


def _silent_commands(argument_count: int, names: str) -> str:
    """Return a pattern for commands that take so many arguments and typeset nothing.

    The names are separated by spaces and may themselves be patterns.
    """
    arguments = f"{_OPTIONAL}{_NAME}" + rf"{_OPTIONAL}\s*\0" * (argument_count - 1) + _OPTIONAL
    return rf"\\(?:{'|'.join(names.split())})(?![A-Za-z@])\*?" + (arguments if argument_count else "")


_SILENT_CODE = re.compile(
    "|".join(
        [
            _silent_commands(
                0,
                "makeatletter makeatother begingroup endgroup expandafter global long protected relax "
                "clearpage cleardoublepage newpage (?:no)?pagebreak(?:\\[\\d\\])? FloatBarrier onecolumn twocolumn "
                "raggedbottom flushbottom raggedright centering sloppy noindent smallskip medskip bigskip vfill "
                "singlespacing onehalfspacing doublespacing linenumbers nolinenumbers restoregeometry appendix phantomsection "
                "tiny scriptsize footnotesize small normalsize large Large LARGE huge Huge normalfont selectfont",
            ),
            _silent_commands(
                1,
                "newcounter stepcounter newlength newif geometry newgeometry pagestyle thispagestyle pagenumbering "
                "vspace hspace enlargethispage linespread setstretch color captionsetup hypersetup sisetup lstset "
                "tikzset setlist graphicspath hyphenation",
            ),
            _silent_commands(
                2,
                "newcommand renewcommand providecommand DeclareRobustCommand DeclareMathOperator "
                "DeclareUnicodeCharacter newunicodechar @namedef @addtoreset setcounter addtocounter setlength "
                "addtolength counterwithin counterwithout numberwithin colorlet newcolumntype newtheorem fontsize "
                "titleformat\\*",
            ),
            _silent_commands(
                3,
                "newenvironment renewenvironment NewDocumentCommand RenewDocumentCommand ProvideDocumentCommand "
                "DeclareDocumentCommand definecolor crefname Crefname addcontentsline",
            ),
            _silent_commands(4, "titlespacing NewDocumentEnvironment RenewDocumentEnvironment"),
            _silent_commands(5, "titleformat"),
            rf"\\[gex]?def{_NAME}[^\0]*\0",
            rf"\\let{_NAME}\s*=?{_NAME}",
            r"\\(?:parindent|parskip|baselineskip|tabcolsep|columnsep|fboxsep|fboxrule|arrayrulewidth|floatsep"
            r"|textfloatsep|intextsep|abovecaptionskip|belowcaptionskip|abovedisplayskip|belowdisplayskip"
            r"|emergencystretch|tolerance|hyphenpenalty|widowpenalty|clubpenalty|looseness|vskip|hskip|penalty)"
            rf"(?![A-Za-z@]){_SIZE}(?:\s*(?:plus|minus){_SIZE})*",
        ]
    ),
    flags=re.DOTALL,
)


# A macro defined in the block: its name, its parameters and its body without {groups}
_DEFINITION = re.compile(
    r"\\(?:[gex]?def|(?:new|renew|provide)command\*?)\s*(\\[A-Za-z@]+)\s*((?:#\d)*|\[\d\])\s*\{([^{}]*)\}"
)


def _typesets_nothing(code: str) -> bool:
    r"""Tell whether LaTeX code only defines macros or sets layout.

    Every command has to be known to print nothing, so code in doubt counts as visible.
    A macro that the block defines may be used in it if its own body prints nothing.
    """
    code = re.sub(r"\\[{}]", "printed brace", filter_latex_comments(code))
    code = re.sub(r"(command\*?\s*)\{(\\[A-Za-z@]+)\}", r"\1\2", code)
    silent_macros = []
    while (shorter := re.sub(r"\{[^{}]*\}", "\0", code)) != code:
        for name, parameters, body in _DEFINITION.findall(code):
            if not _SILENT_CODE.sub("", body).strip():
                count = parameters.count("#") or int(parameters.strip("[]") or 0)
                silent_macros.append(rf"{re.escape(name)}(?![A-Za-z@])" + r"\s*\0" * count)
        code = shorter
    code = _SILENT_CODE.sub("", code)
    for macro in silent_macros:
        code = re.sub(macro, "", code)
    return not code.strip()


_LATEX_TEXT = [
    (r"\\(?:sub)?section\*?\{([^{}]*)\}", r"\n\n## \1\n\n"),
    (r"\\textbf\{([^{}]*)\}", r"**\1**"),
    (r"\\(?:textit|emph)\{([^{}]*)\}", r"*\1*"),
    (r"\\textsuperscript\{([^{}]*)\}", r"^\1^"),
    (r"\\textsubscript\{([^{}]*)\}", r"~\1~"),
]


def _latex_text_to_markdown(code: str) -> str | None:
    r"""Turn LaTeX that holds only text, references and citations into Markdown.

    ``Table~\ref{stable:kites}`` becomes ``@stable:kites``, which the Word export numbers.

    Returns:
        The Markdown, or None if the code holds anything that has no simple equivalent
    """
    text = filter_latex_comments(code).strip()
    text = re.sub(r"\\(?:begin|end)\{(?:center|flushleft|flushright)\}|\\par\b|\\\\(?![A-Za-z])", "\n\n", text)
    text = re.sub(r"\\[vh]space\*?\{[^{}]*\}", " ", text)
    text = re.sub(r"\\(?:clearpage|newpage|noindent|centering|raggedright|(?:small|med|big)skip)\b", "", text)
    # The word in front goes, because the reference brings its own
    text = re.sub(
        r"(?:\b(?:(?:Supplementary|Supp?\.)[~ ])?(?:Figure|Fig\.|Table|Note|Equation|Eq\.)[~ ])?"
        r"\\ref\{((?:fig|sfig|table|stable|eq|snote|svideo):[\w-]+)\}",
        r"@\1",
        text,
    )
    text = re.sub(
        r"[~ ]?\\cite[pt]?\{([^{}]+)\}",
        lambda cited: " [" + ";".join(f"@{key.strip()}" for key in cited[1].split(",")) + "]",
        text,
    )
    text = re.sub(r"(?<!\\)~", "\u00a0", text)
    previous = None
    while text != previous:
        previous = text
        for pattern, markdown in _LATEX_TEXT:
            text = re.sub(pattern, markdown, text)
    # Maths stays as it is, and so do escaped characters such as \%
    outside_maths = re.sub(r"(?<!\\)\$[^$]+\$|\\[%&#_${}]", "", text)
    if re.search(r"[\\{}&]", outside_maths) or not text.strip():
        return None
    return text


def _is_in_code_listing(markdown: str, position: int) -> bool:
    """Tell whether a position lies between the ``` lines of a code listing."""
    return len(re.findall(r"^\s*```", markdown[:position], flags=re.MULTILINE)) % 2 == 1


class MarkdownPreprocessor:
    """Preprocesses rxiv-maker markdown for different output formats."""

    def __init__(self, manuscript_path: Optional[str] = None):
        """Initialize markdown preprocessor.

        Args:
            manuscript_path: Path to manuscript directory for Python execution context
        """
        self.manuscript_path = Path(manuscript_path) if manuscript_path else None
        self.python_executor: Optional[PythonExecutor] = None

    def _get_python_executor(self) -> PythonExecutor:
        """Get or create Python executor instance."""
        if self.python_executor is None:
            self.python_executor = get_python_executor()
            # Set manuscript directory if available
            if self.manuscript_path:
                self.python_executor.manuscript_dir = self.manuscript_path
        return self.python_executor

    def process(
        self,
        markdown: str,
        target_format: str = "latex",
        file_path: Optional[str] = None,
    ) -> str:
        """Process markdown content for specified output format.

        Args:
            markdown: Raw markdown content with rxiv-maker syntax
            target_format: Target format ("latex" for PDF, "docx" for DOCX)
            file_path: Optional source file path for error reporting

        Returns:
            Processed markdown with rxiv-maker syntax resolved
        """
        # Step 1: Execute all {{py:exec}} blocks (in order)
        markdown = self._process_python_exec_blocks(markdown, file_path)

        # Step 2: Replace all {{py:get variable}} with values
        markdown = self._process_python_get_blocks(markdown, file_path)

        # Step 3: Handle {{tex:...}} blocks based on target format
        if target_format == "docx":
            markdown = self._strip_tex_blocks_for_docx(markdown)
            # Also clean up inline LaTeX formatting for DOCX
            markdown = self._clean_latex_formatting_for_docx(markdown)
        # For latex target, {{tex:...}} blocks are preserved and handled later

        return markdown

    def _process_python_exec_blocks(self, markdown: str, file_path: Optional[str] = None) -> str:
        """Execute all {{py:exec}} blocks and remove them from markdown.

        Args:
            markdown: Markdown content
            file_path: Source file path for error reporting

        Returns:
            Markdown with {{py:exec}} blocks executed and removed
        """
        executor = self._get_python_executor()

        # Pattern to match {{py:exec ...}} blocks
        # Use DOTALL to match across newlines
        pattern = r"\{\{py:exec\s+(.*?)\}\}"

        def execute_block(match: re.Match) -> str:
            """Execute Python code block and return empty string."""
            code = match.group(1).strip()

            # Calculate line number for error reporting
            line_number = markdown[: match.start()].count("\n") + 1

            try:
                executor.execute_initialization_block(
                    code, manuscript_file=file_path or "manuscript", line_number=line_number
                )
                # Successfully executed, remove the block from output
                return ""
            except Exception as e:
                # Log error but don't halt processing
                logger.error(f"Python execution error in {file_path or 'manuscript'}:{line_number}: {e}")
                # Return placeholder to make error visible in output
                return f"[ERROR: Python execution failed at line {line_number}]"

        # Process all {{py:exec}} blocks
        result = re.sub(pattern, execute_block, markdown, flags=re.DOTALL)

        return result

    def _process_python_get_blocks(self, markdown: str, file_path: Optional[str] = None) -> str:
        """Replace all {{py:get variable}} with variable values.

        Args:
            markdown: Markdown content
            file_path: Source file path for error reporting

        Returns:
            Markdown with {{py:get}} blocks replaced with values
        """
        executor = self._get_python_executor()

        # Pattern to match {{py:get variable_name}}
        pattern = r"\{\{py:get\s+([^}]+)\}\}"

        def get_variable(match: re.Match) -> str:
            """Get variable value and return as string."""
            variable_name = match.group(1).strip()

            # Calculate line number for error reporting
            line_number = markdown[: match.start()].count("\n") + 1

            try:
                value = executor.get_variable_value(
                    variable_name, line_number=line_number, file_path=file_path or "manuscript"
                )
                return str(value)
            except Exception as e:
                # Log error and return placeholder
                logger.error(f"Variable '{variable_name}' not found in {file_path or 'manuscript'}:{line_number}: {e}")
                return f"[ERROR: {variable_name}]"

        # Process all {{py:get}} blocks
        result = re.sub(pattern, get_variable, markdown)

        return result

    def _drop_silent_tex_blocks(self, markdown: str) -> str:
        """Remove the {{tex:...}} blocks that only define macros or set layout.

        Args:
            markdown: Markdown content

        Returns:
            Markdown without the {{tex:...}} blocks that typeset nothing
        """
        kept = []
        position = 0
        for opening in re.finditer(r"^\{\{tex:", markdown, flags=re.MULTILINE):
            # The block ends where its braces balance, as in the PDF pipeline
            depth = 0
            for brace in re.compile(r"[{}]").finditer(markdown, opening.start()):
                depth += 1 if brace.group() == "{" else -1
                if depth == 0:
                    break
            else:
                continue
            code = markdown[opening.end() : brace.end() - 2]
            if _typesets_nothing(code) and not _is_in_code_listing(markdown, opening.start()):
                kept.append(markdown[position : opening.start()])
                position = brace.end()
        return "".join(kept) + markdown[position:]

    def _strip_tex_blocks_for_docx(self, markdown: str) -> str:
        """Convert {{tex:...}} blocks for DOCX output with visible note.

        For DOCX, we can't execute raw LaTeX, so we keep the block visible
        with a note indicating it cannot be converted. A block that typesets
        nothing is left out, and one that holds only text, references and citations
        becomes Markdown.

        Args:
            markdown: Markdown content

        Returns:
            Markdown with {{tex:...}} blocks replaced with formatted notes
        """
        markdown = self._drop_silent_tex_blocks(markdown)

        markdown, blocks = _protect_tex_blocks(markdown)
        for placeholder, block in blocks.items():
            text = _latex_text_to_markdown(block[len("{{tex:") : -len("}}")])
            markdown = markdown.replace(placeholder, block if text is None else text)

        # Pattern to match {{tex: ... }} blocks
        # Only match {{tex: at start of line to avoid matching inline mentions in backticks
        # Match until we find }} on its own line (after newline)
        # This prevents matching }} inside LaTeX code like {\textbf{...}}
        # Stop at the next {{tex:, so that a block on one line does not run on to the end of a later one
        # Use MULTILINE for ^ to match line starts, DOTALL so . matches newlines
        pattern = r"^\{\{tex:((?:(?!^\{\{tex:).)*?)\n\s*\}\}"

        def handle_tex_block(match: re.Match) -> str:
            """Handle LaTeX block for DOCX export - keep visible with note."""
            if _is_in_code_listing(markdown, match.start()):
                return match.group(0)

            tex_content = match.group(1).strip()

            # Only process multi-line blocks (those with newlines)
            # Single-line mentions are likely syntax examples in explanatory text
            if "\n" not in tex_content:
                # Convert inline mentions to code format
                return f"`{{{{tex:{tex_content}}}}}`"

            # Check if this is a large table/complex structure
            is_table = "\\begin{" in tex_content and ("table" in tex_content or "longtable" in tex_content)

            # For tables, preserve the raw LaTeX between sentinels so the DOCX
            # writer can render it to an image (see docx_writer._add_tex_table).
            # The writer falls back to a textual placeholder if rendering fails.
            if is_table:
                return f"\n\n<<TEX_TABLE_START>>\n{tex_content}\n<<TEX_TABLE_END>>\n\n"
            else:
                # For other LaTeX blocks, show a compact version
                # Truncate very long content
                display_content = tex_content if len(tex_content) < 200 else tex_content[:200] + "\n..."
                note = (
                    f"\n\n**[LaTeX Content]** _(See PDF for proper rendering)_\n\n```latex\n{display_content}\n```\n\n"
                )

            return note

        # Process all {{tex:...}} blocks
        # MULTILINE: ^ matches line starts, DOTALL: . matches newlines
        result = re.sub(pattern, handle_tex_block, markdown, flags=re.MULTILINE | re.DOTALL)

        return result

    def _clean_latex_formatting_for_docx(self, markdown: str) -> str:
        r"""Clean inline LaTeX formatting that doesn't translate well to DOCX.

        This handles common LaTeX patterns like:
        - {\\color{red}R} → R (colored text)
        - $\\chi$ → χ (Greek letters)
        - Other LaTeX commands that should be simplified

        Args:
            markdown: Markdown content

        Returns:
            Markdown with LaTeX formatting cleaned for DOCX
        """
        # Replace colored text {\\color{...}text} with just text
        markdown = re.sub(r"\{\\color\{[^}]+\}([^}]+)\}", r"\1", markdown)

        # Replace common Greek letters in math mode
        greek_letters = {
            r"\$\\chi\$": "χ",
            r"\$\\alpha\$": "α",
            r"\$\\beta\$": "β",
            r"\$\\gamma\$": "γ",
            r"\$\\delta\$": "δ",
            r"\$\\epsilon\$": "ε",
            r"\$\\theta\$": "θ",
            r"\$\\lambda\$": "λ",
            r"\$\\mu\$": "μ",
            r"\$\\pi\$": "π",
            r"\$\\sigma\$": "σ",
            r"\$\\tau\$": "τ",
            r"\$\\phi\$": "φ",
            r"\$\\omega\$": "ω",
        }

        for latex_pattern, unicode_char in greek_letters.items():
            markdown = re.sub(latex_pattern, unicode_char, markdown)

        # NOTE: Label markers like {#fig:label} are NOT removed here because
        # docx_exporter needs them to create the cross-reference mapping.
        # They will be removed later in docx_exporter after the mapping is created.

        return markdown

    def reset_context(self) -> None:
        """Reset Python execution context."""
        if self.python_executor:
            self.python_executor.reset_context()
            self.python_executor = None


# Global preprocessor instance for reuse across processing
_global_preprocessor: Optional[MarkdownPreprocessor] = None


def get_markdown_preprocessor(manuscript_path: Optional[str] = None) -> MarkdownPreprocessor:
    """Get or create global markdown preprocessor instance.

    Args:
        manuscript_path: Path to manuscript directory

    Returns:
        MarkdownPreprocessor instance
    """
    global _global_preprocessor
    if _global_preprocessor is None or manuscript_path is not None:
        _global_preprocessor = MarkdownPreprocessor(manuscript_path=manuscript_path)
    return _global_preprocessor


def reset_markdown_preprocessor() -> None:
    """Reset global markdown preprocessor instance.

    Useful for testing to ensure clean state between tests.
    """
    global _global_preprocessor
    if _global_preprocessor:
        _global_preprocessor.reset_context()
    _global_preprocessor = None
