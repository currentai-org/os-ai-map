"""Converting between sources/ and data/ loses nothing, and stops when something has no place.

The first group checks the converter against the repository's files without using its own
comparison: `build.check_outputs` can't see a field that nothing publishes, such as the `comments`
of an organization, so these tests read the files themselves.
"""
from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest
import yaml

from build import convert_layout, data_format
from build.convert_layout import DIRECTORIES, CannotConvert

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures" / "data_format"
ARTIFACT_FIELDS = {source["artifact_kind"]: entry["artifact_type"]
                   for entry in yaml.safe_load((ROOT / "data/artifact_types.yaml").read_text())["types"]
                   for source in entry["sources"] if "artifact_kind" in source}


@pytest.fixture(scope="module")
def context():
    return data_format.load(ROOT)[0]


@pytest.fixture(scope="module")
def converted(context):
    """The repository's files, the same in data/, and those converted back."""
    before = convert_layout.read_sources(ROOT)
    data, _ = convert_layout.to_data(before, context)
    after, left_out, _ = convert_layout.to_sources(data, context)
    assert left_out == []
    return before, data, after


def parse(text: str) -> dict:
    return yaml.load(text, Loader=yaml.CSafeLoader)


# --- nothing in the repository's files is lost ------------------------------------------------


def test_every_record_comes_back_with_the_same_content(converted):
    before, _, after = converted
    for directory in DIRECTORIES:
        assert before[directory].keys() == after[directory].keys()
        for slug, text in before[directory].items():
            old, new = parse(text), parse(after[directory][slug])
            if directory == "organizations":  # the order of this list carries no meaning
                old["products"], new["products"] = sorted(old["products"]), sorted(new["products"])
            assert json.dumps(old, sort_keys=True) == json.dumps(new, sort_keys=True), slug


def test_every_line_that_is_not_a_reshaped_field_is_in_data_word_for_word(converted):
    """This covers what parsing can't see: YAML comments, line breaks and quoting."""
    before, data, _ = converted
    reshaped = {"products", "steward", *ARTIFACT_FIELDS}
    for directory in DIRECTORIES:
        for slug, text in before[directory].items():
            kept, field = [], None
            for line in text.splitlines():
                if line[:1] not in ("", " ", "-", "#"):
                    field = line.split(":")[0]
                if field not in reshaped or line.startswith("#"):
                    kept.append(line)
            missing = Counter(filter(str.strip, kept)) - Counter(data[directory][slug].splitlines())
            assert not missing, f"{directory}/{slug}: {list(missing)[:3]}"


def test_every_reshaped_field_is_in_data(converted):
    before, data, _ = converted
    products = {slug: parse(text) for slug, text in data["products"].items()}
    for slug, text in before["products"].items():
        old, new = parse(text), products[slug]
        assert (Counter((ARTIFACT_FIELDS[k], json.dumps(e, sort_keys=True))
                        for k in ARTIFACT_FIELDS for e in old.get(k, []))
                == Counter((a["type"], json.dumps({k: v for k, v in a.items() if k != "type"},
                                                  sort_keys=True))
                           for a in new.get("artifacts", []))), slug
        assert [o["name"] for o in new["organizations"] if o["role"] == "steward"] == (
            [old["steward"]] if "steward" in old else []), slug
    for slug, text in before["organizations"].items():
        for product in parse(text)["products"]:
            assert {"name": slug, "role": "owner"} in products[product]["organizations"]
    for slug, text in before["categories"].items():
        roster = parse(text)["products"]
        assert all(products[p]["category"] == slug for p in roster)
        assert sorted(roster, key=lambda p: products[p]["display_order"]) == roster


# --- a field or a comment with no place stops the run -----------------------------------------


@pytest.fixture
def small(context):
    """One category with three products and two organizations, using every reshaped field."""
    tree = {
        "products": {
            "beta": "name: beta\ndisplay_name: Beta\ntype: software\nsteward: other\n"
                    "description: 'Quoted: text'\n"
                    "github:\n- url: https://github.com/x/beta\n"
                    "pypi:\n- url: https://pypi.org/project/beta\n"
                    "  not_primary_channel: A helper that ships beside the product.\n"
                    "comments: A note.\n",
            "alpha": "name: alpha\ndisplay_name: Alpha\ntype: software\n",
            "gamma": "name: gamma\ndisplay_name: Gamma\ntype: software\n",
        },
        "organizations": {
            "acme": "name: acme\ndisplay_name: Acme\nproducts:\n- alpha\n- beta\n- gamma\n"
                    "comments: Kept.\n",
            "other": "name: other\ndisplay_name: Other\nproducts: []\n",
        },
        "categories": {
            "tools": "name: tools\ndisplay_name: Tools\nproducts:\n- beta\n- gamma\n- alpha\n"
                     "\n# Why the weights are even.\nweights:\n  adopt: 0.5\n  cap: 0.5\n",
        },
    }
    return tree, context | {"scored": {"alpha", "beta", "gamma"}}


