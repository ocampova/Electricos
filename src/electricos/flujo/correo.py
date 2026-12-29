"""Envío de correos con Resend. Solo para la clave: nunca lleva datos de proyectos."""
import json
import urllib.request

from electricos.config import Config

API = "https://api.resend.com/emails"
ESPERA_S = 15


def enviar(cfg: Config, para: str, asunto: str, texto: str) -> None:
    """Lanza OSError si no se pudo entregar al servicio."""
    peticion = urllib.request.Request(
        API, json.dumps({"from": cfg.correo_de, "to": [para], "subject": asunto, "text": texto}).encode(),
        {"Authorization": f"Bearer {cfg.correo_clave}", "Content-Type": "application/json", "User-Agent": "electricos"})
    with urllib.request.urlopen(peticion, timeout=ESPERA_S) as r:
        r.read()
