"""The before-and-after check names every kind of difference, and never passes on a missing one."""

from __future__ import annotations

import copy
import subprocess

import pytest
import yaml

from build import check_outputs as C


def _built() -> dict:
    """A build small enough to read, with one product in each surface."""
    return {
        "format": C.FORMAT,
        "file": {
            "n_total": 2,
            "order": ["deployment"],
            "organizations": {"acme": {"homepage": "https://acme.example"}, "other": {}},
            "categories": {"deployment": {"label": "Deployment", "products": [
                {"slug": "one", "adoption": {"level": 3, "sources": [{"url": "a"}, {"url": "b"}]}},
                {"slug": "two", "adoption": {"level": 4, "sources": []}},
            ]}},
        },
        "contract": {"schema_version": 7, "enums": {"alias_kind": ["product", "organization"]},
                     "publish_runs columns": [["run_id", "TEXT"], ["version", "TEXT"]]},
        "tables": {
            C.WEBSITE_DB: {
                "products": {"columns": [["id", "BIGINT"], ["slug", "VARCHAR"]], "constraints": [],
                             "rows": [["11", "one"], ["22", "two"]]},
                "categories": {"columns": [["id", "BIGINT"], ["slug", "VARCHAR"]],
                               "constraints": [], "rows": [["33", "deployment"]]},
                "adoption": {"columns": [["product_id", "BIGINT"], ["level", "INTEGER"],
                                         ["notes", "TEXT"]],
                             "constraints": [], "rows": [["11", "3", "n"], ["22", "4", "m"]]},
            },
            C.HUGGING_FACE: {
                "products": {"columns": [["slug", "string"], ["mature", "bool"]],
                             "rows": [["one", True], ["two", None]]},
            },
            C.ARTIO: {
                "product_categories": {"columns": [["product_slug", ""], ["category_slug", ""]],
                                       "rows": [["one", "deployment"], ["two", "deployment"]]},
            },
        },
    }


def _found(change) -> list[tuple[str, str, str, str, str]]:
    before, after = _built(), _built()
    change(after)
    return [(d.surface, d.field, d.record, d.before, d.after) for d in C.compare(before, after)]


def test_a_build_compared_with_itself_is_identical():
    assert _found(lambda built: None) == []


def test_a_changed_value_in_the_website_file_names_the_field_and_the_product():
    def change(built):
        built["file"]["categories"]["deployment"]["products"][0]["adoption"]["level"] = 5

    assert _found(change) == [
        (C.WEBSITE_FILE, "categories[].products[].adoption.level", "deployment one", "3", "5")]


def test_a_changed_organization_field_is_named_without_its_slug():
    def change(built):
        built["file"]["organizations"]["acme"]["homepage"] = "https://new.example"

    assert _found(change) == [(C.WEBSITE_FILE, "organizations[].homepage", "acme",
                               "https://acme.example", "https://new.example")]


def test_a_changed_database_value_names_the_product_and_not_its_numeric_id():
    def change(built):
        built["tables"][C.WEBSITE_DB]["adoption"]["rows"][0][1] = "5"

    assert _found(change) == [(C.WEBSITE_DB, "adoption.level", "one", "3", "5")]


def test_a_product_that_moves_category_is_a_change_of_category_and_not_two_rows():
    def change(built):
        built["tables"][C.ARTIO]["product_categories"]["rows"][0][1] = "storage"

    assert _found(change) == [
        (C.ARTIO, "product_categories.category_slug", "one", "deployment", "storage")]


@pytest.mark.parametrize("value", [1, 1.0, "true", None])
def test_a_value_of_another_type_is_a_difference(value):
    def change(built):
        built["tables"][C.HUGGING_FACE]["products"]["rows"][0][1] = value

    assert [f[:3] for f in _found(change)] == [(C.HUGGING_FACE, "products.mature", "one")]


def test_a_removed_row_is_a_difference():
    def change(built):
        del built["tables"][C.WEBSITE_DB]["adoption"]["rows"][1]

    assert [f[:3] for f in _found(change)] == [(C.WEBSITE_DB, "adoption (row)", "two")]


def test_a_repeated_row_is_a_difference():
    def change(built):
        rows = built["tables"][C.ARTIO]["product_categories"]["rows"]
        rows.append(list(rows[0]))

    assert [f[:3] for f in _found(change)] == [(C.ARTIO, "product_categories (row)", "one")]


def test_a_missing_table_is_a_difference():
    def change(built):
        del built["tables"][C.ARTIO]["product_categories"]

    assert [f[1] for f in _found(change)] == ["product_categories (table)"]


def test_a_missing_surface_is_a_difference():
    def change(built):
        del built["tables"][C.HUGGING_FACE]

    assert [f[:2] for f in _found(change)] == [(C.HUGGING_FACE, "products (table)")]


def test_a_changed_column_type_is_a_difference():
    def change(built):
        built["tables"][C.WEBSITE_DB]["adoption"]["columns"][1][1] = "BIGINT"

    assert _found(change) == [(C.WEBSITE_DB, "adoption.level", "column", "INTEGER", "BIGINT")]


def test_a_dropped_column_is_reported_once_and_not_on_every_row():
    def change(built):
        table = built["tables"][C.WEBSITE_DB]["adoption"]
        table["columns"].pop()
        table["rows"] = [row[:-1] for row in table["rows"]]

    assert [f[:3] for f in _found(change)] == [(C.WEBSITE_DB, "adoption.notes", "column")]


