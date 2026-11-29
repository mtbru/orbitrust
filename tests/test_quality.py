"""
Interference reports: parsing, time over the building, flags.
"""

from datetime import datetime, timedelta, timezone

from orbitrust import config, quality

REPORT = b"""<?xml version="1.0" encoding="UTF-8"?>
<rfi>
  <adsHeader><polarisation>VH</polarisation></adsHeader>
  <rfiMitigationApplied>TimeFrequency</rfiMitigationApplied>
  <rfiDetectionFromNoiseReportList count="2">
    <rfiDetectionFromNoiseReport>
      <swath>IW2</swath>
      <noiseSensingTime>2024-05-24T15:21:30.000000</noiseSensingTime>
      <rfiDetected>true</rfiDetected>
    </rfiDetectionFromNoiseReport>
    <rfiDetectionFromNoiseReport>
      <swath>IW1</swath>
      <noiseSensingTime>2024-05-24T15:21:45.000000</noiseSensingTime>
      <rfiDetected>true</rfiDetected>
    </rfiDetectionFromNoiseReport>
  </rfiDetectionFromNoiseReportList>
  <rfiBurstReportList count="1">
    <rfiBurstReport>
      <swath>IW3</swath>
      <azimuthTime>2024-05-24T15:21:31.000000</azimuthTime>
      <timeDomainRfiReport>
        <percentageAffectedLines>5.0e+01</percentageAffectedLines>
        <avgPercentageAffectedSamples>2.6e-02</avgPercentageAffectedSamples>
      </timeDomainRfiReport>
      <frequencyDomainRfiBurstReport>
        <isolatedRfiReport><maxPercentageAffectedBW>1.8e+00</maxPercentageAffectedBW></isolatedRfiReport>
        <percentageBlocksPersistentRfi>4.0e+00</percentageBlocksPersistentRfi>
      </frequencyDomainRfiBurstReport>
    </rfiBurstReport>
  </rfiBurstReportList>
</rfi>
"""
START = datetime(2024, 5, 24, 15, 21, 20, tzinfo=timezone.utc)
END = START + timedelta(seconds=25)
OUTLINE = {
    "type": "Polygon",
    "coordinates": [[[35.0, 50.0], [35.4, 48.5], [39.0, 48.9], [38.6, 50.4], [35.0, 50.0]]],
}


def test_parse_reads_detections_and_bursts():
    found = quality.parse(REPORT)
    assert found["polarisation"] == "VH"
    assert [entry["detected"] for entry in found["noise"]] == [True, True]
    assert found["bursts"][0]["persistent"] == 4.0
    assert found["bursts"][0]["swath"] == "IW3"


def test_time_over_follows_the_direction():
    south = quality.time_over(OUTLINE, START, END, "ascending", 37.2, 48.7)
    north = quality.time_over(OUTLINE, START, END, "ascending", 36.8, 50.2)
    assert (south - START).total_seconds() < 3
    assert (END - north).total_seconds() < 3
    late = quality.time_over(OUTLINE, START, END, "descending", 37.2, 48.7)
    assert (END - late).total_seconds() < 3


def test_near_edge_is_west_on_ascending_and_east_on_descending():
    _, west_up = quality.slice_position(OUTLINE, "ascending", 35.6, 49.3)
    _, west_down = quality.slice_position(OUTLINE, "descending", 35.6, 49.3)
    assert quality.swaths_at(west_up) == ["IW1"]
    assert quality.swaths_at(west_down) == ["IW3"]
    assert quality.swaths_at(0.5) == ["IW2"]
    assert quality.swaths_at(0.35) == ["IW1", "IW2"]


def test_only_reports_on_the_building_swath_flag():
    found = {"reports": [quality.parse(REPORT)]}
    moment = datetime(2024, 5, 24, 15, 21, 30, tzinfo=timezone.utc)
    assert quality.flags(found, moment, ["IW1"]) == []
    assert quality.flags(found, moment, ["IW2"]) == ["interference detected, VH IW2"]


def test_only_reports_near_the_building_flag():
    found = {"reports": [quality.parse(REPORT)]}
    moment = datetime(2024, 5, 24, 15, 21, 30, tzinfo=timezone.utc)
    flags = quality.flags(found, moment)
    assert flags == [
        "interference detected, VH IW2",
        "persistent interference, VH, 4 % of blocks",
    ]
    far = moment + timedelta(seconds=config.RFI_MARGIN_S + 20)
    assert quality.flags(found, far) == []


def test_notes_without_a_report_are_not_flags():
    assert not quality.is_flag("no interference report in the product")
    assert not quality.is_flag("interference report not read")
    assert quality.is_flag("interference detected, VV IW1")
