"""Default configuration values for rxiv-maker.

This module provides sensible defaults for all optional configuration settings,
allowing users to maintain minimal 00_CONFIG.yml files with only essential fields.
"""

from typing import Any, Dict, List

# Default configuration values
DEFAULT_CONFIG: Dict[str, Any] = {
    # Citation configuration
    "citation_style": "numbered",  # or "author-date"
    # Bibliography author name format
    "bibliography_author_format": "lastname_firstname",  # Options: lastname_initials, lastname_firstname, firstname_lastname
    # Figures configuration
    "figures": {
        "directory": "FIGURES",
        "generate": True,
        "formats": ["png", "svg"],
        # Python packages the figure scripts need, e.g. ["seaborn>=0.13"].
        # Also read from a requirements.txt in FIGURES/ or the manuscript root.
        "dependencies": [],
    },
    # Validation configuration
    "validation": {
        "enabled": True,
        "strict": False,
        "skip_doi_check": False,
    },
    # Cache configuration
    "cache": {
        "enabled": True,
        "ttl_hours": 24,
    },
    # Methods section placement
    # Options: "after_intro" (or 1), "after_results" (or 2), "after_discussion" (or 3), "after_bibliography" (or 4)
    "methods_placement": "after_bibliography",
    # Supplement layout
    # Options: "flow", "one_per_page" (each figure and table on its own page, with a contents list)
    "supplement_layout": "flow",
    # Acknowledgment
    "acknowledge_rxiv_maker": True,
}


# Fields of 00_CONFIG.yml that change the output. Anything else is reported to the user.
KNOWN_FIELDS = {
    "abstract",
    "acknowledge_rxiv_maker",
    "affiliations",
    "authors",
    "bibliography",
    "bibliography_author_format",
    "citation_style",
    "date",
    "docx",
    "enable_doi_validation",
    "enable_inline_doi_resolution",
    "figures",
    "keywords",
    "license",
    "methods_placement",
    "status",
    "supplement_layout",
    "title",
    "use_line_numbers",
}
KNOWN_SUBFIELDS = {
    "docx": {"hide_si", "figures_at_end", "hide_highlighting", "hide_comments", "tables_as_images"},
    "figures": {"dependencies"},
}
FIELD_HINTS = {
    "draft_watermark": 'use status: "draft"',
    "lead_author": "put lead_author under title",
    "line_numbers": "use use_line_numbers",
    "short_title": "put short under title",
}


def find_ignored_fields(user_config: Any) -> List[str]:
    """List the fields of a configuration, as the user wrote it, that have no effect."""
    if not isinstance(user_config, dict):
        return []
    ignored = []
    for key, value in user_config.items():
        if key not in KNOWN_FIELDS:
            ignored.append(f"{key} ({FIELD_HINTS[key]})" if key in FIELD_HINTS else str(key))
        elif key in KNOWN_SUBFIELDS and isinstance(value, dict):
            ignored.extend(f"{key}.{sub}" for sub in value if sub not in KNOWN_SUBFIELDS[key])
    return ignored


def accept_field_variants(config: Dict[str, Any]) -> Dict[str, Any]:
    """Fill in author and affiliation fields written under the names of older documentation.

    ``affiliation`` becomes ``affiliations``, ``corresponding`` becomes
    ``corresponding_author``, and ``id``/``name`` of an affiliation become
    ``shortname``/``full_name``. A field that already has its current name wins.
    """
    config = dict(config)

    affiliations = config.get("affiliations")
    shortnames: Dict[str, Any] = {}
    if isinstance(affiliations, list):
        affiliations = [dict(a) if isinstance(a, dict) else a for a in affiliations]
        for affiliation in affiliations:
            if isinstance(affiliation, dict):
                for old, new in (("id", "shortname"), ("name", "full_name")):
                    if old in affiliation:
                        affiliation.setdefault(new, affiliation[old])
                if "shortname" in affiliation:
                    shortnames[str(affiliation["shortname"])] = affiliation["shortname"]
        config["affiliations"] = affiliations

    if isinstance(config.get("authors"), list):
        authors = []
        for author in config["authors"]:
            if isinstance(author, dict):
                author = dict(author)
                if "corresponding" in author:
                    author.setdefault("corresponding_author", author["corresponding"])
                value = author["affiliations"] if "affiliations" in author else author.get("affiliation")
                if value is not None and not isinstance(value, list):
                    # "1,2" names two affiliations; "Department of Biology, Lisbon" is one
                    parts = [part.strip() for part in str(value).split(",")]
                    value = parts if all(part in shortnames for part in parts) else [value]
                if value:
                    author["affiliations"] = [shortnames.get(str(v), v) for v in value]
            authors.append(author)
        config["authors"] = authors

    return config


def get_config_with_defaults(user_config: Dict[str, Any]) -> Dict[str, Any]:
    """Merge user configuration with default values.

    Args:
        user_config: User-provided configuration dictionary

    Returns:
        Complete configuration with defaults applied for missing fields

    Example:
        >>> user_cfg = {"title": "My Paper", "authors": [...]}
        >>> full_cfg = get_config_with_defaults(user_cfg)
        >>> full_cfg["citation_style"]  # Returns "numbered" (default)
        'numbered'
        >>> full_cfg["cache"]["enabled"]  # Returns True (default)
        True
    """
    import copy

    user_config = accept_field_variants(user_config)

    # Start with a deep copy of defaults
    config = copy.deepcopy(DEFAULT_CONFIG)

    # Deep merge user config - user values override defaults
    for key, value in user_config.items():
        if isinstance(value, dict) and key in config and isinstance(config[key], dict):
            # For nested dictionaries, merge individual keys
            config[key].update(value)
        else:
            # For simple values, override directly
            config[key] = value

    return config


def get_default_value(key: str) -> Any:
    """Get a specific default configuration value.

    Args:
        key: Configuration key (supports dot notation for nested keys)

    Returns:
        Default value for the specified key, or None if not found

    Example:
        >>> get_default_value("citation_style")
        'numbered'
        >>> get_default_value("figures.directory")
        'FIGURES'
    """
    if "." in key:
        # Handle nested keys with dot notation
        parts = key.split(".")
        value = DEFAULT_CONFIG
        for part in parts:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                return None
        return value
    else:
        return DEFAULT_CONFIG.get(key)
