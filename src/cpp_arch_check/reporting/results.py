"""Accumulate findings and their original compilation database evidence."""

from dataclasses import dataclass, field

from ..inputs.config import RULE_SECTIONS


_LOCATION_FIELDS = ("file", "line", "column", "offset")


def location(item: dict) -> dict:
    return {key: item[key] for key in _LOCATION_FIELDS if key in item}


def location_key(item: dict) -> tuple:
    # Configuration evidence locates a TOML field instead of a line.
    return tuple(item.get(key, 0) for key in _LOCATION_FIELDS)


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