def problems(run, *args) -> str:
    with pytest.raises(CannotConvert) as stopped:
        run(*args)
    return "\n".join(stopped.value.problems)


def test_small_tree_round_trips(small):
    tree, context = small
    data, _ = convert_layout.to_data(tree, context)
    assert "# Why the weights are even.\nweights:" in data["categories"]["tools"]
    back, left_out, _ = convert_layout.to_sources(data, context)
    assert left_out == []
    assert back["products"] == tree["products"]
    assert back["organizations"] == tree["organizations"]
    assert parse(back["categories"]["tools"]) == parse(tree["categories"]["tools"])


@pytest.mark.parametrize("directory, slug, old, new, named", [
    ("products", "beta", "comments: A", "surprise: A", "surprise"),
    ("products", "beta", "  not_primary_channel:", "  surprise:", "surprise"),
    ("products", "beta", "- url: https://github.com/x/beta", "- url: https://github.com/x/beta # why",
     "# why"),
    ("products", "beta", "comments: A", "description: A", "given twice"),
    ("products", "beta", "comments: A", "npm:\ncomments: A", "`npm` isn't a list"),
    ("products", "beta", "comments: A", "npm: [beta]\ncomments: A", "`npm` isn't a list"),
    ("organizations", "other", "products: []", "products: [{a: b}]", "isn't a list of slugs"),
    ("products", "beta", "https://github.com/x/beta", "https://pypi.org/project/b", "package"),
    ("products", "beta", "channel: A helper that", "channel: > # why\n    A helper that", "# why"),
    ("organizations", "acme", "comments: Kept", "comments: A\ncomments: Kept", "given twice"),
    ("organizations", "other", "products: []\n", "", "no list of products"),
    ("organizations", "acme", "comments: Kept", "surprise: Kept", "surprise"),
    ("organizations", "acme", "- alpha\n", "- alpha # first\n", "# first"),
    ("organizations", "acme", "- alpha\n", "", "0 organization lists"),
    ("organizations", "other", "products: []", "products: [alpha]", "2 organization lists"),
    ("categories", "tools", "- alpha\n", "- alpha\n- alpha\n", "2 category lists"),
    ("categories", "tools", "- alpha\n", "- alpha\n- lost\n", "'lost'"),
    ("categories", "tools", "weights:", "surprise: 1\nweights:", "surprise"),
])
def test_what_has_no_place_in_data_stops_the_run(small, directory, slug, old, new, named):
    tree, context = small
    assert old in tree[directory][slug]
    tree[directory][slug] = tree[directory][slug].replace(old, new)
    assert named in problems(convert_layout.to_data, tree, context)


def test_every_field_the_older_schemas_allow_has_a_place():
    """Checked against the schemas, so a new optional field no record uses yet is caught too."""
    for directory, name in list(data_format.RECORDS.items())[:3]:
        old, new = (set(json.loads((ROOT / "docs/schemas" / folder / f"{name}.schema.json")
                                   .read_text())["properties"]) for folder in ("", "data"))
        assert old - new <= {"products", "steward", *ARTIFACT_FIELDS}, directory


# --- what sources/ can't hold -----------------------------------------------------------------


def example_tree() -> tuple[dict, dict]:
    return convert_layout.read_data(EXAMPLES), data_format.load(EXAMPLES)[0]


def test_what_the_older_layout_never_had_is_left_out_by_name():
    back, left_out, _ = convert_layout.to_sources(*example_tree())
    relay = parse(back["products"]["relay-server"])
    assert relay["steward"] == "commons-foundation"
    assert relay["npm"][0]["not_primary_channel"].startswith("An embeddable widget")
    assert parse(back["organizations"]["acme-ai"])["products"] == [
        "acme-chat", "acme-cloud", "relay-server"]
    assert parse(back["categories"]["serving"])["products"] == ["relay-server", "acme-cloud"]
    listed = "\n".join(left_out)
    for item in ("relay-server: birch-lab as owner until 2026-03-01", "relay-server: `tags`",
                 "alder: `main_model`", "alder: `release_date` of", "acme-cloud: artifact https",
                 "open-corpus: `openness_rules`", "serving: `preferred_signals`"):
        assert item in listed


