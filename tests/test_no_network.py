import re
from pathlib import Path


def test_application_source_contains_no_network_client_code():
    forbidden = re.compile(r"\b(socket|requests|httpx|aiohttp|urllib\.request|urlopen|fetch\()\b")
    offenders = []
    for path in Path("moji").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if forbidden.search(text):
            offenders.append(str(path))
    assert offenders == []
