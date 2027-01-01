"""Template processing utilities for Rxiv-Maker.

This module handles template content generation and replacement operations.
"""

import os
import re
from pathlib import Path

try:
    from .. import __version__
    from ..converters.md2tex import extract_content_sections
    from ..converters.text_formatters import escape_prose
    from .author_processor import (
        generate_authors_and_affiliations,
        generate_corresponding_authors,
        generate_extended_author_info,
    )
    from .supplement_layout import arrange_supplement, wants_one_per_page
except ImportError:
    # Fallback for when run as script
    from ..converters.md2tex import extract_content_sections
    from ..converters.text_formatters import escape_prose
    from .author_processor import (
        generate_authors_and_affiliations,
        generate_corresponding_authors,
        generate_extended_author_info,
    )
    from .supplement_layout import arrange_supplement, wants_one_per_page

    try:
        from .. import __version__
    except ImportError:
        __version__ = "unknown"


def get_template_path():
    """Get the path to the template file."""
    # Try pkg_resources first for installed packages (most reliable)
    try:
        import pkg_resources

        template_path = Path(pkg_resources.resource_filename("rxiv_maker", "tex/template.tex"))
        if template_path.exists():
            return template_path
    except Exception:  # nosec B110 - any pkg_resources failure falls through to the path fallbacks below
        pass

    # Fallback to relative path for development/source installations
    template_path = Path(__file__).parent.parent / "tex" / "template.tex"
    if template_path.exists():
        return template_path

    # Final fallback - try parent.parent.parent for old structure
    fallback_path = Path(__file__).parent.parent.parent / "tex" / "template.tex"
    if fallback_path.exists():
        return fallback_path

    # If all else fails, raise a descriptive error
    raise FileNotFoundError(
        f"Could not find template.tex file. Searched locations:\n"
        f"  - Package resource: rxiv_maker/tex/template.tex\n"
        f"  - Relative path: {Path(__file__).parent.parent / 'tex' / 'template.tex'}\n"
        f"  - Fallback path: {Path(__file__).parent.parent.parent / 'tex' / 'template.tex'}"
    )


def find_supplementary_md(manuscript_path=None):
    """Find supplementary information file in the manuscript directory.

    Args:
        manuscript_path: Path to the manuscript directory (if None, uses PathManager logic)
    """
    if manuscript_path:
        # Use provided manuscript path
        manuscript_dir = Path(manuscript_path)
        supplementary_md = manuscript_dir / "02_SUPPLEMENTARY_INFO.md"
        if supplementary_md.exists():
            return supplementary_md
    else:
        # Legacy fallback for when no path is provided
        current_dir = Path.cwd()
        manuscript_path = os.getenv("MANUSCRIPT_PATH", "MANUSCRIPT")

        # First try directly in current directory (when already in manuscript dir)
        supplementary_md = current_dir / "02_SUPPLEMENTARY_INFO.md"
        if supplementary_md.exists():
            return supplementary_md

        # Then try in manuscript_path subdirectory (when called from parent dir)
        supplementary_md = current_dir / manuscript_path / "02_SUPPLEMENTARY_INFO.md"
        if supplementary_md.exists():
            return supplementary_md

    return None


def generate_supplementary_cover_page(yaml_metadata, contents=""):
    """Generate LaTeX code for the supplementary information cover page.

    Args:
        yaml_metadata: Manuscript metadata dictionary
        contents: LaTeX of the contents list, if the cover has one
    """
    # Extract title information
    title_info = yaml_metadata.get("title", {})
    long_title = "Supplementary Information"

    if isinstance(title_info, list):
        # Handle list format
        for item in title_info:
            if isinstance(item, dict) and "long" in item:
                long_title = item["long"]
    elif isinstance(title_info, dict):
        long_title = title_info.get("long", "Supplementary Information")
    else:
        long_title = str(title_info) if title_info else "Supplementary Information"

    footer = """\\vspace{\\fill}

% Footer information
\\begin{minipage}{\\textwidth}
\\centering
% Generated text removed
\\end{minipage}

\\end{center}"""
    if contents:
        footer = f"""\\end{{center}}

\\vspace{{\\fill}}

\\begin{{rxivcontents}}
{contents}
\\end{{rxivcontents}}"""

    # Create the cover page LaTeX
    cover_latex = f"""
% Supplementary Information Cover Page
\\newpage
\\thispagestyle{{empty}}
\\begin{{center}}

\\vspace*{{3cm}}

% Document type
\\textbf{{\\Large Supplementary Information}}

\\vspace{{3cm}}

% Main title section
{{\\Huge\\textbf{{{escape_prose(long_title)}}}}}

{footer}
\\newpage
"""

    return cover_latex


