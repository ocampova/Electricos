"""Las dos únicas herramientas del asistente. Va en un servicio aparte, sin dominio público y con su propio rol en la base."""
import hmac
import os
import socket
from contextlib import contextmanager
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from psycopg_pool import ConnectionPool
from starlette.responses import JSONResponse

from electricos.config import _exigir
from electricos.diseno.cambios import Operacion
from electricos.flujo import pedidos
from electricos.flujo.base import CONEXION, esperar_base

HERRAMIENTAS = ("leer_instalacion", "proponer_cambios")


def crear_app(url: str, clave: str):
    if len(clave) < 32:
        raise SystemExit("ELECTRICOS_CLAVE_MCP necesita al menos 32 caracteres")
    pool = ConnectionPool(url, min_size=0, max_size=4, open=True, kwargs=CONEXION, check=ConnectionPool.check_connection)
    servidor = MCPServer("electricos")

    @contextmanager
    def conexion():
        try:
            with pool.connection() as con:
                yield con
        except pedidos.PedidoCerrado as e:
            raise ToolError(str(e)) from e

    @servidor.tool(annotations=ToolAnnotations(read_only_hint=True), structured_output=False)
    def leer_instalacion(pedido: UUID) -> dict:
        """Los cuartos, muebles, circuitos y dispositivos de la casa del pedido, con los avisos que tiene ahora."""
        with conexion() as con:
            return pedidos.leer(con, str(pedido))

    @servidor.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False), structured_output=False)
    def proponer_cambios(pedido: UUID, operaciones: list[Operacion]) -> dict:
        """Comprueba y anota todos los cambios del pedido. Reemplaza lo anotado antes. Una persona los revisa después."""
        with conexion() as con:
            return pedidos.proponer(con, str(pedido), operaciones)

    app = servidor.streamable_http_app(json_response=True, stateless_http=True, max_request_body_size=500_000,
                                       transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))  # la clave ya cierra el paso

    async def con_clave(scope, receive, send):
        if scope["type"] == "http":
            cabecera = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(cabecera, f"Bearer {clave}".encode()):
                return await JSONResponse({"detail": "No autorizado"}, 401)(scope, receive, send)
        await app(scope, receive, send)
    return con_clave


def servir() -> None:
    import uvicorn
    url = _exigir("DATABASE_URL")
    esperar_base(url, migrada=True)
    app = crear_app(url, _exigir("ELECTRICOS_CLAVE_MCP"))
    # La red privada de Railway puede usar IPv6; en otros equipos quizá no exista.
    doble = socket.has_dualstack_ipv6()
    canal = socket.create_server(("", int(os.environ.get("PORT", "8001"))), family=socket.AF_INET6 if doble else socket.AF_INET, dualstack_ipv6=doble)
    uvicorn.Server(uvicorn.Config(app, server_header=False, log_level="warning")).run(sockets=[canal])
