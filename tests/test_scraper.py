from pathlib import Path

import pytest

from app.scraper import ParserError, parse_registros


FIXTURES = Path(__file__).parent / "fixtures"


def test_fixture_v0727() -> None:
    registros = parse_registros((FIXTURES / "siiau_V0727.html").read_text(encoding="ISO-8859-1"))
    assert len(registros) == 5
    first = registros[0]
    assert first.nrc == "279088"
    assert first.clave == "V0727"
    assert first.materia == "CONTROL DE PROYECTOS"
    assert first.sec == "D01"
    assert (first.cr, first.cup_total, first.dis) == (8, 20, 20)
    assert first.horarios
    assert first.profesor == "DIAZ GONZALEZ, JOSE LUIS"


def test_multiple_schedules_and_professor() -> None:
    registros = parse_registros((FIXTURES / "siiau_V0726.html").read_text(encoding="ISO-8859-1"))
    first = registros[0]
    assert len(first.horarios) == 2
    assert (first.cr, first.cup_total, first.dis) == (8, 40, 1)


def test_empty_response() -> None:
    assert parse_registros("<html><body>No hay registros</body></html>") == []


def test_parser_error_for_bad_candidates() -> None:
    html = "<table><tr><td>279088</td><td>V0727</td><td>D01</td><td>x</td></tr></table>"
    with pytest.raises(ParserError):
        parse_registros(html)