def generate_supplementary_tex(output_dir, yaml_metadata=None, manuscript_path=None):
    """Generate Supplementary.tex file from supplementary markdown."""
    from ..converters.md2tex import convert_markdown_to_latex
    from ..utils.docx_helpers import remove_yaml_header

    supplementary_md = find_supplementary_md(manuscript_path)
    if not supplementary_md:
        # Create empty supplementary file
        supplementary_tex_path = Path(output_dir) / "Supplementary.tex"
        with open(supplementary_tex_path, "w", encoding="utf-8") as f:
            f.write("% No supplementary information provided\n")
        return

    # Read and parse supplementary markdown content
    with open(supplementary_md, encoding="utf-8") as f:
        supplementary_content = f.read()

    # Parse and separate content into sections
    one_per_page = wants_one_per_page(yaml_metadata)
    sections = parse_supplementary_sections(remove_yaml_header(supplementary_content), one_per_page=one_per_page)

    # Get citation style from metadata (default to "numbered")
    citation_style = yaml_metadata.get("citation_style", "numbered") if yaml_metadata else "numbered"

    # Convert what comes before the sections, except the title that the cover page prints
    opening = re.sub(
        r"^# Supplementary Information[ \t]*$", "", sections["opening"], flags=re.MULTILINE | re.IGNORECASE
    )
    opening = re.sub(r"^## (.+)$", r"\\section*{\1}", opening, flags=re.MULTILINE)
    options = {
        "is_supplementary": True,
        "citation_style": citation_style,
        "table_side_rules": not one_per_page,
        "video_pages": one_per_page,
    }
    opening_latex = convert_markdown_to_latex(opening, **options).strip()

    # Convert each section to LaTeX separately
    tables_latex = ""
    notes_latex = ""
    figures_latex = ""
    videos_latex = ""

    if sections["tables"]:
        # Process tables section with special handling for section headers
        tables_content = sections["tables"]

        # Convert section headers to regular LaTeX sections
        tables_content = re.sub(r"^## (.+)$", r"\\section*{\1}", tables_content, flags=re.MULTILINE)

        tables_latex = "% Supplementary Tables\n\n" + convert_markdown_to_latex(tables_content, **options)

    if sections["notes"]:
        # Process notes section with special handling for section headers
        notes_content = sections["notes"]

        # Convert section headers to regular LaTeX sections (not supplementary notes)
        # This prevents "## Supplementary Notes" from becoming
        # "Supp. Note 1: Supplementary Notes"
        notes_content = re.sub(r"^## (.+)$", r"\\section*{\1}", notes_content, flags=re.MULTILINE)

        # Set up supplementary note numbering before the content
        note_setup = """
% Setup subsection numbering for supplementary notes
\\renewcommand{\\thesubsection}{Supp. Note \\arabic{subsection}}
\\setcounter{subsection}{0}

"""
        notes_latex = "% Supplementary Notes\n" + note_setup + convert_markdown_to_latex(notes_content, **options)

    if sections["figures"]:
        # Process figures section with special handling for section headers
        figures_content = sections["figures"]

        # Convert section headers to regular LaTeX sections
        figures_content = re.sub(r"^## (.+)$", r"\\section*{\1}", figures_content, flags=re.MULTILINE)

        figures_latex = "% Supplementary Figures\n\n" + convert_markdown_to_latex(figures_content, **options)

    if sections["videos"]:
        videos_content = re.sub(r"^## (.+)$", r"\\section*{\1}", sections["videos"], flags=re.MULTILINE)
        videos_latex = "% Supplementary Videos\n\n" + convert_markdown_to_latex(videos_content, **options)

    # Combine sections in the order the markdown gives them (tables, notes, figures when unstated)
    parts = {"tables": tables_latex, "notes": notes_latex, "figures": figures_latex}
    order = sections.get("order") or []
    order = order + [k for k in ("tables", "notes", "figures") if k not in order]
    contents_latex = ""
    if one_per_page:
        supplementary_latex, contents_latex = arrange_supplement(
            {"opening": opening_latex, "videos": videos_latex, **parts}, order, sections["titles"]
        )
    else:
        supplementary_latex = "\n".join(parts[k] for k in order)
    if opening_latex and not one_per_page:
        supplementary_latex = f"{opening_latex}\n\n{supplementary_latex}"

    # Set up supplementary figure and table environment and numbering
    supplementary_setup = """% Setup for supplementary figures and tables
% Note: All supplementary counters and environments are already defined
% in the class file
\\renewcommand{\\figurename}{Sup. Fig.}
\\renewcommand{\\tablename}{Sup. Table}
% Reset supplementary figure counter to start from 1
\\setcounter{sfigure}{0}
% Reset supplementary table counter to start from 1
\\setcounter{stable}{0}

"""
    if one_per_page:
        supplementary_setup += "\\rxivoneperpage\n\n"

    # Process the LaTeX to convert figure environments to sfigure environments
    # Replace \begin{figure} with \begin{sfigure} and \end{figure} with \end{sfigure}
    # Also handle two-column figures (figure* -> sfigure*)
    # Also preserve \newpage commands that come after figures
    # (with or without line breaks)
    supplementary_latex = supplementary_latex.replace("\\begin{figure*}", "\\begin{sfigure*}")
    supplementary_latex = supplementary_latex.replace("\\begin{figure}", "\\begin{sfigure}")
    # Handle newpage with line breaks (using escaped backslashes)
    supplementary_latex = supplementary_latex.replace("\\end{figure*}\n\\newpage", "\\end{sfigure*}\n\\newpage")
    supplementary_latex = supplementary_latex.replace("\\end{figure}\n\\newpage", "\\end{sfigure}\n\\newpage")
    # Handle newpage without line breaks
    supplementary_latex = supplementary_latex.replace("\\end{figure*}\\newpage", "\\end{sfigure*}\\newpage")
    supplementary_latex = supplementary_latex.replace("\\end{figure}\\newpage", "\\end{sfigure}\\newpage")
    # Handle remaining figure endings
    supplementary_latex = supplementary_latex.replace("\\end{figure*}", "\\end{sfigure*}")
    supplementary_latex = supplementary_latex.replace("\\end{figure}", "\\end{sfigure}")

    # Process the LaTeX to convert table environments to stable environments
    # Replace \begin{table} with \begin{stable} and \end{table} with \end{stable}
    # Also preserve \newpage commands that come after tables
    # (with or without line breaks)
    supplementary_latex = supplementary_latex.replace("\\begin{table}", "\\begin{stable}")
    # Handle newpage with line breaks (using escaped backslashes)
    supplementary_latex = supplementary_latex.replace("\\end{table}\n\\newpage", "\\end{stable}\n\\newpage")
    # Handle newpage without line breaks
    supplementary_latex = supplementary_latex.replace("\\end{table}\\newpage", "\\end{stable}\\newpage")
    # Handle remaining table endings
    supplementary_latex = supplementary_latex.replace("\\end{table}", "\\end{stable}")

    # Also handle two-column tables
    supplementary_latex = supplementary_latex.replace("\\begin{table*}", "\\begin{stable*}")
    # Handle newpage with line breaks (using escaped backslashes)
    supplementary_latex = supplementary_latex.replace("\\end{table*}\n\\newpage", "\\end{stable*}\n\\newpage")
    # Handle newpage without line breaks
    supplementary_latex = supplementary_latex.replace("\\end{table*}\\newpage", "\\end{stable*}\\newpage")
    # Handle remaining table* endings
    supplementary_latex = supplementary_latex.replace("\\end{table*}", "\\end{stable*}")

    # Generate cover page if yaml_metadata is provided
    cover_page_latex = ""
    if yaml_metadata:
        cover_page_latex = generate_supplementary_cover_page(yaml_metadata, contents_latex)

    # Combine setup, cover page, and content
    final_latex = supplementary_setup + cover_page_latex + supplementary_latex

    # Write Supplementary.tex file
    supplementary_tex_path = Path(output_dir) / "Supplementary.tex"
    with open(supplementary_tex_path, "w", encoding="utf-8") as f:
        f.write(final_latex)

    print(f"Generated supplementary information: {supplementary_tex_path}")


