"""Accumulate findings and their original compilation database evidence."""

from dataclasses import dataclass, field

from ..inputs.config import RULE_SECTIONS


_LOCATION_FIELDS = ("file", "line", "column", "offset")


def location(item: dict) -> dict:
    return {key: item[key] for key in _LOCATION_FIELDS if key in item}


def location_key(item: dict) -> tuple:
    # Configuration evidence locates a TOML field instead of a line.
    return tuple(item.get(key, 0) for key in _LOCATION_FIELDS)


class Findings:
    """The finding calls of one analysis, kept in call order.

    A finding is decided beside the AST it reads, so the worker process that
    parses a translation unit records its calls here.  The main process
    replays them where the serial run makes them; evidence merges and the
    report then do not depend on the number of processes.
    """

    def __init__(self, calls=()):
        # (rule, component, point, message, evidence, entries, subject) per call.
        self.calls: list[tuple] = [tuple(call) for call in calls]

    def finding(
        self,
        rule: str,
        component: str | None,
        point: dict,
        message: str,
        evidence: dict,
        entries: list[int],
        subject: str = "",
    ) -> None:
        self.calls.append(
            (rule, component, point, message, evidence, list(entries), subject)
        )


@dataclass
class Results:
    findings: dict[tuple, dict] = field(default_factory=dict)
    edges: dict[tuple[str, str], dict[tuple, dict]] = field(default_factory=dict)
    # Direct includes written in a test driver.  They stay out of ``edges`` so
    # the production graph, its cycles and its access policy never see them.
    test_edges: dict[tuple[str, str], dict[tuple, dict]] = field(default_factory=dict)

    def finding(
        self,
        rule: str,
        component: str | None,
        point: dict,
        message: str,
        evidence: dict,
        entries: list[int],
        subject: str = "",
    ) -> None:
        key = (rule, component or "", location_key(point), subject)
        finding = self.findings.setdefault(
            key,
            {
                "rule": rule,
                "sections": RULE_SECTIONS[rule],
                # None for a finding about configuration only.
                "component": component,
                "location": point,
                "message": message,
                "evidence": [],
            },
        )
        for existing in finding["evidence"]:
            if all(existing.get(field) == value for field, value in evidence.items()):
                existing["compile_entries"].extend(entries)
                return
        finding["evidence"].append({**evidence, "compile_entries": list(entries)})

    def replay(self, findings: Findings) -> None:
        """Record the calls of `findings` in their order."""
        for call in findings.calls:
            self.finding(*call)

    def include_edge(
        self, source: str, target: str, include: dict, entries: list[int]
    ) -> None:
        edge = self.edges.setdefault((source, target), {})
        key = (*location_key(include), include["target"])
        evidence = edge.setdefault(
            key,
            {
                "location": location(include),
                "target": include["target"],
                "compile_entries": [],
            },
        )
        evidence["compile_entries"].extend(entries)

    def test_include_edge(
        self, driver: str, target: str, include: dict, entries: list[int]
    ) -> None:
        edge = self.test_edges.setdefault((driver, target), {})
        key = (*location_key(include), include["target"])
        evidence = edge.setdefault(
            key,
            {
                "location": location(include),
                "target": include["target"],
                "compile_entries": [],
            },
        )
        evidence["compile_entries"].extend(entries)

    def ordered_findings(self) -> list[dict]:
        findings = []
        for key in sorted(self.findings):
            finding = self.findings[key]
            for evidence in finding["evidence"]:
                evidence["compile_entries"] = sorted(set(evidence["compile_entries"]))
            findings.append(finding)
        return findings