def test_a_changed_constraint_is_a_difference():
    def change(built):
        built["tables"][C.WEBSITE_DB]["adoption"]["constraints"] = ["PRIMARY KEY (product_id)"]

    assert [f[1] for f in _found(change)] == ["adoption (constraints)"]


def test_a_changed_enum_value_is_a_difference():
    def change(built):
        built["contract"]["enums"]["alias_kind"].append("category")

    assert [f[:2] for f in _found(change)] == [(C.WEBSITE_DB, "enums.alias_kind")]


def test_reordered_enum_values_are_a_difference():
    def change(built):
        built["contract"]["enums"]["alias_kind"].reverse()

    assert {f[:2] for f in _found(change)} == {(C.WEBSITE_DB, "enums.alias_kind[]")}


def test_a_changed_schema_version_is_a_difference():
    def change(built):
        built["contract"]["schema_version"] = 99

    assert _found(change) == [(C.WEBSITE_DB, "schema_version", "", "7", "99")]


def test_a_dropped_column_of_the_publish_record_is_a_difference():
    def change(built):
        built["contract"]["publish_runs columns"].pop()

    assert [f[:2] for f in _found(change)] == [(C.WEBSITE_DB, "publish_runs columns")]


def test_an_identity_column_is_compared_by_name_and_not_by_value(tmp_path):
    def table(text):
        path = tmp_path / "axis_results.csv"
        path.write_text(text)
        return C.read_csv(path)

    one = table("source_git_sha,product_slug\naaa,one\n")
    other_commit = table("source_git_sha,product_slug\nbbb,one\n")
    dropped = table("product_slug\none\n")
    assert C.compare_table(C.ARTIO, "axis_results", one, other_commit, {}) == []
    found = C.compare_table(C.ARTIO, "axis_results", one, dropped, {})
    assert [(d.field, d.record) for d in found] == [("axis_results.source_git_sha", "column")]


def test_reordered_rows_and_products_are_differences():
    def change(built):
        built["file"]["categories"]["deployment"]["products"].reverse()
        built["tables"][C.HUGGING_FACE]["products"]["rows"].reverse()

    assert [f[:2] for f in _found(change)] == [
        (C.WEBSITE_FILE, "categories[].products (order)"),
        (C.HUGGING_FACE, "products (order of rows)")]


def test_the_order_of_warehouse_rows_is_not_a_difference():
    def change(built):
        built["tables"][C.ARTIO]["product_categories"]["rows"].reverse()

    assert _found(change) == []


def test_reordered_keys_are_a_difference():
    def change(built):
        orgs = built["file"]["organizations"]
        orgs["acme"] = orgs.pop("acme")

    assert [f[1] for f in _found(change)] == ["organizations (order of keys)"]


def test_the_report_shows_where_two_long_values_part():
    before, after = C.clip("a" * 500 + "old", "a" * 500 + "new")
    assert before.endswith("old") and after.endswith("new")
    assert len(before) < 150


def test_a_saved_build_reads_back_the_same_and_saves_to_the_same_bytes(tmp_path):
    first, second = tmp_path / "a.json.gz", tmp_path / "b.json.gz"
    C.save(_built(), first)
    C.save(_built(), second)
    assert C.compare(C.load(first), _built()) == []
    assert first.read_bytes() == second.read_bytes()


def test_a_side_that_cannot_be_read_exits_2_and_not_as_identical_or_different(tmp_path, capsys):
    good, bad = tmp_path / "good.json.gz", tmp_path / "bad.json.gz"
    C.save(_built(), good)
    C.save({**_built(), "format": 0}, bad)
    for broken in (str(bad), str(tmp_path / "missing.json.gz"), "no-such-ref"):
        assert C.main([str(good), broken]) == 2
    assert "no-such-ref" in capsys.readouterr().err


def test_exit_status_says_whether_the_builds_differ(tmp_path, capsys):
    old, new = tmp_path / "old.json.gz", tmp_path / "new.json.gz"
    changed = copy.deepcopy(_built())
    changed["tables"][C.WEBSITE_DB]["adoption"]["rows"][0][1] = "5"
    C.save(_built(), old)
    C.save(changed, new)
    assert C.main([str(old), str(old)]) == 0
    assert C.main([str(old), str(new)]) == 1
    assert "adoption.level: 1 difference" in capsys.readouterr().out


def test_the_real_build_covers_every_table_the_repo_publishes():
    """The table lists come from the publishers and the asset inventory, so a table added to
    either is compared or this fails."""
    from build.neon_schema import ENUMS, SCHEMA_VERSION, SITE_TABLES
    from build.publish_registry import TABLES as REGISTRY_TABLES

    built = C.build_checkout()
    assets = yaml.safe_load((C.ROOT / "warehouse" / "assets.yaml").read_text())["assets"]
    governed = {a["table"].rsplit(".", 1)[1] for a in assets if a["role"] == "governed-output"}
    assert set(built["tables"][C.WEBSITE_DB]) == set(SITE_TABLES)
    assert set(built["tables"][C.ARTIO]) == governed
    assert set(REGISTRY_TABLES) <= governed
    assert set(built["contract"]["enums"]) == set(ENUMS)
    assert built["contract"]["schema_version"] == SCHEMA_VERSION
    status = subprocess.run(["git", "status", "--porcelain", "build/notebook_data.json"],
                            cwd=C.ROOT, capture_output=True, text=True, check=True).stdout
    assert status == "", "building for a comparison must not rewrite the published file"