def generate_keywords(yaml_metadata):
    """Generate LaTeX keywords section from YAML metadata."""
    keywords = yaml_metadata.get("keywords", [])

    if not keywords:
        return "% No keywords found\n"

    # Join keywords with ' | ' separator
    keywords_str = " | ".join(keywords)

    result = "\\begin{keywords}\n"
    result += keywords_str
    result += "\n\\end{keywords}"

    return result


def generate_bibliography(yaml_metadata, output_dir=None):
    """Generate LaTeX bibliography section from YAML metadata.

    Args:
        yaml_metadata: Manuscript metadata dictionary
        output_dir: Output directory for generated files (optional)

    Returns:
        LaTeX bibliography command string
    """
    from pathlib import Path

    from ..utils.bst_generator import generate_bst_file

    bibliography_config = yaml_metadata.get("bibliography", "03_REFERENCES")

    # Handle both dict and string formats for backward compatibility
    if isinstance(bibliography_config, dict):
        bibliography = bibliography_config.get("file", "03_REFERENCES")
    else:
        bibliography = bibliography_config

    # Remove .bib extension if present
    if bibliography.endswith(".bib"):
        bibliography = bibliography[:-4]

    # Generate custom .bst file with author name format preference
    if output_dir:
        author_format = yaml_metadata.get("bibliography_author_format", "lastname_firstname")
        try:
            output_path = Path(output_dir)
            generate_bst_file(author_format, output_path)
        except Exception as e:
            # Log warning but don't fail - fall back to default .bst
            import logging

            logger = logging.getLogger(__name__)
            logger.warning(f"Failed to generate custom .bst file: {e}. Using default.")

    return f"\\bibliography{{{bibliography}}}"


