"""Configuración desde variables de entorno. Sin valores por defecto para lo que protege datos."""
import os
from dataclasses import dataclass
from pathlib import Path

from electricos.flujo.almacen import Almacen, AlmacenLocal, AlmacenS3


@dataclass(frozen=True)
class Config:
    base_datos: str
    almacen: Almacen
    cookie_segura: bool = True
    max_mb: int = 100
    web: Path | None = None
    # Crea la primera cuenta desde la web. Deja de servir en cuanto existe una.
    invitacion_inicial: str | None = None
    # El asistente. Sin él, la web no ofrece pedir cambios con palabras.
    hermes_url: str | None = None
    hermes_clave: str | None = None
    # Para recuperar la clave por correo. Sin ellos, la web no lo ofrece. `url` nunca sale de la petición.
    url: str | None = None
    correo_clave: str | None = None
    correo_de: str | None = None


def _exigir(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise SystemExit(f"Falta la variable {nombre}")
    return valor


def desde_entorno() -> Config:
    if os.environ.get("ELECTRICOS_S3_BUCKET"):
        almacen = AlmacenS3(os.environ["ELECTRICOS_S3_BUCKET"], endpoint_url=_exigir("ELECTRICOS_S3_ENDPOINT"),
                            region_name=os.environ.get("ELECTRICOS_S3_REGION", "auto"),
                            aws_access_key_id=_exigir("ELECTRICOS_S3_ACCESS_KEY_ID"),
                            aws_secret_access_key=_exigir("ELECTRICOS_S3_SECRET_ACCESS_KEY"))
    else:
        almacen = AlmacenLocal(Path(_exigir("ELECTRICOS_ALMACEN")))
    web = os.environ.get("ELECTRICOS_WEB")
    inicial = os.environ.get("ELECTRICOS_INVITACION_INICIAL") or None
    if inicial and len(inicial) < 32:
        raise SystemExit("ELECTRICOS_INVITACION_INICIAL necesita al menos 32 caracteres al azar")
    hermes = os.environ.get("ELECTRICOS_HERMES_URL") or None
    correo = os.environ.get("ELECTRICOS_CORREO_CLAVE") or None
    dominio = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    url = os.environ.get("ELECTRICOS_URL") or (f"https://{dominio}" if dominio else None)
    if correo and not url:
        raise SystemExit("Falta la variable ELECTRICOS_URL")
    return Config(base_datos=_exigir("DATABASE_URL"), almacen=almacen,
                  cookie_segura=os.environ.get("ELECTRICOS_COOKIE_INSEGURA") != "1",  # solo para http local
                  max_mb=int(os.environ.get("ELECTRICOS_MAX_MB", "100")), web=Path(web) if web else None, invitacion_inicial=inicial,
                  hermes_url=hermes, hermes_clave=_exigir("ELECTRICOS_HERMES_CLAVE") if hermes else None,
                  url=url and url.rstrip("/"), correo_clave=correo, correo_de=_exigir("ELECTRICOS_CORREO_DE") if correo else None)
