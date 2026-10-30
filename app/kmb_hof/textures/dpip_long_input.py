"""In-memory equivalents of the reference effectiveStops and longStop GenLists."""

from dataclasses import dataclass
from typing import Mapping

from .. import naming
from ..models import RouteView


@dataclass(frozen=True)
class DPIPLongInput:
    lines: tuple[str, ...]
    effective_stops: tuple[str, ...]
    translations: Mapping[str, tuple[str, str]]

    def steps(self, family: str) -> tuple[int, ...]:
        """Reference line indices, including effective duplicates and roll offsets."""
        skipped = {".", "", "="}
        if family == "dot":
            skipped.add("-")
        positions = [i for i, line in enumerate(self.lines) if line.rstrip("\r\n")[:1] not in skipped]
        for j, name in enumerate(self.effective_stops):
            if name.startswith(")"):
                positions = positions[:j - 1] + [positions[j - 1]] + positions[j - 1:]
        result = [-1, -1] if family == "color" else []
        roll = 0
        for k, position in enumerate(positions):
            if position == 44 and positions[k - 1] == 37:
                if family == "color":
                    result.extend((41, 41, 41))
                    roll += 40
                else:
                    roll += 42
            result.append(position - roll)
        return tuple(result)

    def page_count(self, family: str) -> int:
        if len(self.lines) > 100:
            return 1
        count = len(self.lines) if family == "stop_list" else len(self.steps(family))
        return min(3, max(1, (count + 40) // 41))


def build_long_input(view: RouteView) -> DPIPLongInput:
    """Preserve route occurrences, then apply longStop_extract's row layout.

    Section fare metadata does not enter HOF stop lists. Explicit GenList control
    records are retained verbatim; ordinary views receive reference spacing and
    roll rows without needing intermediate files on disk.
    """
    lookup = {stop.stop_id: stop for stop in view.stops + view.control_stops}
    names = []
    translations = {}
    explicit_controls = False
    for seq in view.sequences:
        if seq.record_kind not in ("stop", "annotation"):
            continue
        if seq.record_kind == "annotation":
            if seq.stop_id in ("-", "=", ".", "", "\n", "\r\n"):
                names.append(seq.stop_id.rstrip("\r\n"))
                explicit_controls = True
            continue
        if seq.sequence == 0 or seq.stop_id.endswith("G"):
            continue
        stop = lookup.get(seq.stop_id)
        if stop is None:
            name = seq.stop_id
        else:
            identity = naming.stop_identity(stop.name_en, stop.name_tc, fallback_id=stop.stop_id)
            name = identity.name
            translations[name] = (
                naming.clean_tc(stop.name_tc).replace("~", ""),
                identity.display_name.replace("@", " "),
            )
        if not name.startswith(("_", "#")):
            names.append(name)

    effective = []
    previous = None
    for name in names:
        if name in ("-", "=", ".", ""):
            continue
        effective.append(")" + name if name == previous else name)
        previous = name
    if explicit_controls:
        return DPIPLongInput(tuple(names), tuple(effective), translations)

    stops = [name for name in effective if not name.startswith(")")]
    if not stops:
        return DPIPLongInput((), (), translations)
    if len(stops) > 37:
        lines = ["-", *stops[:37], *(["."] * 6)]
        if len(stops) > 72:
            lines.extend((*stops[37:71], *(["."] * 6), *stops[71:]))
        else:
            lines.extend(stops[37:])
        lines.append("=")
    else:
        space = next(s for s in (10, 6, 4, 3, 2, 1, 0) if len(stops) * (s + 1) + 1 <= 40)
        occupied = len(stops) * (space + 1) + 1
        start = 20 - occupied // 2
        lines = [""] * start + ["-"]
        for name in stops:
            lines.extend([""] * space + [name])
        # The reference writes '=' without a newline before trailing pass rows.
        lines.extend(["="] + [""] * max(0, 40 - occupied - start - 1))
    return DPIPLongInput(tuple(lines), tuple(effective), translations)