def _supplementary_has_citations(article_md):
    r"""Best-effort check for whether the SI markdown contains any citations.

    Used to decide whether a split build should print a "Supplementary References"
    list: an SI with no citations would otherwise get an empty heading. Matches both
    markdown ``[@key]`` citations and real ``\cite{...}`` commands (the escaped display
    form ``\textbackslash cite\{...\}`` in syntax tables does not match). Defaults to
    True on any uncertainty so a real reference list is never dropped.
    """
    try:
        si_path = Path(article_md).parent / "02_SUPPLEMENTARY_INFO.md"
        if not si_path.is_file():
            return False
        text = si_path.read_text(encoding="utf-8")
        return bool(re.search(r"\[@[A-Za-z0-9_]", text) or re.search(r"\\cite[a-z]*\{", text))
    except Exception:
        return True


def process_template_replacements(template_content, yaml_metadata, article_md, output_dir=None, split_si=False):
    """Process all template replacements with metadata and content.

    Args:
        template_content: LaTeX template content
        yaml_metadata: Manuscript metadata dictionary
        article_md: Article markdown content
        output_dir: Output directory for generated files (optional)
        split_si: Use separate main/SI bibliographies (bibunits), each numbered from 1,
            so the PDF can be split into self-contained main and SI documents

    Returns:
        Processed template content with all replacements
    """
    # Process draft watermark based on status field
    is_draft = False
    if "status" in yaml_metadata:
        status = str(yaml_metadata["status"]).lower()
        is_draft = status == "draft"

    if is_draft:
        # Enable watermark option in document class
        template_content = template_content.replace(
            r"\documentclass[times, twoside]{rxiv_maker_style}",
            r"\documentclass[times, twoside, watermark]{rxiv_maker_style}",
        )

    # Process citation style
    # Note: Must use \def (not \renewcommand) since this runs BEFORE \documentclass loads the class
    citation_style = yaml_metadata.get("citation_style", "numbered")
    if citation_style == "author-date":
        citation_style_cmd = "\\def\\rxivcitationstyle{author-date}\n"
    else:
        # Default to numbered (no need to set explicitly as it's the default)
        citation_style_cmd = ""
    template_content = template_content.replace("<PY-RPL:CITATION-STYLE>", citation_style_cmd)

    # Process line numbers
    txt = ""
    if "use_line_numbers" in yaml_metadata:
        use_line_numbers = str(yaml_metadata["use_line_numbers"]).lower() == "true"
        if use_line_numbers:
            txt = "% Add number to the lines\n\\usepackage{lineno}\n\\linenumbers\n"
    template_content = template_content.replace("<PY-RPL:USE-LINE-NUMBERS>", txt)

    # Process date
    date_str = yaml_metadata.get("date", "")
    txt = f"\\renewcommand{{\\today}}{{{date_str}}}\n" if date_str else ""
    template_content = template_content.replace("<PY-RPL:DATE>", txt)

    # Process lead author
    lead_author = "Unknown"
    if "title" in yaml_metadata:
        title_data = yaml_metadata["title"]
        if isinstance(title_data, list):
            for item in title_data:
                if isinstance(item, dict) and "lead_author" in item:
                    lead_author = item["lead_author"]
                    break
        elif isinstance(title_data, dict) and "lead_author" in title_data:
            lead_author = title_data["lead_author"]

    if lead_author == "Unknown" and "authors" in yaml_metadata and yaml_metadata["authors"]:
        # get the last name of the first author
        first_author = yaml_metadata["authors"][0]
        if isinstance(first_author, dict) and "name" in first_author:
            lead_author = first_author["name"].split()[-1]
        elif isinstance(first_author, str):
            lead_author = first_author.split()[-1]
    txt = f"\\leadauthor{{{lead_author}}}\n"
    template_content = template_content.replace("<PY-RPL:LEAD-AUTHOR>", txt)

    # Process long title
    long_title = "Untitled Article"
    if "title" in yaml_metadata:
        if isinstance(yaml_metadata["title"], dict) and "long" in yaml_metadata["title"]:
            long_title = yaml_metadata["title"]["long"]
        elif isinstance(yaml_metadata["title"], list):
            for item in yaml_metadata["title"]:
                if isinstance(item, dict) and "long" in item:
                    long_title = item["long"]
                    break
        elif isinstance(yaml_metadata["title"], str):
            long_title = yaml_metadata["title"]
    txt = f"\\title{{{escape_prose(long_title)}}}\n"
    template_content = template_content.replace("<PY-RPL:LONG-TITLE-STR>", txt)

    # Process short title
    short_title = "Untitled"
    if "title" in yaml_metadata:
        if isinstance(yaml_metadata["title"], dict) and "short" in yaml_metadata["title"]:
            short_title = yaml_metadata["title"]["short"]
        elif isinstance(yaml_metadata["title"], list):
            for item in yaml_metadata["title"]:
                if isinstance(item, dict) and "short" in item:
                    short_title = item["short"]
                    break
        elif isinstance(yaml_metadata["title"], str):
            short_title = (
                yaml_metadata["title"][:50] + "..." if len(yaml_metadata["title"]) > 50 else yaml_metadata["title"]
            )
    txt = f"\\shorttitle{{{escape_prose(short_title)}}}\n"
    template_content = template_content.replace("<PY-RPL:SHORT-TITLE-STR>", txt)

    # Generate authors and affiliations dynamically
    authors_and_affiliations = generate_authors_and_affiliations(yaml_metadata)
    template_content = template_content.replace("<PY-RPL:AUTHORS-AND-AFFILIATIONS>", authors_and_affiliations)

    # Generate corresponding authors section
    corresponding_authors = generate_corresponding_authors(yaml_metadata)
    template_content = template_content.replace("<PY-RPL:CORRESPONDING-AUTHORS>", corresponding_authors)

    # Generate extended author information section
    extended_author_info = generate_extended_author_info(yaml_metadata)
    template_content = template_content.replace("<PY-RPL:EXTENDED-AUTHOR-INFO>", extended_author_info)

    # Generate keywords section
    keywords_section = generate_keywords(yaml_metadata)
    template_content = template_content.replace("<PY-RPL:KEYWORDS>", keywords_section)

    # Generate bibliography section (also generates the custom .bst file as a side effect)
    bibliography_section = generate_bibliography(yaml_metadata, output_dir)
    if split_si:
        # In split mode, two independent bibliographies (bibunits): the main body and
        # the SI each get their own reference list, numbered from 1, so the split PDFs
        # are self-contained. The \bibliography command is replaced by \putbib.
        bib_cfg = yaml_metadata.get("bibliography", "03_REFERENCES")
        bib_name = bib_cfg.get("file", "03_REFERENCES") if isinstance(bib_cfg, dict) else bib_cfg
        if bib_name.endswith(".bib"):
            bib_name = bib_name[:-4]
        # The bibliography style is given as the bibunit's optional argument so each unit
        # records it directly. \defaultbibliographystyle alone proved unreliable for the
        # second unit (its bu2.aux came out without a \bibstyle, yielding an empty SI
        # bibliography); the build also guards against that at the aux level before BibTeX.
        style = "rxiv_maker_style"
        # Only print a "Supplementary References" list when the SI actually cites something,
        # otherwise the heading would appear with nothing under it.
        si_has_citations = _supplementary_has_citations(article_md)
        si_end = "\\end{bibunit}"
        if si_has_citations:
            si_end = "\\newpage\n\\section*{Supplementary References}\n\\putbib\n\\end{bibunit}"
        template_content = template_content.replace("<PY-RPL:BIBLIOGRAPHY>", "\\putbib")
        template_content = template_content.replace(
            "<PY-RPL:BIBUNITS-SETUP>",
            f"\\usepackage{{bibunits}}\n\\defaultbibliographystyle{{{style}}}\n\\defaultbibliography{{{bib_name}}}",
        )
        template_content = template_content.replace("<PY-RPL:BIBUNIT-MAIN-BEGIN>", f"\\begin{{bibunit}}[{style}]")
        template_content = template_content.replace("<PY-RPL:BIBUNIT-MAIN-END>", "\\end{bibunit}")
        template_content = template_content.replace("<PY-RPL:BIBUNIT-SI-BEGIN>", f"\\begin{{bibunit}}[{style}]")
        template_content = template_content.replace(
            "<PY-RPL:BIBUNIT-SI-END>",
            si_end,
        )
    else:
        template_content = template_content.replace("<PY-RPL:BIBLIOGRAPHY>", bibliography_section)
        for _ph in (
            "BIBUNITS-SETUP",
            "BIBUNIT-MAIN-BEGIN",
            "BIBUNIT-MAIN-END",
            "BIBUNIT-SI-BEGIN",
            "BIBUNIT-SI-END",
        ):
            template_content = template_content.replace(f"<PY-RPL:{_ph}>", "")

    # Extract content sections from markdown
    # Get citation style from metadata
    citation_style = yaml_metadata.get("citation_style", "numbered")
    content_sections, section_titles, section_order = extract_content_sections(article_md, citation_style)

    # Replace content placeholders with extracted sections
    template_content = template_content.replace("<PY-RPL:ABSTRACT>", content_sections.get("abstract", ""))

    # Handle Methods section based on methods_placement configuration
    methods_placement = yaml_metadata.get("methods_placement", "after_bibliography")
    methods_content = content_sections.get("methods", "").strip()

    # Map numeric values to string options for backward compatibility
    numeric_mapping = {
        1: "after_intro",
        2: "after_results",
        3: "after_discussion",
        4: "after_bibliography",
    }

    if isinstance(methods_placement, int) and methods_placement in numeric_mapping:
        methods_placement = numeric_mapping[methods_placement]

    # Validate methods_placement value and fallback to "after_bibliography" if invalid
    valid_placements = ["after_intro", "after_results", "after_discussion", "after_bibliography"]
    if methods_placement not in valid_placements:
        import sys

        print(
            f'⚠️  Warning: Invalid methods_placement value "{methods_placement}". '
            f'Using "after_bibliography" as fallback. Valid options: {", ".join(valid_placements)} or numeric values 1-4',
            file=sys.stderr,
        )
        methods_placement = "after_bibliography"

    # Handle main/introduction section with proper header and include all custom sections
    main_section_parts = []

    # Build main section in standard order
    if content_sections.get("introduction"):
        # If there's an introduction section, use it with "Introduction" header
        main_section_content = content_sections["introduction"]
        main_section_parts.append(f"\\section*{{Introduction}}\n\n{main_section_content}")

        # after_intro mode: insert Methods right after Introduction
        if methods_placement == "after_intro" and methods_content:
            main_section_parts.append(f"\\section*{{Methods}}\n\n{methods_content}")

    elif content_sections.get("main"):
        # If there's a main section (but no introduction), use it with "Main" header
        main_section_content = content_sections["main"]
        main_section_parts.append(f"\\section*{{Main}}\n\n{main_section_content}")

        # after_intro mode: insert Methods after Main section if no Introduction exists
        if methods_placement == "after_intro" and methods_content:
            main_section_parts.append(f"\\section*{{Methods}}\n\n{methods_content}")

    # Include all custom sections (sections that don't map to standard academic paper sections)
    standard_sections = {
        "abstract",
        "introduction",
        "main",
        "methods",
        "results",
        "discussion",
        "conclusion",
        "data_availability",
        "code_availability",
        "manuscript_preparation",
        "author_contributions",
        "acknowledgements",
        "competing_interests",
        "funding",
    }

    custom_sections = []
    for section_key, section_content in content_sections.items():
        if section_key not in standard_sections and section_content.strip():
            # Add section header using the original title
            section_title = section_titles.get(section_key, section_key.replace("_", " ").title())
            custom_section_with_header = f"\\section*{{{escape_prose(section_title)}}}\n\n{section_content}"
            custom_sections.append(custom_section_with_header)

    # Add all custom sections to the main section
    if custom_sections:
        main_section_parts.extend(custom_sections)

    # Combine all parts into the final main section
    main_section = "\n\n".join(main_section_parts) if main_section_parts else ""

    template_content = template_content.replace("<PY-RPL:MAIN-SECTION>", main_section)

    # Handle main content sections conditionally
    # Results section
    results_content = content_sections.get("results", "").strip()
    if results_content:
        results_section = f"\\section*{{Results}}\n\n{results_content}"
    else:
        results_section = ""
    template_content = template_content.replace("<PY-RPL:RESULTS-SECTION>", results_section)

    # Discussion section
    discussion_content = content_sections.get("discussion", "").strip()
    if discussion_content:
        discussion_section = f"\\section*{{Discussion}}\n\n{discussion_content}"
    else:
        discussion_section = ""
    template_content = template_content.replace("<PY-RPL:DISCUSSION-SECTION>", discussion_section)

    # Conclusions section
    conclusions_content = content_sections.get("conclusion", "").strip()
    if conclusions_content:
        conclusions_section = f"\\section*{{Conclusions}}\n\n{conclusions_content}"
    else:
        conclusions_section = ""
    template_content = template_content.replace("<PY-RPL:CONCLUSIONS-SECTION>", conclusions_section)

    # Handle Methods section placement based on configuration
    if methods_placement == "after_results" and methods_content:
        methods_section = f"\\section*{{Methods}}\n\n{methods_content}"
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-RESULTS>", methods_section)
    else:
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-RESULTS>", "")

    if methods_placement == "after_discussion" and methods_content:
        methods_section = f"\\section*{{Methods}}\n\n{methods_content}"
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-DISCUSSION>", methods_section)
    else:
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-DISCUSSION>", "")

    if methods_placement == "after_bibliography" and methods_content:
        methods_section = f"\\section*{{Methods}}\n\n{methods_content}"
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-BIBLIOGRAPHY>", methods_section)
    else:
        template_content = template_content.replace("<PY-RPL:METHODS-AFTER-BIBLIOGRAPHY>", "")

    # Handle optional sections conditionally
    # Data availability
    data_availability = content_sections.get("data_availability", "").strip()
    if data_availability:
        data_block = f"""\\begin{{data}}
{data_availability}
\\end{{data}}"""
    else:
        data_block = ""
    template_content = template_content.replace("<PY-RPL:DATA-AVAILABILITY-BLOCK>", data_block)

    # Code availability
    code_availability = content_sections.get("code_availability", "").strip()
    if code_availability:
        code_block = f"""\\begin{{code}}
{code_availability}
\\end{{code}}"""
    else:
        code_block = ""
    template_content = template_content.replace("<PY-RPL:CODE-AVAILABILITY-BLOCK>", code_block)

    # Author contributions
    author_contributions = content_sections.get("author_contributions", "").strip()
    if author_contributions:
        contributions_block = f"""\\begin{{contributions}}
{author_contributions}
\\end{{contributions}}"""
    else:
        contributions_block = ""
    template_content = template_content.replace("<PY-RPL:AUTHOR-CONTRIBUTIONS-BLOCK>", contributions_block)

    # Acknowledgements
    acknowledgements = content_sections.get("acknowledgements", "").strip()
    if acknowledgements:
        acknowledgements_block = f"""\\begin{{acknowledgements}}
{acknowledgements}
\\end{{acknowledgements}}"""
    else:
        acknowledgements_block = ""
    template_content = template_content.replace("<PY-RPL:ACKNOWLEDGEMENTS-BLOCK>", acknowledgements_block)

    # Funding
    funding = content_sections.get("funding", "").strip()
    if funding:
        funding_block = f"""\\begin{{funding}}
{funding}
\\end{{funding}}"""
    else:
        funding_block = ""
    template_content = template_content.replace("<PY-RPL:FUNDING-BLOCK>", funding_block)

    # Competing Interests
    competing_interests = content_sections.get("competing_interests", "").strip()
    if competing_interests:
        competing_interests_block = f"""\\begin{{interests}}
{competing_interests}
\\end{{interests}}"""
    else:
        competing_interests_block = ""
    template_content = template_content.replace("<PY-RPL:COMPETING-INTERESTS-BLOCK>", competing_interests_block)

    template_content = template_content.replace("<PY-RPL:FUNDING>", content_sections.get("funding", ""))
    # Generate manuscript preparation content
    manuscript_prep_content = content_sections.get("manuscript_preparation", "")

    # Add RχIV-Maker acknowledgment if requested
    acknowledge_rxiv = yaml_metadata.get("acknowledge_rxiv_maker", False)
    if acknowledge_rxiv and not manuscript_prep_content.strip():
        manuscript_prep_content = f"This manuscript was prepared using {{\\color{{red}}R}}$\\chi$iv-Maker v{__version__}~\\cite{{saraiva_2025_rxivmaker}}."

    # Add license information if specified
    license_info = yaml_metadata.get("license", "")
    if license_info:
        license_text = f"This work is licensed under {license_info}."
        if manuscript_prep_content.strip():
            manuscript_prep_content += f" {license_text}"
        else:
            manuscript_prep_content = license_text

    # Only include manuscript information block if there's content
    if manuscript_prep_content.strip():
        manuscript_prep_block = f"""\\begin{{manuscriptinfo}}
{manuscript_prep_content}
\\end{{manuscriptinfo}}"""
    else:
        manuscript_prep_block = ""

    template_content = template_content.replace(
        "<PY-RPL:MANUSCRIPT-PREPARATION-BLOCK>",
        manuscript_prep_block,
    )

    return template_content


