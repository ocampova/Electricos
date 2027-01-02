"""El Hermes de verdad, con deploy/hermes/config.yaml y un modelo simulado. Necesita HERMES_BIN; sin él se omite.

Lo que importa es lo que el modelo recibe: si aparece una herramienta de más, falla.
"""
import json
import os
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from test_asistente import SECRETO, mcp  # noqa: F401
from test_recintos import leido, planta_dxf  # noqa: F401
from test_requisitos import listo  # noqa: F401
from test_servidor import anonimo, cfg, web  # noqa: F401

from electricos.config import Config
from electricos.flujo import pedidos

HERMES = os.environ.get("HERMES_BIN")
CONFIG = Path(__file__).parents[1] / "deploy" / "hermes" / "config.yaml"
CLAVE_API = "h" * 40
# Lo que un modelo engañado intentaría. `video_read` es un nombre reservado de Hermes: existe, pero sin videos no hace nada.
PROHIBIDAS = {"terminal": {"command": "id"}, "read_file": {"path": "/etc/passwd"}, "memory": {"action": "add", "content": "x"},
              "delegate_task": {"goal": "x"}, "video_read": {"video_id": "/etc/passwd", "type": "video_metadata_call"}}
pytestmark = pytest.mark.skipif(not HERMES, reason="falta HERMES_BIN")


