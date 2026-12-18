"""CLI input handling: bad input is a plain-English error and exit
code 2, never a traceback. The health checks themselves are covered
in test_checks.py."""

from osdoctor.cli import main

HEALTHY_NODES = """\
apiVersion: v1
kind: List
items:
  - metadata:
      name: worker-0
    status:
      conditions:
        - type: Ready
          status: "True"
"""


def test_missing_file_is_plain_english_error(tmp_path, capsys):
    missing = tmp_path / "nodes.yaml"
    assert main(["--nodes", str(missing)]) == 2
    err = capsys.readouterr().err
    assert "--nodes" in err
    assert "does not exist" in err
    assert "oc get nodes -o yaml" in err
    assert "Traceback" not in err


def test_malformed_yaml_names_file_and_line(tmp_path, capsys):
    bad = tmp_path / "pods.yaml"
    bad.write_text("items: [unclosed\n  - metadata: {\n", encoding="utf-8")
    assert main(["--pods", str(bad)]) == 2
    err = capsys.readouterr().err
    assert "--pods" in err
    assert "not valid YAML" in err
    assert "line" in err
    assert "Traceback" not in err


def test_multi_document_yaml_asks_for_one_kind_per_file(tmp_path, capsys):
    multi = tmp_path / "mixed.yaml"
    multi.write_text("kind: List\nitems: []\n---\nkind: List\nitems: []\n",
                     encoding="utf-8")
    assert main(["--nodes", str(multi)]) == 2
    err = capsys.readouterr().err
    assert "more than one YAML document" in err
    assert "Traceback" not in err


def test_empty_file_is_an_error_not_a_clean_report(tmp_path, capsys):
    empty = tmp_path / "nodes.yaml"
    empty.write_text("", encoding="utf-8")
    assert main(["--nodes", str(empty)]) == 2
    assert "is empty" in capsys.readouterr().err


def test_plain_table_output_is_rejected_with_hint(tmp_path, capsys):
    # What `oc get nodes` without `-o yaml` produces: parses as a
    # plain string, not a mapping.
    table = tmp_path / "nodes.txt"
    table.write_text("NAME       STATUS   ROLES\nworker-0   Ready    worker\n",
                     encoding="utf-8")
    assert main(["--nodes", str(table)]) == 2
    err = capsys.readouterr().err
    assert "does not look like" in err
    assert "-o yaml" in err


def test_top_level_list_is_rejected(tmp_path, capsys):
    listing = tmp_path / "nodes.yaml"
    listing.write_text("- worker-0\n- worker-1\n", encoding="utf-8")
    assert main(["--nodes", str(listing)]) == 2
    assert "got a list" in capsys.readouterr().err


def test_directory_instead_of_file_is_an_error(tmp_path, capsys):
    assert main(["--nodes", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "could not read --nodes" in err
    assert "Traceback" not in err


def test_valid_file_still_checks_and_exits_zero(tmp_path, capsys):
    nodes = tmp_path / "nodes.yaml"
    nodes.write_text(HEALTHY_NODES, encoding="utf-8")
    assert main(["--nodes", str(nodes)]) == 0
    out = capsys.readouterr().out
    assert "[OK] (nodes)" in out
    assert "Summary: 1 OK" in out
