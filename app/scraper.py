from __future__ import annotations

import asyncio
import random
import re
from typing import Iterable

import httpx
from bs4 import BeautifulSoup

from .models import Registro


NRC_RE = re.compile(r"^\d{5,6}$")
CLAVE_RE = re.compile(r"^[A-Z]{1,2}\d{3,4}$")
SEC_RE = re.compile(r"^[A-Z]\d{2}$")
HORARIO_RE = re.compile(
    r"(\d{4}-\d{4})\s*\|\s*([LMIJVS.\s]{6,20}?)\s*\|\s*(\S+)\s*\|\s*(\S+)\s*\|\s*(\d{2}/\d{2}/\d{2})\s*-\s*(\d{2}/\d{2}/\d{2})"
)
PROFESOR_RE = re.compile(
    r"\|\s*\d{2}\s*\|\s*([A-ZÑÁÉÍÓÚ][A-ZÑÁÉÍÓÚ .,'-]{4,60})\s*\|"
)


class FetchError(RuntimeError):
    pass


class ParserError(RuntimeError):
    pass


def normalize_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def parse_leaf_tokens(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    tokens: list[str] = []
    for td in soup.find_all("td"):
        if td.find(["td", "table"]):
            continue
        text = normalize_text(td.get_text(" ", strip=True))
        if text:
            tokens.append(text)
    return tokens


def parse_registros(html: str) -> list[Registro]:
    tokens = parse_leaf_tokens(html)
    candidates = [i for i, token in enumerate(tokens) if NRC_RE.fullmatch(token)]
    if not candidates:
        return []

    records: list[Registro] = []
    starts: list[int] = []
    for i, token in enumerate(tokens):
        if NRC_RE.fullmatch(token):
            if i + 1 < len(tokens) and CLAVE_RE.fullmatch(tokens[i + 1]):
                starts.append(i)
    if not starts:
        raise ParserError("Hay NRC candidatos pero no hay registros completos")

    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(tokens)
        seg = tokens[start:end]
        nrc = seg[0]
        clave = seg[1]

        sec_index = next((i for i, token in enumerate(seg[2:], start=2) if SEC_RE.fullmatch(token)), None)
        if sec_index is None:
            raise ParserError(f"Registro {nrc} sin seccion valida")
        materia = " ".join(seg[2:sec_index])
        numeric = seg[sec_index + 1:sec_index + 4]
        if len(numeric) != 3:
            raise ParserError(f"Registro {nrc} sin cr/cup/dis completos")
        if not all(value.isdigit() for value in numeric):
            raise ParserError(f"Registro {nrc} tiene cr/cup/dis no numericos")
        cr, cup_total, dis = (int(value) for value in numeric)

        joined = " | ".join(seg)
        horarios: list[str] = []
        for match in HORARIO_RE.finditer(joined):
            horarios.append(
                f"{match.group(1)} | {normalize_text(match.group(2))} | "
                f"{match.group(3)} | {match.group(4)} | "
                f"{match.group(5)}-{match.group(6)}"
            )

        profesores: list[str] = []
        for match in PROFESOR_RE.finditer(joined + " |"):
            profesor = normalize_text(match.group(1)).strip(" ,")
            if profesor and profesor not in profesores:
                profesores.append(profesor)

        records.append(
            Registro(
                nrc=nrc,
                clave=clave,
                materia=materia,
                sec=seg[sec_index],
                cr=cr,
                cup_total=cup_total,
                dis=dis,
                horarios=tuple(horarios),
                profesor="; ".join(profesores) if profesores else None,
            )
        )
    return records


class SIIAUScraper:
    def __init__(
        self,
        client: httpx.AsyncClient,
        ciclo: str,
        centro: str,
        jitter_min: float = 1.5,
        jitter_max: float = 3.5,
    ) -> None:
        self.client = client
        self.ciclo = ciclo
        self.centro = centro
        self.jitter_min = jitter_min
        self.jitter_max = jitter_max

    async def fetch_clave(self, clave: str) -> list[Registro]:
        url = "http://consulta.siiau.udg.mx/wco/sspseca.consulta_oferta"
        for attempt in range(3):
            try:
                response = await self.client.get(
                    url,
                    params={"ciclop": self.ciclo, "cup": self.centro, "crsep": clave},
                )
                if 400 <= response.status_code < 500:
                    raise FetchError(f"HTTP {response.status_code} para {clave}")
                if response.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"HTTP {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                return parse_registros(response.content.decode("ISO-8859-1"))
            except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                if attempt == 2:
                    raise FetchError(f"Fallo consultando {clave}: {exc}") from exc
                await asyncio.sleep((1 << attempt) + random.uniform(0, 0.5))
        raise FetchError(f"Fallo consultando {clave}")

    async def fetch_many(self, claves: Iterable[str]) -> dict[str, list[Registro]]:
        result: dict[str, list[Registro]] = {}
        clave_list = list(claves)
        for index, clave in enumerate(clave_list):
            result[clave] = await self.fetch_clave(clave)
            if index + 1 < len(clave_list):
                await asyncio.sleep(random.uniform(self.jitter_min, self.jitter_max))
        return result
