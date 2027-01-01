"""Field names of 00_CONFIG.yml: older names that still work, and settings without effect."""

import yaml

from rxiv_maker.config.defaults import accept_field_variants, find_ignored_fields
from rxiv_maker.core.managers.config_manager import ConfigManager
from rxiv_maker.processors.author_processor import generate_authors_and_affiliations, generate_corresponding_authors
from rxiv_maker.processors.yaml_processor import extract_yaml_metadata
from rxiv_maker.templates.registry import TemplateFile, get_template_registry
from rxiv_maker.validators.syntax_validator import SyntaxValidator

OLD_NAMES = """
title: "Kites"
authors:
  - name: "Alice Smith"
    affiliation: "1"
    email: "alice@example.com"
    corresponding: true
  - name: "Bob Jones"
    affiliation: "1, 2"
affiliations:
  - id: 1
    name: "Institute of Strings"
  - id: "2"
    name: "Department of Kites, Lisbon"
two_column: false
"""


def write_manuscript(path, config):
    (path / "00_CONFIG.yml").write_text(config, encoding="utf-8")
    main = path / "01_MAIN.md"
    main.write_text("## Abstract\n\nKites fly.\n", encoding="utf-8")
    return main


def test_old_names_reach_the_pdf(tmp_path):
    metadata = extract_yaml_metadata(str(write_manuscript(tmp_path, OLD_NAMES)))

    tex = generate_authors_and_affiliations(metadata)
    assert "\\affil[1]{Institute of Strings}" in tex
    assert "\\affil[2]{Department of Kites, Lisbon}" in tex
    assert "\\author[1,2]{Bob Jones}" in tex
    assert r"alice\at example.com" in generate_corresponding_authors(metadata)


def test_old_names_reach_the_biorxiv_export(tmp_path):
    write_manuscript(tmp_path, OLD_NAMES)

    config = ConfigManager(tmp_path).load_config(tmp_path / "00_CONFIG.yml")
    assert config["authors"][0]["affiliations"] == [1]
    assert config["authors"][0]["corresponding_author"] is True
    assert config["affiliations"][0]["full_name"] == "Institute of Strings"


def test_affiliation_with_a_comma_stays_whole():
    config = accept_field_variants({"authors": [{"name": "A", "affiliation": "Department of Kites, Lisbon"}]})
    assert config["authors"][0]["affiliations"] == ["Department of Kites, Lisbon"]


def test_current_names_win_and_the_input_is_not_changed():
    author = {
        "name": "A",
        "affiliations": ["X"],
        "affiliation": "Y",
        "corresponding_author": False,
        "corresponding": True,
    }
    user_config = {"authors": [author, "Plain Name"], "affiliations": [{"shortname": "X", "full_name": "Ex"}]}
    before = yaml.safe_dump(user_config)

    config = accept_field_variants(user_config)
    assert config["authors"][0]["affiliations"] == ["X"]
    assert config["authors"][0]["corresponding_author"] is False
    assert config["authors"][1] == "Plain Name"

    emptied = accept_field_variants({"authors": [{"name": "A", "affiliations": [], "affiliation": "Y"}]})
    assert emptied["authors"][0]["affiliations"] == []
    assert yaml.safe_dump(user_config) == before


def test_ignored_fields_are_named_with_a_hint():
    config = {
        "title": "T",
        "two_column": False,
        "line_numbers": True,
        "figures": {"generate": False, "dependencies": []},
    }
    assert find_ignored_fields(config) == ["two_column", "line_numbers (use use_line_numbers)", "figures.generate"]
    assert find_ignored_fields(None) == []


def test_validation_warns_about_ignored_fields(tmp_path):
    write_manuscript(tmp_path, OLD_NAMES)
    messages = [e.message for e in SyntaxValidator(str(tmp_path)).validate().errors]
    assert any("two_column" in message for message in messages)


def test_init_template_has_an_affiliation_and_no_ignored_field():
    template = get_template_registry().get_template(
        "default",
        TemplateFile.CONFIG,
        title="T",
        author_name="A",
        author_email="a@example.com",
        author_orcid="0000-0000-0000-0000",
        author_affiliation="Institute of Strings",
    )
    config = yaml.safe_load(template)
    assert "\\affil[1]{Institute of Strings}" in generate_authors_and_affiliations(config)
    assert find_ignored_fields(config) == []

    # the settings in comments work too
    commented = template.split("Uncomment below")[1].split("\n", 1)[1]
    options = yaml.safe_load("\n".join(line[2:] for line in commented.splitlines()))
    assert find_ignored_fields(options) == []
