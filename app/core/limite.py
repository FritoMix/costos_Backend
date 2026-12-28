"""
Instancia unica del limitador de peticiones (rate limiting).

Vive aparte para que tanto el arranque de la app (app/main.py) como los
routers (que aplican limites especificos con @limiter.limit) importen la
MISMA instancia, sin crear importaciones circulares entre modulos.

Detras de Nginx, request.client.host es la IP del proxy, no la del
navegador. Si se usara tal cual, todos los usuarios compartirian el mismo
cupo de 120 peticiones por minuto. Por eso se leen X-Real-IP y
X-Forwarded-For, pero SOLO cuando la conexion viene de un proxy de
confianza: cualquiera puede inventar esa cabecera desde Internet.

Las revisiones de salud (/salud, /vivo, /listo) nunca se limitan: un
healthcheck devolviendo 429 haria que el orquestador reinicie una API sana.
"""

import inspect
from ipaddress import ip_address, ip_network

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.requests import Request
from starlette.routing import Match

from app.core.config import settings

# Loopback y redes privadas (RFC 1918). En Docker Compose el proxy Nginx
# llega desde una de estas; una conexion publica directa nunca califica.
_REDES_DE_CONFIANZA = (
    ip_network("127.0.0.0/8"),
    ip_network("::1/128"),
    ip_network("10.0.0.0/8"),
    ip_network("172.16.0.0/12"),
    ip_network("192.168.0.0/16"),
)


# Rutas de revision de estado: no consumen cupo ni devuelven 429 nunca.
RUTAS_SIN_LIMITE = frozenset({"/api/v1/salud", "/api/v1/vivo", "/api/v1/listo"})


def _es_proxy_de_confianza(host: str) -> bool:
    try:
        direccion = ip_address(host)
    except ValueError:
        return False
    return any(direccion in red for red in (*_REDES_DE_CONFIANZA, *settings.redes_proxy_confianza))


def obtener_ip_cliente(request: Request) -> str:
    """
    IP real del cliente para el limite de peticiones.

    Nginx envia X-Real-IP con la IP del navegador. Detras de varios proxies
    (Vercel -> Render, por ejemplo) se recorre X-Forwarded-For de derecha a
    izquierda saltando los proxies de confianza, para quedarse con la primera
    IP externa y no compartir el cupo entre todos los operarios. Solo se
    confia en esas cabeceras si quien conecta es un proxy de confianza; de lo
    contrario se usa la IP de la conexion para evitar suplantacion.
    """
    host = request.client.host if request.client else "127.0.0.1"
    if not _es_proxy_de_confianza(host):
        return host

    reenviadas = request.headers.get("x-forwarded-for", "")
    for candidato in reversed([ip.strip() for ip in reenviadas.split(",") if ip.strip()]):
        try:
            direccion = ip_address(candidato)
        except ValueError:
            # Cadena manipulada: se deja de recorrer la cabecera.
            break
        if not _es_proxy_de_confianza(str(direccion)):
            return str(direccion)

    ip_real = request.headers.get("x-real-ip", "").strip()
    if ip_real:
        try:
            return str(ip_address(ip_real))
        except ValueError:
            # Cabecera corrupta o manipulada: se ignora.
            pass
    return host


limiter = Limiter(key_func=obtener_ip_cliente, default_limits=[settings.rate_limit_minute])


def buscar_handler(routes, scope) -> object | None:
    """
    Encuentra la funcion que atiende una peticion.

    FastAPI 0.156 conserva los routers incluidos como ``_IncludedRouter`` en
    ``app.routes`` en vez de aplanar todas las rutas. SlowAPI busca solo en
    el primer nivel y por eso dejaba de aplicar los limites. Esta busqueda
    entra recursivamente en ``original_router`` y descuenta el prefijo de
    cada inclusion (/api/v1, /auth, ...).
    """
    for route in routes:
        match, _ = route.matches(scope)
        if match != Match.FULL:
            continue

        endpoint = getattr(route, "endpoint", None)
        if endpoint is not None:
            return endpoint

        original = getattr(route, "original_router", None)
        if original is None:
            continue

        contexto = getattr(route, "include_context", None)
        prefijo = getattr(contexto, "prefix", "") or ""
        ruta_hija = scope
        if prefijo and scope["path"].startswith(prefijo):
            ruta_hija = {**scope, "path": scope["path"][len(prefijo) :] or "/"}

        encontrado = buscar_handler(original.routes, ruta_hija)
        if encontrado is not None:
            return encontrado

    return None


class MiddlewareLimite(SlowAPIMiddleware):
    """Aplica el limite global y los limites por ruta con el router actual."""

    async def dispatch(self, request: Request, call_next):
        if not limiter.enabled or request.url.path in RUTAS_SIN_LIMITE:
            return await call_next(request)

        handler = buscar_handler(request.app.routes, request.scope)
        try:
            limiter._check_request_limit(request, handler, True)
        except RateLimitExceeded as exc:
            # Usa el mismo manejador que las rutas con @limiter.limit, para
            # que el frontend reciba siempre el mismo JSON de error.
            manejador = request.app.exception_handlers.get(RateLimitExceeded)
            if manejador is None:
                return _rate_limit_exceeded_handler(request, exc)
            respuesta = manejador(request, exc)
            if inspect.isawaitable(respuesta):
                respuesta = await respuesta
            return respuesta

        return await call_next(request)