def parse_supplementary_sections(content, one_per_page=False):
    """Parse supplementary markdown content into separate sections.

    Separates content based on level 2 headers:
    - ## Supplementary Tables
    - ## Supplementary Notes
    - ## Supplementary Figures

    Whatever comes before the first of these headers, for example an introduction or
    a "## Supplementary Methods" section, is the opening.

    Args:
        content: The supplementary Markdown
        one_per_page: Also take "## Supplementary Videos" as a header, and all headers in the
            singular. Otherwise the videos are part of the section above them

    Returns:
        dict: Dictionary with 'opening', 'tables', 'notes', 'figures' and 'videos' keys, plus
        'order', the section keys in the order their headers appear, and 'titles', their
        headers as typed
    """
    sections = {"opening": "", "tables": "", "notes": "", "figures": "", "videos": "", "order": [], "titles": {}}

    # Split content by lines
    lines = content.split("\n")
    current_section = "opening"
    section_content: list[str] = []

    for line in lines:
        stripped = line.strip()
        header = stripped
        if one_per_page and re.fullmatch(r"## Supplementary (Table|Note|Figure|Video)", stripped):
            header += "s"

        # Check for section markers (level 2 headers)
        if header.startswith("## Supplementary Tables"):
            # Save previous section if exists
            if current_section and section_content:
                sections[current_section] += "\n".join([*section_content, ""])
            current_section = "tables"
            if "tables" not in sections["order"]:
                sections["order"].append("tables")
            section_content = []
        elif header.startswith("## Supplementary Notes"):
            # Save previous section if exists
            if current_section and section_content:
                sections[current_section] += "\n".join([*section_content, ""])
            current_section = "notes"
            if "notes" not in sections["order"]:
                sections["order"].append("notes")
            section_content = []
        elif header.startswith("## Supplementary Figures"):
            # Save previous section if exists
            if current_section and section_content:
                sections[current_section] += "\n".join([*section_content, ""])
            current_section = "figures"
            if "figures" not in sections["order"]:
                sections["order"].append("figures")
            section_content = []
        elif one_per_page and header.startswith("## Supplementary Videos"):
            # Save previous section if exists
            if current_section and section_content:
                sections[current_section] += "\n".join([*section_content, ""])
            current_section = "videos"
            if "videos" not in sections["order"]:
                sections["order"].append("videos")
            section_content = []
        else:
            # Add line to current section
            if current_section:
                section_content.append(line)
            continue
        sections["titles"].setdefault(current_section, escape_prose(stripped.removeprefix("## ")))

    # Save the last section
    if current_section and section_content:
        sections[current_section] += "\n".join(section_content)

    return sections