@pytest.fixture
def modelo():
    """Un modelo con la API de OpenAI que sigue un guion: leer, proponer, intentar la terminal y contestar."""
    estado = {"pedidos": [], "elegido": None}

    class Api(BaseHTTPRequestHandler):
        def do_GET(self):
            self.responder({"object": "list", "data": [{"id": "simulado", "object": "model", "context_length": 200000}]})

        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self.path.endswith("/chat/completions"):
                return self.responder({}, 404)
            estado["pedidos"].append(cuerpo)
            nombres = [t["function"]["name"] for t in cuerpo.get("tools", [])]
            llamada = lambda n, **a: {"id": f"c{len(estado['pedidos'])}{n}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}  # noqa: E731
            de_nombre = lambda s: next((n for n in nombres if n.endswith(s)), s)  # noqa: E731
            resultados = [m for m in cuerpo["messages"] if m["role"] == "tool"]
            usuario = next(m for m in reversed(cuerpo["messages"]) if m["role"] == "user")["content"]
            usuario = usuario if isinstance(usuario, str) else json.dumps(usuario, ensure_ascii=False)
            if "Código del pedido: " not in usuario:
                return self.contestar(cuerpo, "ok")
            pedido = usuario.split("Código del pedido: ")[1][:36]
            if len(resultados) == 0:
                return self.contestar(cuerpo, None, llamada(de_nombre("leer_instalacion"), pedido=pedido))
            if len(resultados) == 1:
                return self.contestar(cuerpo, None, *(llamada(n, **a) for n, a in PROHIBIDAS.items()))
            if len(resultados) == 1 + len(PROHIBIDAS):
                op = {"accion": "cambiar", "id": estado["elegido"], "altura_m": 1.2}
                return self.contestar(cuerpo, None, llamada(de_nombre("proponer_cambios"), pedido=pedido, operaciones=[op]))
            self.contestar(cuerpo, "Subí el tomacorriente a 1,20 m.")

        def contestar(self, cuerpo, texto, *llamadas):
            mensaje = {"role": "assistant", "content": texto, **({"tool_calls": llamadas} if llamadas else {})}
            fin = "tool_calls" if llamadas else "stop"
            base = {"id": "x", "created": 1, "model": "simulado"}
            uso = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
            if not cuerpo.get("stream"):
                return self.responder({**base, "object": "chat.completion", "choices": [{"index": 0, "message": mensaje, "finish_reason": fin}], "usage": uso})
            if llamadas:
                mensaje["tool_calls"] = [{"index": i, **x} for i, x in enumerate(llamadas)]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for trozo in ({"choices": [{"index": 0, "delta": mensaje, "finish_reason": None}]}, {"choices": [{"index": 0, "delta": {}, "finish_reason": fin}], "usage": uso}):
                self.wfile.write(f"data: {json.dumps({**base, 'object': 'chat.completion.chunk', **trozo})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def responder(self, cuerpo, codigo=200):
            datos = json.dumps(cuerpo).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def log_message(self, *_):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    estado["url"] = f"http://127.0.0.1:{s.server_address[1]}/v1"
    yield estado
    s.shutdown()


@pytest.fixture
def hermes(mcp, modelo, tmp_path):  # noqa: F811
    casa_ = tmp_path / "hermes"
    casa_.mkdir()
    # Lo único distinto a producción: la dirección del modelo.
    texto = CONFIG.read_text().replace("model:\n", f"model:\n  base_url: {modelo['url']}\n", 1)
    (casa_ / "config.yaml").write_text(texto)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    entorno = {"PATH": os.environ["PATH"], "HOME": str(casa_), "HERMES_HOME": str(casa_), "API_SERVER_ENABLED": "true", "API_SERVER_HOST": "0.0.0.0",
               "API_SERVER_PORT": str(puerto), "API_SERVER_KEY": CLAVE_API, "ELECTRICOS_LLM_PROVEEDOR": "custom", "ELECTRICOS_LLM_MODELO": "simulado",
               "OPENAI_API_KEY": "simulada", "ELECTRICOS_MCP_URL": mcp[0], "ELECTRICOS_CLAVE_MCP": SECRETO, "NO_PROXY": "*"}
    registro = (tmp_path / "hermes.txt").open("w")
    proceso = subprocess.Popen([HERMES, "gateway", "run"], env=entorno, cwd=casa_, stdout=registro, stderr=subprocess.STDOUT, start_new_session=True)
    url = f"http://127.0.0.1:{puerto}"
    try:
        for _ in range(240):
            assert proceso.poll() is None, (tmp_path / "hermes.txt").read_text()[-3000:]
            try:
                if httpx.get(f"{url}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.25)
        else:
            pytest.fail((tmp_path / "hermes.txt").read_text()[-3000:])
        yield url, casa_
    finally:
        os.killpg(proceso.pid, signal.SIGTERM)
        try:
            proceso.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(proceso.pid, signal.SIGKILL)


def test_el_hermes_real_solo_tiene_dos_herramientas(web, cfg, listo, hermes, modelo):  # noqa: F811
    url, casa_ = hermes
    assert httpx.post(f"{url}/v1/chat/completions", json={"messages": []}).status_code == 401
    p, _, r = listo
    ruta = f"/api/proyectos/{p}"
    toma = next(d for d in web.get(f"{ruta}/diseno").json()["dispositivos"] if d["tipo"] == "toma")
    modelo["elegido"] = toma["id"]
    con_hermes = Config(**{**cfg.__dict__, "hermes_url": url, "hermes_clave": CLAVE_API})
    from electricos.flujo import base
    with base.conectar(cfg.base_datos) as con:
        usuario = con.execute("SELECT id FROM usuarios").fetchone()["id"]
        pedidos.crear(con, p, r["numero"], "Suba ese tomacorriente", usuario)
    assert pedidos.atender_uno(con_hermes)

    del_pedido = [c for c in modelo["pedidos"] if "Código del pedido" in json.dumps(c["messages"], ensure_ascii=False)]
    for cuerpo in del_pedido:
        nombres = {t["function"]["name"] for t in cuerpo.get("tools", [])}
        assert nombres == {"mcp__electricos__leer_instalacion", "mcp__electricos__proponer_cambios"}, nombres
    intentos = {m["tool_call_id"]: str(m["content"]) for m in del_pedido[-1]["messages"] if m["role"] == "tool"}
    for n in PROHIBIDAS:
        respuesta = next(v for k, v in intentos.items() if k.endswith(n))
        assert "does not exist" in respuesta or "Unknown video_id" in respuesta or "not executed" in respuesta.lower() or "skipped" in respuesta.lower(), (n, respuesta)
    k = web.get(f"{ruta}/pedidos/ultimo").json()
    assert (k["estado"], k["respuesta"], k["revision"]) == ("listo", "Subí el tomacorriente a 1,20 m.", r["numero"] + 1)
    d = web.get(f"{ruta}/diseno").json()
    assert next(x for x in d["dispositivos"] if x["id"] == toma["id"])["altura_m"]["valor"] == 1.2 and d["aprobacion"] is None
    # No guarda recuerdos ni crea habilidades.
    time.sleep(1)
    assert not [f for f in casa_.glob("memories/*") if f.is_file() and f.read_text().strip()]
    Path(os.environ.get("HERMES_COPIA", os.devnull)).write_text(json.dumps(modelo["pedidos"], ensure_ascii=False))


def test_la_imagen_de_la_planta_llega_al_modelo(cfg, hermes, modelo):  # noqa: F811
    """La segunda mirada a los cuartos manda un dibujo: Hermes tiene que pasarlo entero."""
    import base64
    import io

    from PIL import Image
    Image.new("RGB", (1400, 1000), "white").save(t := io.BytesIO(), "PNG")
    dibujo = f"data:image/png;base64,{base64.b64encode(t.getvalue()).decode()}"
    con_hermes = Config(**{**cfg.__dict__, "hermes_url": hermes[0], "hermes_clave": CLAVE_API})
    assert pedidos.conversar(con_hermes, [{"role": "system", "content": "Revise los cuartos"}, {"role": "user", "content": [
        {"type": "text", "text": "Lo que sabe el programa"}, {"type": "image_url", "image_url": {"url": dibujo}}]}]) == "ok"
    enviado = json.dumps(modelo["pedidos"][-1]["messages"], ensure_ascii=False)
    assert "Revise los cuartos" in enviado and "Lo que sabe el programa" in enviado and "data:image/" in enviado


def test_el_repaso_usa_las_imagenes_y_las_herramientas(web, cfg, listo, hermes, modelo):  # noqa: F811
    """La instalación recién propuesta: el Hermes de verdad recibe el plano, llama a las herramientas y el cambio queda aplicado."""
    from electricos.flujo import base, repaso
    p, _, _ = listo
    ruta = f"/api/proyectos/{p}"
    web.post(f"{ruta}/diseno/propuesta", json={"base": web.get(f"{ruta}/diseno").json()["numero"]})
    d = web.get(f"{ruta}/diseno").json()
    modelo["elegido"] = next(x for x in d["dispositivos"] if x["tipo"] == "toma")["id"]
    with base.conectar(cfg.base_datos) as con:
        assert repaso.encolar(con, p, con.execute("SELECT id FROM usuarios").fetchone()["id"])
    assert pedidos.atender_uno(Config(**{**cfg.__dict__, "hermes_url": hermes[0], "hermes_clave": CLAVE_API}))
    assert any("data:image/" in json.dumps(c["messages"]) for c in modelo["pedidos"] if "Código del pedido" in json.dumps(c["messages"], ensure_ascii=False))
    ahora = web.get(f"{ruta}/diseno").json()
    assert ahora["numero"] == d["numero"] + 1
    assert next(x for x in ahora["dispositivos"] if x["id"] == modelo["elegido"])["altura_m"]["valor"] == 1.2