def test_every_yaml_comment_is_kept_or_listed():
    """One on every line of every example, and one after the last line."""
    tree, context = example_tree()
    planted = 0
    for directory in DIRECTORIES:
        for slug, text in tree[directory].items():
            lines = [f"{line} # planted-{(planted := planted + 1)}." for line in text.splitlines()]
            lines.append(f"# planted-{(planted := planted + 1)}.")
            tree[directory][slug] = "\n".join(lines) + "\n"
    back, left_out, _ = convert_layout.to_sources(tree, context)
    found = "\n".join([*left_out, *(t for files in back.values() for t in files.values())])
    assert [n for n in range(1, planted + 1) if found.count(f"planted-{n}.") != 1] == []


def test_two_stewards_stop_the_run():
    tree, context = example_tree()
    tree["products"]["relay-server"] = tree["products"]["relay-server"].replace(
        "artifacts:", "- name: birch-lab\n  role: steward\n  start_date: '2026-04-01'\nartifacts:", 1)
    assert "both steward" in problems(convert_layout.to_sources, tree, context)


def test_products_that_share_a_display_order_sort_by_slug():
    tree, context = example_tree()
    tree["products"]["acme-cloud"] = tree["products"]["acme-cloud"].replace(
        "display_order: 20", "display_order: 10")
    back, _, _ = convert_layout.to_sources(tree, context)
    assert parse(back["categories"]["serving"])["products"] == ["acme-cloud", "relay-server"]


# --- writing ----------------------------------------------------------------------------------


def test_nothing_is_written_or_deleted_when_the_output_holds_another_file(tmp_path):
    tree, _ = example_tree()
    other = tmp_path / "data" / "products" / "z" / "zeta.yaml"
    other.parent.mkdir(parents=True)
    other.write_text("name: zeta\n")
    assert "zeta.yaml" in problems(convert_layout.write, tree, tmp_path / "data")
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [other]


def test_a_record_already_in_the_output_is_changed_only_on_request(small, tmp_path, capsys):
    convert_layout.write(small[0], tmp_path / "sources")
    command = ["to-data", "--root", str(tmp_path), "--out", str(tmp_path)]
    assert convert_layout.main(command) == 0
    assert convert_layout.main(command) == 0, "nothing would change"

    edited = tmp_path / "data" / "products" / "b" / "beta.yaml"
    converted = edited.read_text()
    edited.write_text(converted + "tags:\n- example:kept\n")
    (tmp_path / "data" / "products" / "a" / "alpha.yaml").unlink()
    capsys.readouterr()
    assert convert_layout.main(command) == 1
    assert "beta.yaml" in capsys.readouterr().out
    assert "example:kept" in edited.read_text()
    assert not (tmp_path / "data" / "products" / "a" / "alpha.yaml").exists(), "nothing was written"

    assert convert_layout.main([*command, "--overwrite"]) == 0
    assert edited.read_text() == converted


def test_commands_write_both_layouts(small, tmp_path, capsys):
    shutil.copytree(EXAMPLES / "data", tmp_path / "bad" / "data")
    (tmp_path / "bad/data/products/a/alder.yaml").rename(tmp_path / "bad/data/products/alder.yaml")
    assert convert_layout.main(["to-sources", "--root", str(tmp_path / "bad"),
                                "--out", str(tmp_path / "none")]) == 1
    assert "belongs at" in capsys.readouterr().out
    assert not (tmp_path / "none").exists()

    before = small[0]  # no score files, so these also become `unscored: true`
    convert_layout.write(before, tmp_path / "start" / "sources")
    for direction, start, end in (("to-data", "start", "new"), ("to-sources", "new", "old")):
        assert convert_layout.main([direction, "--root", str(tmp_path / start),
                                    "--out", str(tmp_path / end)]) == 0
    assert "unscored: true" in (tmp_path / "new/data/products/b/beta.yaml").read_text()
    assert convert_layout.read_sources(tmp_path / "old")["products"] == before["products"]
