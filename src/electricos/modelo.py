"""Modelo del proyecto y de las reglas: única definición del contrato JSON.

`esquema/*.schema.json` se genera desde aquí con `electricos esquema`.
"""
import json
from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]
Texto = Annotated[str, StringConstraints(min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Handle = Annotated[str, StringConstraints(pattern=r"^[0-9A-F]+$")]
Positivo = Annotated[float, Field(gt=0)]
NoNegativo = Annotated[float, Field(ge=0)]
Proporcion = Annotated[float, Field(gt=0, le=1)]
Tension = Literal[120, 240]
Confianza = Annotated[float, Field(ge=0, le=1)]
Punto = tuple[float, float]  # metros, en el sistema de coordenadas del nivel


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    @classmethod
    def desde_json(cls, texto: str | bytes) -> Self:
        return cls.model_validate_json(texto)


def _si(condicion: dict, entonces: dict, si_no: dict | None = None) -> dict:
    regla = {"if": {"properties": condicion}, "then": entonces}
    return {**regla, "else": si_no} if si_no else regla


class Dato[T](Modelo):
    """Valor de entrada con su procedencia. Sin valor, el estado solo puede ser "revisar"."""

    model_config = ConfigDict(json_schema_extra=_si({"valor": {"type": "null"}},
                                                    {"properties": {"estado": {"const": "revisar"}}}))
    valor: T | None
    estado: Literal["confirmado", "detectado", "propuesto", "revisar"]
    origen: Texto
    confianza: Confianza | None = None

    @classmethod
    def model_parametrized_name(cls, params: tuple[type[Any], ...]) -> str:
        """Nombres legibles en el esquema JSON."""
        nombres = [(Positivo, "positivo"), (NoNegativo, "no_negativo"), (Proporcion, "proporcion"),
                   (Tension, "tension"), (str, "texto"), (bool, "si_no"), (float, "numero")]
        return "Dato_" + next((n for t, n in nombres if t is params[0]), str(params[0]))

    @model_validator(mode="after")
    def _vacio_es_revisar(self) -> Self:
        if self.valor is None and self.estado != "revisar":
            raise ValueError("un dato sin valor solo puede estar en 'revisar'")
        return self


class Resultado(Modelo):
    """Valor calculado. "aprobado" significa que sus reglas están aprobadas, no que el plano lo esté."""

    model_config = ConfigDict(json_schema_extra=_si(
        {"estado": {"const": "aprobado"}},
        {"properties": {"valor": {"not": {"type": "null"}}, "reglas": {"minItems": 1}}},
        {"required": ["motivo"], "properties": {"motivo": {"type": "string"}}}))
    valor: float | int | str | bool | None
    estado: Literal["aprobado", "revisar"]
    reglas: list[Texto]
    motivo: Texto | None = None

    @model_validator(mode="after")
    def _coherente(self) -> Self:
        if self.estado == "aprobado" and (self.valor is None or not self.reglas):
            raise ValueError("un resultado aprobado necesita valor y reglas")
        if self.estado == "revisar" and self.motivo is None:
            raise ValueError("un resultado en 'revisar' necesita motivo")
        return self


class Procedencia(Modelo):
    """De dónde salió un elemento y a qué entidades del archivo original corresponde."""

    origen: Literal["detectado", "propuesto", "ingeniero"]
    confianza: Confianza | None
    metodo: Texto
    handles: list[Handle] = []


class Archivo(Modelo):
    id: Id
    rol: Literal["arquitectonico", "electrico_historico", "corregido"]
    formato: Literal["dwg", "dxf"]
    sha256: Sha256


class Nivel(Modelo):
    id: Id
    archivo_id: Id
    nombre: Texto
    espacio: Texto = Field(description="'model' o el nombre de la lámina.")
    region: tuple[Punto, Punto] | None = Field(
        description="Rectángulo del nivel en unidades del archivo; null si ocupa todo el espacio.")
    metros_por_unidad: Dato[Positivo]
    origen_archivo: Punto
    rotacion_grados: float


class _Elemento(Modelo):
    id: Id
    nivel_id: Id
    procedencia: Procedencia


UNA_VIVIENDA = Dato[str](valor=None, estado="revisar", origen="una sola vivienda")


class Recinto(_Elemento):
    tipo: Dato[str]
    exterior: Dato[bool]
    poligono: list[Punto] = Field(min_length=3)
    unidad: Dato[Annotated[str, StringConstraints(pattern=r"^([A-Z]|SC)$")]] = Field(
        default=UNA_VIVIENDA, description="El apartamento, con una letra; SC si es de todos. null en una casa.")


class Abertura(_Elemento):
    tipo: Literal["puerta", "ventana", "vano"]
    extremos: tuple[Punto, Punto]
    recintos: list[Id] = Field(max_length=2)
    bisagra: Punto | None


class Mueble(_Elemento):
    recinto_id: Id | None
    tipo: Texto
    posicion: Punto
    rotacion_grados: float


class Dispositivo(_Elemento):
    recinto_id: Id | None
    tipo: Texto
    existente: bool
    posicion: Punto
    rotacion_grados: float
    altura_m: Dato[NoNegativo]
    circuito_id: Id | None
    controla: list[Id] = Field(description="Para apagadores: luminarias que controlan.")


class Tablero(Modelo):
    id: Id
    nivel_id: Id
    posicion: Punto | None
    alimentado_por: Id | None = Field(description="null si lo alimenta la acometida.")
    longitud_alimentador_m: Dato[Positivo]
    con_neutro: Dato[bool]
    rotacion_grados: float = 0


Uso = Literal["general", "iluminacion", "humo", "tomas-cocina", "bano", "lavanderia", "cocina", "calentador", "secadora", "fijo", "incluida", "climatizacion", "motor", "exteriores", "prevista"]


class Circuito(Modelo):
    model_config = ConfigDict(json_schema_extra=_si(
        {"volts": {"const": 240}},
        {"properties": {"fases": {"minItems": 2, "prefixItems": [{"const": "A"}, {"const": "B"}]}}},
        {"properties": {"fases": {"maxItems": 1}}}))
    id: Id
    tablero_id: Id
    descripcion: Texto
    carga_w: Dato[Positivo]
    volts: Tension
    fases: list[Literal["A", "B"]] = Field(min_length=1, max_length=2)
    con_neutro: Dato[bool]
    continua: Dato[bool]
    longitud_m: Dato[Positivo]
    uso: Uso | None = Field(default=None, description="Cómo cuenta en la demanda; null cuenta completo. 'incluida' y 'exteriores': ya están en los generales. 'prevista': para un equipo futuro, sin carga.")
    equipo_id: Id | None = Field(default=None, description="Equipo de los requisitos que alimenta, o cuál prevista es.")
    posiciones: list[Annotated[int, Field(ge=1)]] = Field(default=[], description="Espacios que ocupa en el tablero.")

    @model_validator(mode="after")
    def _fases_segun_tension(self) -> Self:
        if self.fases not in ([["A", "B"]] if self.volts == 240 else [["A"], ["B"]]):
            raise ValueError("240 V usa las fases A y B; 120 V usa una sola")
        return self


class Servicio(Modelo):
    volts_fase_neutro: Literal[120]
    volts_fase_fase: Literal[240]
    fases: Literal[1]
    hilos: Literal[3]
    corriente_cortocircuito_a: Dato[Positivo]


IGUAL = Dato[str](valor=None, estado="revisar", origen="lo habitual")


class Condiciones(Modelo):
    material_conductor: Dato[str]
    aislamiento: Dato[str]
    temperatura_ambiente_c: Dato[float]
    canalizacion: Dato[str]
    caida_maxima_pct: Dato[Positivo]
    factor_potencia: Dato[Proporcion]
    material_acometida: Dato[str] = Field(default=IGUAL, description="null: aluminio, lo habitual.")
    aislamiento_acometida: Dato[str] = Field(default=IGUAL, description="null: el habitual para su material.")


class Equipo(Modelo):
    id: Id
    tipo: Texto
    recinto_id: Id | None
    carga_w: Dato[Positivo]
    volts: Dato[Tension]
    con_neutro: Dato[bool]


class Requisitos(Modelo):
    servicio: Servicio
    condiciones: Condiciones
    tipo_vivienda: Literal["casa", "apartamento"] = Field(default="casa", description="Un apartamento lleva detectores de humo con circuito propio.")
    equipos: list[Equipo]
    fuera_de_alcance: list[Texto] = Field(
        description="Lo detectado que el piloto no diseña: solar, cargadores, generadores, trifásico.")


class ResultadosCircuito(Modelo):
    corriente_a: Resultado | None = None
    interruptor_a: Resultado | None = None
    calibre_fase: Resultado | None = None
    calibre_neutro: Resultado | None = None
    calibre_tierra: Resultado | None = None
    conductores_totales: Resultado | None = None
    tubo: Resultado | None = None
    caida_pct: Resultado | None = None
    fase_aumentada: Resultado | None = None
    falla_arco: Resultado | None = None


class ResultadosDispositivo(Modelo):
    falla_tierra: Resultado | None = None


class ResultadosTablero(Modelo):
    demanda_w: Resultado | None = None
    corriente_a: Resultado | None = None
    interruptor_a: Resultado | None = None
    calibre_fase: Resultado | None = None
    calibre_neutro: Resultado | None = None
    calibre_tierra: Resultado | None = None
    caida_pct: Resultado | None = None
    capacidad_interruptiva_a: Resultado | None = None
    supresor_sobretensiones: Resultado | None = None
    tubo: Resultado | None = None
    calibre_tierra_equipos: Resultado | None = None  # la que va con la acometida, del interruptor del medidor al tablero


class Resultados(Modelo):
    tableros: dict[str, ResultadosTablero]
    circuitos: dict[str, ResultadosCircuito]
    dispositivos: dict[str, ResultadosDispositivo] = {}


class Validacion(Modelo):
    regla_id: Texto
    regla_version: Annotated[int, Field(ge=1)]
    objeto_id: Id
    resultado: Literal["cumple", "no_cumple", "revisar"]
    motivo: Texto


class Norma(Modelo):
    id: Texto
    edicion: Texto


class Proyecto(Modelo):
    """Fuente de verdad de una revisión.

    Las aprobaciones no van aquí: se guardan en la base de datos, ligadas al hash de la revisión.
    No incluye nombres de personas, direcciones ni número de plano.
    """

    version_esquema: Literal["1.0.0"]
    proyecto_id: Id
    revision: Annotated[int, Field(ge=1)]
    revision_anterior: Annotated[int, Field(ge=1)] | None
    norma: Norma
    archivos: list[Archivo] = Field(min_length=1)
    niveles: list[Nivel] = Field(min_length=1)
    recintos: list[Recinto]
    aberturas: list[Abertura]
    muebles: list[Mueble]
    requisitos: Requisitos
    dispositivos: list[Dispositivo]
    tableros: list[Tablero]
    circuitos: list[Circuito]
    resultados: Resultados
    validaciones: list[Validacion]

    @model_validator(mode="after")
    def _referencias(self) -> Self:
        """Ids únicos por lista y referencias que existen. JSON Schema no puede expresarlo."""
        def ids(nombre: str) -> set[str]:
            lista = [x.id for x in getattr(self, nombre)]
            if len(lista) != len(set(lista)):
                raise ValueError(f"ids repetidos en {nombre}")
            return set(lista)

        archivos, niveles, recintos, tableros, circuitos, dispositivos = map(
            ids, ("archivos", "niveles", "recintos", "tableros", "circuitos", "dispositivos"))
        ids("aberturas"), ids("muebles")

        def exigir(origen: str, valor: str | None, validos: set[str]) -> None:
            if valor is not None and valor not in validos:
                raise ValueError(f"{origen} apunta a '{valor}', que no existe")

        for n in self.niveles:
            exigir(f"nivel {n.id}", n.archivo_id, archivos)
        for x in (*self.recintos, *self.aberturas, *self.muebles, *self.dispositivos, *self.tableros):
            exigir(x.id, x.nivel_id, niveles)
        for a in self.aberturas:
            for r in a.recintos:
                exigir(a.id, r, recintos)
        for x in (*self.muebles, *self.dispositivos, *self.requisitos.equipos):
            exigir(x.id, x.recinto_id, recintos)
        for d in self.dispositivos:
            exigir(d.id, d.circuito_id, circuitos)
            for c in d.controla:
                exigir(d.id, c, dispositivos)
        padres = {t.id: t.alimentado_por for t in self.tableros}
        for t in self.tableros:
            exigir(t.id, t.alimentado_por, tableros)
            visto, actual = {t.id}, t.alimentado_por
            while actual is not None:
                if actual in visto:
                    raise ValueError(f"el tablero {t.id} se alimenta a sí mismo")
                visto.add(actual)
                actual = padres.get(actual)
        for c in self.circuitos:
            exigir(c.id, c.tablero_id, tableros)
        for clave in self.resultados.tableros:
            exigir("resultados", clave, tableros)
        for clave in self.resultados.circuitos:
            exigir("resultados", clave, circuitos)
        for clave in self.resultados.dispositivos:
            exigir("resultados", clave, dispositivos)
        return self


class Regla(Modelo):
    """Regla normativa. La descripción va en palabras propias: no se copia texto de la norma."""

    model_config = ConfigDict(json_schema_extra=_si(
        {"estado": {"const": "aprobada"}},
        {"properties": {"articulo": {"type": "string"}, "aprobada_por": {"type": "string"},
                        "fecha_aprobacion": {"type": "string"}, "pruebas": {"minItems": 1}}},
        {"properties": {"aprobada_por": {"type": "null"}, "fecha_aprobacion": {"type": "null"}}}))
    id: Id
    version: Annotated[int, Field(ge=1)]
    norma: Texto
    edicion: Texto
    articulo: Texto | None
    descripcion: Texto
    parametros: dict[str, Any]
    estado: Literal["borrador", "aprobada"]
    aprobada_por: Texto | None
    fecha_aprobacion: date | None
    pruebas: list[Texto] = Field(description="Ids de los casos que la respaldan.")

    @model_validator(mode="after")
    def _aprobacion_completa(self) -> Self:
        if self.estado == "aprobada" and not (
                self.articulo and self.aprobada_por and self.fecha_aprobacion and self.pruebas):
            raise ValueError("una regla aprobada necesita artículo, responsable, fecha y pruebas")
        if self.estado == "borrador" and (self.aprobada_por or self.fecha_aprobacion):
            raise ValueError("una regla en borrador no lleva datos de aprobación")
        return self


def _esquema(modelo: type[Modelo]) -> dict:
    esquema = modelo.model_json_schema()
    # pydantic nombra las definiciones genéricas con el tipo completo: se usa su título, más corto.
    texto = json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", **esquema})
    for nombre, definicion in esquema.get("$defs", {}).items():
        texto = texto.replace(f'"{nombre}"', f'"{definicion["title"]}"')
        texto = texto.replace(f'"#/$defs/{nombre}"', f'"#/$defs/{definicion["title"]}"')
    return json.loads(texto)


def esquemas() -> dict[str, dict]:
    """Nombre de archivo -> esquema JSON."""
    return {f"{m.__name__.lower()}.schema.json": _esquema(m) for m in (Proyecto, Regla)}
