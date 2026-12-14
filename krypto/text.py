"""Dansk talformat til log og status."""


def num(n, d=1):
    s = f"{float(n):,.{d}f}"
    return s.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def usd(n, d=2):
    sign = "-" if float(n) < 0 else ""
    return sign + "$" + num(abs(float(n)), d)


def pct(n, d=1):
    v = float(n)
    sign = "+" if v > 0 else ""
    return sign + num(v, d) + "%"
