"""The Details modal's payload has to stay inside marimo's per-cell output cap.

On 2026-08-18 it did not, and nothing noticed. marimo does not raise when a cell's
output exceeds `output_max_bytes` -- it silently replaces the output with a "Your
output is too large" callout and carries on. The Details *buttons* are rendered by a
different cell, so the published notebook looked correct: 472 buttons, right product
count, right prose. Every one of them was wired to a click handler that had never been
installed, and the only way to find out was to click one.

Two multipliers stacked to get there, and both are worth stating because either alone
would have fit:

  1. The payload doubled (1.28 MB -> 2.44 MB of JSON) when the score notes were
     rewritten and source provenance was added.
  2. A single astral character -- one U+1F917 in PEFT's openness note -- widened the
     whole Python string from 2 bytes per character to 4. `sys.getsizeof`, which is
     what marimo measures, doubled on the strength of one emoji.

Base64 removes both: it is pure ASCII (1 byte per character, and no astral character
can ever appear in it) and contains none of `&"<`, so the HTML-attribute escaping that
inflated the raw JSON has nothing to expand. This test fails if anyone reverts to
interpolating raw JSON, or if the payload simply grows past the cap again.
"""

import base64
import json
import sys
from pathlib import Path

import pytest

#: Every test here measures the committed payload, so all of them gate regeneration.
pytestmark = pytest.mark.payload

# marimo's default, from marimo/_config/config.py. Overridable via
# MARIMO_OUTPUT_MAX_BYTES or [tool.marimo.runtime], but CI and the OSO publish
# runner both use the default, so that is what has to hold.
OUTPUT_MAX_BYTES = 8_000_000

# marimo measures the serialized cell output, which carries the attribute value through
# one further round of HTML escaping. Observed 2026-08-18: a 12,239,840-byte attribute
# was reported by marimo as 24,505,824 bytes.
MARIMO_SERIALIZATION_FACTOR = 2

PAYLOAD = Path(__file__).resolve().parents[1] / "build" / "notebook_data.json"


#: How many carrier cells `build/render.py` declares. The payload is split across them, and a
#: payload needing one more than this has to FAIL here rather than lose its last chunk silently -
#: losing a chunk breaks every Details button for the products in it, which is the 2026-08-18
#: failure wearing a different hat.
CARRIER_CELLS = 5

#: The fraction of marimo's cap below which a single carrier cell would be comfortable, and the
#: chunking really would be premature. The whole payload sitting just under the cap is NOT that:
#: it is one promotion away from being over it again.
SINGLE_CELL_COMFORTABLE = 0.5


def _chunks() -> list[str]:
    from build.details_payload import payload_chunks

    data = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    order = data["order"] if isinstance(data.get("order"), list) else list(data["categories"])
    return payload_chunks(data, order)


