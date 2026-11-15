"""Analytic features for validated, low-degree polynomial graphs."""

from __future__ import annotations

import math

import sympy as sp

from app.services.stem_visual.templates.extended_graph import parse_graph_expression


def polynomial_features(
    expression: str,
    interval: tuple[float, float] | None = None,
    second_expression: str | None = None,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    """Return stationary points and intersections, without student-facing labels."""
    parse_graph_expression(expression)
    if second_expression is not None:
        parse_graph_expression(second_expression)
    x = sp.Symbol("x", real=True)
    function = sp.sympify(expression, locals={"x": x})
    try:
        polynomial = sp.Poly(function, x)
        if polynomial.degree() > 4:
            return (), ()
    except sp.PolynomialError:
        return (), ()

    def roots_of(poly: sp.Poly) -> tuple[float, ...]:
        roots: list[float] = []
        for root in sp.nroots(poly, maxsteps=100):
            if abs(float(sp.im(root))) > 1e-8:
                continue
            value = float(sp.re(root))
            if (
                interval is not None
                and not interval[0] - 1e-8 <= value <= interval[1] + 1e-8
            ):
                continue
            if not any(math.isclose(value, old, abs_tol=1e-7) for old in roots):
                roots.append(value)
        return tuple(sorted(roots))

    critical = tuple(
        (root, float(function.subs(x, root))) for root in roots_of(polynomial.diff())
    )
    intersections: tuple[tuple[float, float], ...] = ()
    if second_expression is not None:
        second = sp.sympify(second_expression, locals={"x": x})
        try:
            difference = sp.Poly(function - second, x)
            intersections = tuple(
                (root, float(function.subs(x, root))) for root in roots_of(difference)
            )
        except sp.PolynomialError:
            pass
    return critical, intersections


def rational_features(
    expression: str,
) -> tuple[
    tuple[tuple[float, float], ...], tuple[float, ...], tuple[float, float] | None
]:
    """Find removable holes, real poles and a linear asymptote algebraically."""
    parse_graph_expression(expression)
    x = sp.Symbol("x", real=True)
    raw = sp.sympify(expression, locals={"x": x})
    numerator, denominator = sp.fraction(sp.together(raw))
    try:
        den_poly = sp.Poly(denominator, x)
    except sp.PolynomialError:
        return (), (), None
    if den_poly.degree() < 1 or den_poly.degree() > 4:
        return (), (), None
    holes: list[tuple[float, float]] = []
    poles: list[float] = []
    for root in sp.solve(denominator, x):
        if root.is_real is not True:
            continue
        at = float(root)
        limit = sp.limit(raw, x, root)
        if limit.is_finite:
            holes.append((at, float(limit)))
        else:
            poles.append(at)
    cancelled = sp.cancel(raw)
    num_reduced, den_reduced = sp.fraction(cancelled)
    asymptote: tuple[float, float] | None = None
    try:
        quotient, remainder = sp.div(sp.Poly(num_reduced, x), sp.Poly(den_reduced, x))
        if remainder.as_expr() != 0 and quotient.degree() <= 1:
            asymptote = (
                float(quotient.coeff_monomial(x)),
                float(quotient.coeff_monomial(1)),
            )
    except sp.PolynomialError:
        pass
    return tuple(holes), tuple(poles), asymptote


def polynomial_derivative_features(
    expression: str, at: float | None = None
) -> tuple[float | None, tuple[float, ...]]:
    """Return slope at x and real inflection abscissas for a polynomial."""
    parse_graph_expression(expression)
    x = sp.Symbol("x", real=True)
    try:
        polynomial = sp.Poly(sp.sympify(expression, locals={"x": x}), x)
        if polynomial.degree() > 4:
            return None, ()
    except sp.PolynomialError:
        return None, ()
    slope = float(polynomial.diff().eval(at)) if at is not None else None
    second = polynomial.diff().diff()
    if second.is_zero:
        return slope, ()
    roots = []
    for root in sp.nroots(second, maxsteps=100):
        if abs(float(sp.im(root))) < 1e-8:
            roots.append(float(sp.re(root)))
    return slope, tuple(sorted(roots))
