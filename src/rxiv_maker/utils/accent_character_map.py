r"""LaTeX accent character to Unicode conversion map.

This module provides centralized mapping of LaTeX accent commands to their
Unicode equivalents. Used by both DOCX export and LaTeX processing to ensure
consistent character handling across formats.

Examples:
    >>> clean_latex_accents("\\'e")
    'é'
    >>> clean_latex_accents("Calf{\\'e}")
    'Café'
"""

import re
import unicodedata
from typing import Dict

# LaTeX accent command -> Unicode combining mark. Used by the general
# `\X{letter}` pass below, which covers arbitrary letter/accent pairs that the
# literal ACCENT_MAP cannot enumerate (e.g. \'{c} -> ć, \"{a} -> ä).
COMBINING_MARKS: Dict[str, str] = {
    "'": "\u0301",  # acute
    "`": "\u0300",  # grave
    "^": "\u0302",  # circumflex
    '"': "\u0308",  # diaeresis
    "~": "\u0303",  # tilde
    "=": "\u0304",  # macron
    ".": "\u0307",  # dot above
    "u": "\u0306",  # breve
    "v": "\u030c",  # caron
    "H": "\u030b",  # double acute
    "c": "\u0327",  # cedilla
    "k": "\u0328",  # ogonek
    "r": "\u030a",  # ring above
}

# Matches \'{c}, \"{a} and \v{s}, the same without braces (\'c, \"a, \v s), and each of
# these wrapped in braces: {\'{c}}, {\"a}, {\v s}.
_ACCENT = re.compile(
    r"(\{)?\\(?:([\'`^\"~=.])|([uvHckr])(?:\s+|(?=\{)))"  # accent
    r"(?:\{(\\i|\\j|[A-Za-z])\}|(\\[ij](?![A-Za-z])|[A-Za-z]))(?(1)\})"  # letter
)

