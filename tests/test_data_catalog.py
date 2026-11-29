from datetime import UTC, datetime

import pytest

from orbitrust.data import catalog


def _item(name, platform, start, end, rel=80, absorb=3751, state="descending"):
    return {
        "id": name,
        "properties": {
            "platform": platform, "start_datetime": start, "end_datetime": end,
            "datetime": start, "sat:relative_orbit": rel, "sat:absolute_orbit": absorb,
            "sat:orbit_state": state, "sar:instrument_mode": "IW",
            "product:type": "IW_GRDH_1S", "sar:polarizations": ["VV", "VH"],
        },
    }


def test_product_stem_equal_for_cog_and_safe():
    cog = "S1C_IW_GRDH_1SDV_20250820T043611_20250820T043636_003751_0077DA_4D33_COG"
    safe = "S1C_IW_GRDH_1SDV_20250820T043611_20250820T043636_003751_0077DA_14FA.SAFE"
    assert catalog.product_stem(cog) == catalog.product_stem(safe)


def test_slices_of_one_datatake_merge_into_one_pass_and_duplicates_drop():
    a = _item("S1A_IW_GRDH_1SDV_20240524T152100_20240524T152125_053999_06907A_AAAA_COG",
              "sentinel-1a", "2024-05-24T15:21:00Z", "2024-05-24T15:21:25Z", 43, 53999,
              "ascending")
    b = _item("S1A_IW_GRDH_1SDV_20240524T152125_20240524T152150_053999_06907A_BBBB_COG",
              "sentinel-1a", "2024-05-24T15:21:25Z", "2024-05-24T15:21:50Z", 43, 53999,
              "ascending")
    dup = dict(a, id=a["id"].replace("AAAA", "CCCC"))
    passes = catalog.group_passes([a, b, dup])
    assert len(passes) == 1
    p = passes[0]
    assert (p.platform, p.relative_orbit, p.track) == ("S1A", 43, "A043")
    assert p.start == datetime(2024, 5, 24, 15, 21, tzinfo=UTC)
    assert p.end == datetime(2024, 5, 24, 15, 21, 50, tzinfo=UTC)
    assert len(p.stac_ids) == 2
    assert p.key == "A043_20240524T152100_S1A"


def test_platform_rules():
    early = datetime(2025, 5, 1, tzinfo=UTC)
    late = datetime(2025, 6, 1, tzinfo=UTC)
    assert not catalog.keep_pass("S1B", early)
    assert not catalog.keep_pass("S1C", early)
    assert catalog.keep_pass("S1C", late)
    assert catalog.keep_pass("S1A", early)
    assert not catalog.keep_pass("S1C", late, platforms=["S1A"])


def test_pass_roundtrip():
    p = catalog.group_passes([_item(
        "S1C_IW_GRDH_1SDV_20250820T043611_20250820T043636_003751_0077DA_4D33_COG",
        "sentinel-1c", "2025-08-20T04:36:11.287160Z", "2025-08-20T04:36:36.286435Z")])[0]
    assert catalog.Pass.from_dict(p.to_dict()) == p


@pytest.mark.network
def test_mukachevo_august_2025_passes():
    ps = catalog.passes((22.72, 48.44), datetime(2025, 8, 10, tzinfo=UTC),
                        datetime(2025, 8, 31, 23, 59, 59, tzinfo=UTC))
    got = {(p.platform, p.start.strftime("%Y-%m-%dT%H:%M:%SZ"), p.relative_orbit, p.direction)
           for p in ps}
    assert ("S1C", "2025-08-20T04:36:11Z", 80, "descending") in got
    assert ("S1C", "2025-08-21T16:25:34Z", 102, "ascending") in got
    assert all(p.safe_names and p.safe_names[0].endswith(".SAFE") for p in ps)
    assert len({p.key for p in ps}) == len(ps)
