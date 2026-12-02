"""Check that a source file includes its own header first (section 1.6.1)."""

from pathlib import Path

from ...inputs.config import Config
from ...reporting.results import Results, location


def check_own_header(
    config: Config, facts: dict, source: Path, entries: list[int], results: Results
) -> None:
    expected = config.own_headers.get(source)
    if expected is None:
        return
    first_token = facts.get("first_token", {})
    first_point = location(first_token)
    first_include = next(
        (include for include in facts["includes"] if location(include) == first_point),
        None,
    )
    if (
        first_include
        and first_include["directive"] == "include"
        and Path(first_include["target"]) == expected
    ):
        return
    point = first_point or {"file": str(source), "line": 1, "column": 1, "offset": 0}
    results.finding(
        "own_header_first",
        config.sources[source],
        point,
        "The first substantive token must begin an #include of the component's own header.",
        {
            "expected_header": str(expected),
            "actual_include": first_include["target"] if first_include else None,
            "first_token": first_token.get("spelling"),
        },
        entries,
    )