# LaTeX accent commands to Unicode character mapping
# Handles both with and without backslashes (BibTeX parser may strip them)
# Also handles variant forms where backslash is replaced with the literal character
ACCENT_MAP: Dict[str, str] = {
    # Acute accents (é, á, í, ó, ú) - use non-raw strings for single backslash
    "\\'e": "é",
    "{\\'e}": "é",
    "{'e}": "é",
    "{'é}": "é",
    "\\'a": "á",
    "{\\'a}": "á",
    "{'a}": "á",
    "{'á}": "á",
    "\\'i": "í",
    "{\\'i}": "í",
    "{'i}": "í",
    "{'í}": "í",
    "'{\\i}": "í",  # Acute on dotless i
    "\\'o": "ó",
    "{\\'o}": "ó",
    "{'o}": "ó",
    "{'ó}": "ó",
    "'{o}": "ó",  # Acute o (variant without backslash)
    "\\'u": "ú",
    "{\\'u}": "ú",
    "{'u}": "ú",
    "{'ú}": "ú",
    # Uppercase acute accents
    "\\'E": "É",
    "{\\'E}": "É",
    "{'E}": "É",
    "\\'A": "Á",
    "{\\'A}": "Á",
    "{'A}": "Á",
    "\\'I": "Í",
    "{\\'I}": "Í",
    "{'I}": "Í",
    "'{\\I}": "Í",  # Acute on uppercase dotless I
    "\\'O": "Ó",
    "{\\'O}": "Ó",
    "{'O}": "Ó",
    "'{O}": "Ó",
    "\\'U": "Ú",
    "{\\'U}": "Ú",
    "{'U}": "Ú",
    # Umlaut/diaeresis (ë, ä, ï, ö, ü)
    '\\"e': "ë",
    '{\\"e}': "ë",
    '{"e}': "ë",
    '{"ë}': "ë",
    '\\"a': "ä",
    '{\\"a}': "ä",
    '{"a}': "ä",
    '{"ä}': "ä",
    '\\"i': "ï",
    '{\\"i}': "ï",
    '{"i}': "ï",
    '{"ï}': "ï",
    '\\"o': "ö",
    '{\\"o}': "ö",
    '{"o}': "ö",
    '{"ö}': "ö",
    '\\"u': "ü",
    '{\\"u}': "ü",
    '{"u}': "ü",
    '{"ü}': "ü",
    # Grave accents (è, à)
    "\\`e": "è",
    "{\\`e}": "è",
    "{`e}": "è",
    "{`è}": "è",
    "\\`a": "à",
    "{\\`a}": "à",
    "{`a}": "à",
    "{`à}": "à",
    # Circumflex (ê, â)
    "\\^e": "ê",
    "{\\^e}": "ê",
    "{^e}": "ê",
    "{^ê}": "ê",
    "\\^a": "â",
    "{\\^a}": "â",
    "{^a}": "â",
    "{^â}": "â",
    # Tilde (ñ, ã, õ)
    "\\~n": "ñ",
    "{\\~n}": "ñ",
    "{~n}": "ñ",
    "{~ñ}": "ñ",
    "~{n}": "ñ",
    "\\~a": "ã",
    "{\\~a}": "ã",
    "{~a}": "ã",
    "~{a}": "ã",  # Tilde on a (variant)
    "{~ã}": "ã",
    "\\~o": "õ",
    "{\\~o}": "õ",
    "{~o}": "õ",
    "~{o}": "õ",  # Tilde on o (variant)
    "{~õ}": "õ",
    # Uppercase tilde
    "\\~N": "Ñ",
    "{\\~N}": "Ñ",
    "~{N}": "Ñ",
    "\\~A": "Ã",
    "{\\~A}": "Ã",
    "~{A}": "Ã",
    "\\~O": "Õ",
    "{\\~O}": "Õ",
    "~{O}": "Õ",
    # Cedilla (ç)
    "\\c{c}": "ç",
    "{\\c{c}}": "ç",
    "{\\c{ç}}": "ç",
    # Letters of their own (ø, ß, ł, å, æ, œ)
    "{\\o}": "ø",
    "{\\O}": "Ø",
    "{\\ss}": "ß",
    "{\\l}": "ł",
    "{\\L}": "Ł",
    "{\\aa}": "å",
    "{\\AA}": "Å",
    "{\\ae}": "æ",
    "{\\AE}": "Æ",
    "{\\oe}": "œ",
    "{\\OE}": "Œ",
}


def clean_latex_accents(text: str) -> str:
    r"""Convert LaTeX accent commands to Unicode characters.

    Args:
        text: Text containing LaTeX accent commands

    Returns:
        Text with accent commands converted to Unicode

    Examples:
        >>> clean_latex_accents("Calf{\\'e}")
        'Café'
        >>> clean_latex_accents("Se\\~nor")
        'Señor'
        >>> clean_latex_accents("Popovi\\'{c}")
        'Popović'
    """
    for latex_cmd, unicode_char in ACCENT_MAP.items():
        text = text.replace(latex_cmd, unicode_char)
    return _apply_general_accents(text)


def _apply_general_accents(text: str) -> str:
    r"""Convert the general accent forms ``\X{letter}`` and ``\X letter`` to composed Unicode.

    The literal ACCENT_MAP cannot enumerate every accent/letter pair. Compose the
    letter with the matching combining mark and normalise, so ``\'{c}`` becomes ``ć``
    and ``{\v C}`` becomes ``Č``.
    """

    def replace(match: re.Match) -> str:
        _, sign, name, braced_letter, plain_letter = match.groups()
        accent, letter = sign or name, braced_letter or plain_letter
        # Dotless i/j take the accent on the plain letter.
        letter = {"\\i": "i", "\\j": "j"}.get(letter, letter)
        mark = COMBINING_MARKS.get(accent)
        if mark is None:
            return match.group(0)
        composed = unicodedata.normalize("NFC", letter + mark)
        if plain_letter and len(composed) > 1:
            return match.group(0)  # No such letter: an escaped quotation mark, as in \"Kites\"
        return composed

    return _ACCENT.sub(replace, text)
