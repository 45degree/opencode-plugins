"""Account for the evidence each enabled rule needs to finish."""

from dataclasses import dataclass, field
from pathlib import Path

from ..inputs.config import Config, RULE_SECTIONS


@dataclass
class RuleCoverage:
    sources: set[Path]
    headers: set[Path]
    verified_headers: set[Path] | None = None
    # Special checks report their own diagnostics for these headers.
    custom_headers: set[Path] = field(default_factory=set)
    missing_header: tuple[str, str] = (
        "header_not_observed",
        "The header was not entered in any successful translation unit.",
    )
    exclusions: list[tuple[set[Path], set[Path], str, str]] = field(
        default_factory=list
    )
    options: dict | None = None
    incomplete: bool = False


class Coverage:
    def __init__(self, config: Config):
        self.components = config.checks
        self.rules = {
            rule: RuleCoverage(
                {path for path, owner in config.sources.items() if owner in selected},
                {path for path, owner in config.headers.items() if owner in selected},
            )
            for rule, selected in self.components.items()
        }

    def __getitem__(self, rule: str) -> RuleCoverage:
        return self.rules[rule]

    def finish(self, compiled, observed, report, failed):
        complete = True
        for rule, coverage in self.rules.items():
            sources, headers = coverage.sources, coverage.headers
            evidenced = compiled
            covered = (
                observed
                if coverage.verified_headers is None
                else coverage.verified_headers
            )
            missing = [
                (
                    sources - compiled,
                    "source_not_analyzed",
                    "No successful compile command for the source.",
                ),
                (
                    headers - coverage.custom_headers - covered,
                    *coverage.missing_header,
                ),
            ]
            for silent_sources, silent_headers, code, message in coverage.exclusions:
                evidenced = evidenced - silent_sources
                covered = covered - silent_headers
                missing.append(
                    (
                        (sources & silent_sources & compiled)
                        | (headers & silent_headers & observed),
                        code,
                        message,
                    )
                )
            for files, code, message in missing:
                report["diagnostics"].extend(
                    {"rule": rule, "code": code, "file": str(file), "message": message}
                    for file in sorted(files)
                )
            uncovered = (sources - evidenced) | (headers - covered)
            item = {
                "sections": RULE_SECTIONS[rule],
                "components": sorted(self.components[rule]),
                "expected_files": len(sources) + len(headers),
                "covered_files": len(sources) + len(headers) - len(uncovered),
                "complete": not (uncovered or coverage.incomplete or failed),
            }
            if coverage.options is not None:
                item["options"] = coverage.options
            report["checks"][rule] = item
            complete = complete and item["complete"]
        return complete
