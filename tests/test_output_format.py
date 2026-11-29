import datetime
import json

from src.formatters.output_format import OutputFormat


def test_format_json_serializes_datetimes():
    stats = {"start_time": datetime.datetime(2026, 1, 2, 3, 4, 5), "end_time": datetime.date(2026, 1, 3)}
    out = OutputFormat.format_json("tree", {}, stats, "summary")
    data = json.loads(out)
    assert data["statistics"]["start_time"] == "2026-01-02T03:04:05"
    assert data["statistics"]["end_time"] == "2026-01-03"
