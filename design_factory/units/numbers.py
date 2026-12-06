"""Pure bounded rational quantities, independent of engineering domain policy.

The physical base is micrometres to the appropriate power or integer degrees.
This module does not select a modeling route, authorize rounding, or infer
actual stock size from labels.
"""
from fractions import Fraction
import re

from ..contracts import JobError

LENGTH_FACTORS = {"um": 1, "mm": 1000, "cm": 10000, "m": 1000000,
                  "in": 25400, "ft": 304800}
POWERS = {"length": 1, "area": 2, "volume": 3}
MODES = ("metric", "inch-fraction", "inch-decimal", "dual-fraction", "dual-decimal")
LIMIT_UM = 100_000_000

_DIGIT = r"(?:0|[1-9][0-9]{0,8})"
_DECIMAL = rf"{_DIGIT}(?:\.[0-9]{{1,9}})?"
_FRACTION = rf"{_DIGIT}/{_DIGIT}"
_MAGNITUDE = rf"(?:{_DIGIT}[ -]{_FRACTION}|{_FRACTION}|{_DECIMAL})"
_COMPOUND_LONG = re.compile(rf"({_DIGIT}) ft ({_MAGNITUDE}) in")
_COMPOUND_SHORT = re.compile(rf"({_DIGIT})' ({_MAGNITUDE})\"")
_SIMPLE = re.compile(rf"({_MAGNITUDE})(?: (um|mm|cm|m|in|ft|deg)|([\"']))")
_INTEGRAL = re.compile(_DIGIT)


def _deny(code):
    raise JobError("invalid_input", code)


def _exact(text):
    if "/" not in text:
        head, dot, tail = text.partition(".")
        if not dot:
            return Fraction(int(head))
        return Fraction(int(head + tail), 10 ** len(tail))
    # The closed lexical matcher has already validated the punctuation and size.
    whole, numerator = 0, text
    if " " in text or "-" in text:
        left, numerator = re.split("[ -]", text)
        whole = int(left)
    n, d = map(int, numerator.split("/"))
    if not 1 <= d <= 4096 or (numerator != text and n >= d):
        _deny("INVALID_MEASUREMENT")
    return Fraction(whole) + Fraction(n, d)


def parse(text, quantity="length"):
    """Parse explicit length or integer-degree text. Never falls back to a unit."""
    if quantity not in ("length", "angle"):
        _deny("DIMENSION_MISMATCH")
    if type(text) is not str or not 1 <= len(text) <= 64:
        _deny("INVALID_MEASUREMENT")
    sign = -1 if text[0] == "-" else 1
    mag = text[1:] if text[0] in "+-" else text
    compound = _COMPOUND_LONG.fullmatch(mag) or _COMPOUND_SHORT.fullmatch(mag)
    if compound:
        feet, inch = compound.groups()
        inches = _exact(inch)
        if not 0 <= inches < 12:
            _deny("INVALID_MEASUREMENT")
        if quantity != "length":
            _deny("DIMENSION_MISMATCH")
        value = int(feet) * LENGTH_FACTORS["ft"] + inches * LENGTH_FACTORS["in"]
    else:
        simple = _SIMPLE.fullmatch(mag)
        if not simple:
            _deny("INVALID_MEASUREMENT")
        token, long_unit, shorthand = simple.groups()
        unit = long_unit or {'"':"in", "'":"ft"}[shorthand]
        if unit == "deg":
            if not _INTEGRAL.fullmatch(token):
                _deny("INVALID_MEASUREMENT")
            if quantity != "angle":
                _deny("DIMENSION_MISMATCH")
            return Fraction(sign * int(token))
        if "/" in token and unit not in ("in", "ft"):
            _deny("INVALID_MEASUREMENT")
        value = _exact(token) * LENGTH_FACTORS[unit]
        if quantity != "length":
            _deny("DIMENSION_MISMATCH")
    if value > LIMIT_UM:
        _deny("MEASUREMENT_RANGE")
    return sign * Fraction(value)


def _fraction(value):
    if type(value) not in (int, Fraction):
        raise TypeError("rational value required")
    return Fraction(value)


def ratio(value):
    v = _fraction(value)
    return {"numerator": str(v.numerator), "denominator": str(v.denominator)}


def nearest(value, grid):
    """Round to a positive integer grid, with exact ties away from zero."""
    if type(grid) is not int or grid < 1:
        raise ValueError("positive integer grid required")
    return grid * _rounded_count(_fraction(value) / grid)


def _rounded_count(scaled):
    q, r = divmod(abs(scaled.numerator), scaled.denominator)
    return (-1 if scaled < 0 else 1) * (q + int(2 * r >= scaled.denominator))


def profile(value):
    fields = {"mode", "fraction_denominator", "inch_decimal_places",
              "metric_decimal_places", "metric_unit"}
    if (type(value) is not dict or set(value) != fields or value["mode"] not in MODES
            or value["metric_unit"] not in ("mm", "cm", "m") or
            type(value["fraction_denominator"]) is not int or value["fraction_denominator"] not in (16,32,64) or
            type(value["inch_decimal_places"]) is not int or not 2 <= value["inch_decimal_places"] <= 6 or
            type(value["metric_decimal_places"]) is not int or not 0 <= value["metric_decimal_places"] <= 6):
        _deny("INVALID_MEASUREMENT_REQUEST")
    return dict(value)