def _details_attribute() -> str:
    """Exactly what build/render.py puts in the iframe's onload attribute.

    Built by importing the real payload builder. This function used to rebuild the payload
    with its own `{**product}` expansion, which meant it measured a payload the notebook
    never shipped: a trim in render.py changed nothing here, and this test would have gone
    on passing or failing for reasons unrelated to what marimo actually receives.
    """
    from build.details_payload import details_records

    data = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    order = data["order"] if isinstance(data.get("order"), list) else list(data["categories"])
    encoded = base64.b64encode(
        json.dumps(details_records(data, order), ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    # The attribute escaping render.py applies. A no-op on base64, deliberately.
    return encoded.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def test_every_carrier_cell_fits_in_a_marimo_cell_output():
    """The cap applies per cell, so it is the biggest CHUNK that has to fit, not the payload."""
    for i, chunk in enumerate(_chunks(), start=1):
        measured = sys.getsizeof(chunk) * MARIMO_SERIALIZATION_FACTOR
        assert measured < OUTPUT_MAX_BYTES, (
            f"carrier {i} measures ~{measured:,} bytes against marimo's {OUTPUT_MAX_BYTES:,}. "
            "Lower CHUNK_CHARS in build/details_payload.py."
        )


def test_the_payload_fits_in_the_carrier_cells_that_exist():
    """A fifth chunk with four carriers means the last one is never delivered."""
    chunks = _chunks()
    assert len(chunks) <= CARRIER_CELLS, (
        f"the payload needs {len(chunks)} carrier cells and build/render.py declares "
        f"{CARRIER_CELLS}. The last {len(chunks) - CARRIER_CELLS} would never reach the page and "
        "every Details button for the products in them would do nothing. Add a "
        "`details_chunk_{n}` cell to render.py and raise CARRIER_CELLS here."
    )


def test_render_declares_exactly_the_carrier_cells_counted_here():
    """Raising CARRIER_CELLS without adding the cell would pass the test above and still drop a chunk."""
    import re

    render = (Path(__file__).resolve().parents[1] / "build" / "render.py").read_text(encoding="utf-8")
    extra = set(int(n) for n in re.findall(r"^def details_chunk_(\d+)\(", render, flags=re.M))
    # Carrier 1 is the `details_payload` cell itself; the rest are `details_chunk_{n}`.
    assert extra == set(range(2, CARRIER_CELLS + 1)), (
        f"build/render.py declares details_chunk cells {sorted(extra)}, but CARRIER_CELLS is "
        f"{CARRIER_CELLS}, which needs exactly {list(range(2, CARRIER_CELLS + 1))}."
    )


def test_one_cell_would_still_be_too_tight_for_the_whole_payload():
    """Why the chunking exists, asserted so nobody reverts it as premature.

    This used to assert the whole payload was OVER the cap, which is a different claim and a
    more brittle one. It fired on 2026-09-18: #620 rewrote the published score notes for
    readers rather than score auditors, the payload fell from 5.16 MB to 4.79 MB, and the
    attribute landed at ~92% of the cap - under it, so the test failed, while a single cell
    was still one promotion away from silently truncating. Nothing about that dip made the
    chunking premature.

    So the canary now asks the question it was always for: would one cell be COMFORTABLE? It
    fires when the payload drops under half the cap, which is a corpus half this size, and
    that genuinely would be a reason to reconsider the split.
    """
    attribute = _details_attribute()
    measured = sys.getsizeof(attribute) * MARIMO_SERIALIZATION_FACTOR
    floor = int(OUTPUT_MAX_BYTES * SINGLE_CELL_COMFORTABLE)
    assert measured >= floor, (
        f"the whole payload now measures ~{measured:,} bytes against marimo's "
        f"{OUTPUT_MAX_BYTES:,}-byte cap - under the {floor:,} floor this canary watches. The "
        "corpus has shrunk enough that one carrier cell would be comfortable again. That is "
        "not a reason to undo the split on its own, but it is a reason to look."
    )


def test_the_payload_is_ascii_so_one_emoji_cannot_widen_it():
    """The property that makes the size predictable, asserted directly.

    A non-ASCII character here would mean someone stopped base64-encoding, which
    reintroduces both multipliers at once -- and it would do so silently, since the
    size test above might still pass on a smaller payload.
    """
    attribute = _details_attribute()
    assert attribute.isascii(), (
        "the Details payload is no longer pure ASCII, so it is no longer base64. "
        "Raw JSON in an HTML attribute is what broke the modal on 2026-08-18."
    )
    assert sys.getsizeof(attribute) // max(1, len(attribute)) == 1, (
        "the payload is stored at more than 1 byte per character, which means a "
        "wide character crept in and doubled what marimo measures."
    )


def test_the_payload_carries_only_what_the_modal_renders():
    """The trim, asserted by key rather than by size.

    A size assertion alone cannot tell a payload that is small because it is correct from one
    that is small because the corpus shrank. These name the fields the modal never reads, so
    re-adding one fails here rather than silently eating the headroom the cap leaves.
    """
    from build.details_payload import details_records

    data = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    order = data["order"] if isinstance(data.get("order"), list) else list(data["categories"])
    records = details_records(data, order)
    assert records

    for record in records.values():
        assert not {"freshness", "slug", "org_slug", "tier", "maturity", "mature",
                    "overall_score"} & set(record)
        for axis in ("openness", "adoption", "capability"):
            block = record.get(axis)
            if not isinstance(block, dict):
                continue
            assert not {"bucket", "governing_release", "last_verified"} & set(block)
            for source in block.get("sources") or []:
                assert not {"content_sha256", "accessed", "http_status",
                            "establishes"} & set(source)


def test_the_trim_leaves_the_fields_the_modal_does_render():
    """The other direction: a trim that dropped `note` or `sources` would shrink the payload
    and gut the modal, and the size test would applaud."""
    from build.details_payload import details_records

    data = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    order = data["order"] if isinstance(data.get("order"), list) else list(data["categories"])
    records = details_records(data, order)

    with_sources = 0
    for record in records.values():
        assert record.get("description")
        assert "category_label" in record
        openness = record.get("openness") or {}
        assert "score" in openness and "note" in openness
        with_sources += bool(openness.get("sources"))
    assert with_sources > len(records) * 0.9
