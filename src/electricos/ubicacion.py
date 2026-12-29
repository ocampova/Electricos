"""Los datos del cajetín y dónde está la casa, que es lo que pide el art. 14.1 del reglamento del CFIA.

Va aparte del JSON del proyecto, que no lleva nombres, direcciones ni número de plano. El asistente nunca la recibe.
"""
import math
import re
from typing import Annotated, Literal

from pydantic import Field

from electricos.modelo import Modelo, Punto

# CRTM05: transversal de Mercator sobre el elipsoide WGS84 (EPSG:5367)
SEMIEJE, APLANAMIENTO = 6378137.0, 1 / 298.257223563
MERIDIANO, FACTOR, FALSO_ESTE = -84.0, 0.9999, 500_000.0

Corto = Annotated[str, Field(min_length=1, max_length=60, pattern=r"\S")]
Metros = Annotated[float, Field(ge=-2000, le=2000)]
Lugar = tuple[Metros, Metros]  # metros desde el centro del croquis, con el norte hacia arriba


class CoordenadaInvalida(ValueError):
    """El mensaje se muestra a la persona."""


class Via(Modelo):
    nombre: Annotated[str, Field(max_length=60)]
    puntos: list[Lugar] = Field(min_length=2, max_length=60)


class Referencia(Modelo):
    nombre: Corto
    punto: Lugar


class Ubicacion(Modelo):
    obra: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")] | None = None  # el nombre del proyecto en el cajetín
    propietario: Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")] | None = None
    cedula: Corto | None = None
    profesional: Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")] | None = None
    carne: Corto | None = None
    provincia: Corto | None = None
    canton: Corto | None = None
    distrito: Corto | None = None
    senas: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")] | None = None
    catastro: Corto | None = None
    finca: Corto | None = None
    coordenadas: Annotated[str, Field(min_length=1, max_length=600)] | None = None
    ancho_m: Literal[100, 200, 400, 1000] = 400
    lote: list[Lugar] = Field(default=[], max_length=60)
    vias: list[Via] = Field(default=[], max_length=60)
    referencias: list[Referencia] = Field(default=[], max_length=40)

    @property
    def crtm05(self) -> tuple[float, float] | None:
        """Este y norte, en metros."""
        return leer_coordenadas(self.coordenadas) if self.coordenadas else None

    @property
    def vacia(self) -> bool:
        """Sin nada que dibujar en la lámina de ubicación; puede tener los datos del cajetín."""
        return not any((self.provincia, self.canton, self.distrito, self.senas, self.coordenadas, self.lote, self.vias, self.referencias))


def a_crtm05(latitud: float, longitud: float) -> tuple[float, float]:
    """Serie de Krüger: exacta al milímetro en todo el país. Las coordenadas del GPS se toman como CR05: difieren en
    centímetros, mucho menos que el error de un mapa."""
    n = APLANAMIENTO / (2 - APLANAMIENTO)
    radio = SEMIEJE / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    alfa = (n / 2 - 2 * n**2 / 3 + 5 * n**3 / 16, 13 * n**2 / 48 - 3 * n**3 / 5, 61 * n**3 / 240)
    fi, dl, k = math.radians(latitud), math.radians(longitud - MERIDIANO), 2 * math.sqrt(n) / (1 + n)
    t = math.sinh(math.atanh(math.sin(fi)) - k * math.atanh(k * math.sin(fi)))
    xi, eta = math.atan2(t, math.cos(dl)), math.atanh(math.sin(dl) / math.hypot(1, t))
    este = eta + sum(a * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, a in enumerate(alfa, 1))
    norte = xi + sum(a * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, a in enumerate(alfa, 1))
    return FALSO_ESTE + FACTOR * radio * este, FACTOR * radio * norte


def leer_coordenadas(texto: str) -> tuple[float, float]:
    """Acepta latitud y longitud, un enlace de Google Maps con el lugar marcado, o este y norte en CRTM05."""
    t = texto.strip()
    if "://" in t or re.match(r"(www\.|maps\.|goo\.gl)", t):
        lugar = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", t) or re.search(r"[?&](?:q|query|ll|destination)=(-?\d+\.\d+)(?:,|%2C)\+?(-?\d+\.\d+)", t, re.I)
        if not lugar:  # el @ del enlace es el centro de la pantalla, no la casa
            raise CoordenadaInvalida("Ese enlace no trae el punto exacto. En el mapa, haga clic derecho sobre la casa y copie los dos números que salen")
        numeros = [float(lugar[1]), float(lugar[2])]
    elif len(g := re.findall(r"(\d+)\s*°\s*(\d+)\s*['′’]\s*(\d+(?:[.,]\d+)?)\s*(?:[\"″”]|'')?\s*([NSEWO])", t, re.I)) == 2:
        numeros = [(float(d) + float(m) / 60 + float(s.replace(",", ".")) / 3600) * (-1 if h.upper() in "SWO" else 1) for d, m, s, h in g]
    else:
        t = re.sub(r"CRTM\s*-?\s*05", "", t, flags=re.I)
        numeros = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", t)]
        if len(numeros) != 2:  # con coma decimal
            numeros = [float(x.replace(",", ".")) for x in re.findall(r"-?\d+(?:[.,]\d+)?", t)]
    if len(numeros) != 2:
        raise CoordenadaInvalida("Escriba las dos coordenadas, por ejemplo: 9.9333, -84.0833")
    a, b = sorted(numeros, key=abs)
    if 5 <= a <= 11.5 and 82 <= abs(b) <= 88:  # el país está al oeste: sin el signo se entiende igual
        este, norte = a_crtm05(a, -abs(b))
    elif 100_000 <= a <= 760_000 and 550_000 <= b <= 1_250_000:
        este, norte = a, b
    else:
        raise CoordenadaInvalida("Esas coordenadas no caen en Costa Rica. Sirven las del mapa (9.9333, -84.0833) o este y norte en CRTM05, no en Lambert")
    return round(este, 2), round(norte, 2)


def centro(u: Ubicacion) -> Punto:
    """El punto del croquis que tiene las coordenadas: el centro del lote, o el del dibujo."""
    if not u.lote:
        return 0.0, 0.0
    xs, ys = zip(*u.lote)
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