def views(settings, quantity="length"):
    return _views(profile(settings), quantity)


def _views(settings, quantity):
    if quantity == "angle":
        return [{"suffix":"_deg_display","unit":"deg","places":0,"denominator":None}]
    if type(quantity) is not str or quantity not in POWERS:
        _deny("DIMENSION_MISMATCH")
    exp = "" if quantity == "length" else str(POWERS[quantity])
    mode = settings["mode"]
    out = []
    if mode != "metric":
        frac = quantity == "length" and mode.endswith("-fraction")
        out.append({"suffix":"_in"+exp+("_fraction" if frac else "_decimal"), "unit":"in"+exp,
                    "places":None if frac else settings["inch_decimal_places"],
                    "denominator":settings["fraction_denominator"] if frac else None})
    if mode == "metric" or mode.startswith("dual-"):
        unit = settings["metric_unit"] + exp
        out.append({"suffix":"_"+unit+"_display","unit":unit,
                    "places":settings["metric_decimal_places"],"denominator":None})
    return out


def _decimal(ticks, places):
    sign = "-" if ticks < 0 else ""
    units, tail = divmod(abs(ticks), 10**places)
    return sign + str(units) + (f".{tail:0{places}d}" if places else "")


def _mixed(ticks, denominator):
    sign = "-" if ticks < 0 else ""
    whole, remainder = divmod(abs(ticks), denominator)
    if not remainder:
        return sign + str(whole)
    f = str(Fraction(remainder, denominator))
    return sign + (str(whole) + " " if whole else "") + f


def _exact_mm(value):
    # Canonical mm/um model lengths give at most three decimal places here.
    if value.denominator == 1:
        return _decimal(value.numerator, 3).rstrip("0").rstrip(".") + " mm"
    return str(value / LENGTH_FACTORS["mm"]) + " mm"


def convert(value, unit, quantity):
    """Scale a rational magnitude in explicit units to the canonical base."""
    v = _fraction(value)
    if type(unit) is not str:
        _deny("DIMENSION_MISMATCH")
    if quantity == "angle":
        if unit != "deg" or v.denominator != 1:
            _deny("DIMENSION_MISMATCH")
        return v
    if type(quantity) is not str or quantity not in POWERS:
        _deny("DIMENSION_MISMATCH")
    power = POWERS[quantity]
    label =  "" if power == 1 else str(power)
    if label and not unit.endswith(label):
        _deny("DIMENSION_MISMATCH")
    root = unit if not label else unit[:-1]
    if root not in LENGTH_FACTORS:
        _deny("DIMENSION_MISMATCH")
    return v * LENGTH_FACTORS[root]**power


def display(value, quantity, settings):
    """Format independent views of canonical geometry; report exact display error.

    For a symbolic area/volume represented as (constant, pi coefficient), keep
    both exact terms in the selected display unit when pi is nonzero. The
    engineering source remains in canonical base units; no float approximation
    of pi is made. A zero coefficient is formatted exactly as rational input.
    """
    chosen = _views(profile(settings), quantity)
    symbolic = type(value) is tuple
    if symbolic:
        if quantity not in ("area", "volume") or len(value) != 2:
            _deny("DIMENSION_MISMATCH")
        v, c = map(_fraction, value)
    else:
        v, c = _fraction(value), Fraction(0)
    if quantity == "angle" and v.denominator != 1:
        _deny("DIMENSION_MISMATCH")
    result = []
    for view in chosen:
        unit = view["unit"]
        factor = convert(1, unit, quantity)
        warnings = []
        if c:
            a, b = v / factor, c / factor
            shown = {"constant": ratio(a), "pi": ratio(b)}
            msg = f"{a} {'-' if b < 0 else '+'} {abs(b)}*pi {unit}"
            delta = Fraction(0)
        else:
            subdivisions = view["denominator"] or 10**view["places"]
            ticks = _rounded_count(v * subdivisions / factor)
            physical = ticks * factor / subdivisions
            delta = physical - v
            shown = ratio(physical)
            rendered = (_mixed(ticks, subdivisions) if view["denominator"]
                        else _decimal(ticks, view["places"]))
            msg = ("~" if delta else "") + rendered + " " + unit
            if v and abs(delta)*2 >= abs(v):
                warnings.append("tight-display")
            if v and not ticks:
                warnings.insert(0,"nonzero-before-rounding")
                if quantity == "length":
                    fallback = _exact_mm(v)
                else:
                    power = POWERS[quantity]
                    fallback = f"{v / LENGTH_FACTORS['mm']**power} mm{power}"
                msg += " (exact " + fallback + "; nonzero-before-rounding)"
        result.append(dict(suffix=view["suffix"],unit=unit,text=msg,displayed=shown,
                           error=ratio(delta),absolute_error=ratio(abs(delta)),
                           approximate=bool(delta),warnings=warnings))
    return result
