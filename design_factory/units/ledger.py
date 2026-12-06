"""Deterministic total inventory of dimensional display decisions."""

from fractions import Fraction
import re

from ..contracts import JobError
from .numbers import display, profile, ratio

UNITS = {"length": "um", "angle": "deg", "area": "um2", "volume": "um3"}
POINTER = re.compile(r"(?:/(?:[^~/\x00-\x1f\x7f]|~[01])*)+")


def pointer(path, field):
    """Extend a JSON Pointer without giving its components path semantics."""
    return path + "/" + str(field).replace("~", "~0").replace("/", "~1")


def exact(value):
    if isinstance(value, tuple):
        if len(value) != 2:
            raise ValueError("symbolic pair required")
        return {"constant": ratio(Fraction(value[0])), "pi": ratio(Fraction(value[1]))}
    return ratio(Fraction(value))


class Ledger:
    def __init__(self, chosen):
        self.profile = profile(chosen)
        self.records = []
        self._paths = set()
        self._max = {quantity: Fraction(0) for quantity in UNITS}

    def add(self, path, quantity, value, source=None):
        if len(self.records) >= 4096:
            raise JobError("failed", "MEASUREMENT_ARTIFACT_LIMIT")
        if (type(path) is not str or len(path) > 512 or POINTER.fullmatch(path) is None
                or path in self._paths or quantity not in UNITS):
            raise JobError("failed", "DISPLAY_LEDGER_MISMATCH")
        canonical = exact(value)
        if source is None:
            source = ("/".join(canonical[k] for k in ("numerator", "denominator"))
                      if "numerator" in canonical else
                      f'{Fraction(value[0])} + {Fraction(value[1])}*pi')
        if type(source) is not str or len(source) > 256:
            raise JobError("failed", "DISPLAY_LEDGER_MISMATCH")
        displays = display(value, quantity, self.profile)
        for shown in displays:
            err = shown["absolute_error"]
            err = Fraction(int(err["numerator"]), int(err["denominator"]))
            self._max[quantity] = max(self._max[quantity], err)
        self.records.append({"path": path, "quantity": quantity, "source_value": source,
                             "source_unit": UNITS[quantity], "canonical": canonical,
                             "displays": displays})
        self._paths.add(path)
        return [x["text"] for x in displays]

    def summary(self):
        return {"count": len(self.records),
                "max_display_error": {k: ratio(v) for k, v in self._max.items()}}

    def data(self):
        return {"schema_version": 1, "profile": self.profile,
                "records": sorted(self.records, key=lambda x: x["path"]), **self.summary()}
