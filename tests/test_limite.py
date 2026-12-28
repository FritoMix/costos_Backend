"""
Pruebas de la IP usada como clave del rate limiting.

El objetivo es que dos usuarios detras del mismo Nginx no compartan el
cupo, y que un cliente externo no pueda falsificar su IP con cabeceras.
"""

from starlette.requests import Request

from app.core.limite import obtener_ip_cliente


def _request(
    ip_cliente: str, cabeceras: dict[str, str] | None = None, ruta: str = "/"
) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": ruta,
            "headers": [
                (nombre.lower().encode("latin-1"), valor.encode("latin-1"))
                for nombre, valor in (cabeceras or {}).items()
            ],
            "client": (ip_cliente, 12345),
        }
    )


def test_usa_la_ip_real_cuando_viene_de_nginx():
    request = _request("172.18.0.5", {"X-Real-IP": "203.0.113.7"})

    assert obtener_ip_cliente(request) == "203.0.113.7"


def test_ignora_la_cabecera_si_el_cliente_es_publico():
    request = _request("198.51.100.20", {"X-Real-IP": "1.2.3.4"})

    assert obtener_ip_cliente(request) == "198.51.100.20"


def test_usa_x_forwarded_for_si_falta_x_real_ip():
    request = _request(
        "10.0.0.4",
        {"X-Forwarded-For": "203.0.113.9, 10.0.0.4"},
    )

    assert obtener_ip_cliente(request) == "203.0.113.9"


def test_ignora_una_cabecera_con_formato_invalido():
    request = _request("172.18.0.5", {"X-Real-IP": "no-es-una-ip"})

    assert obtener_ip_cliente(request) == "172.18.0.5"


def test_sin_cabeceras_usa_la_ip_de_la_conexion():
    request = _request("192.168.1.30")

    assert obtener_ip_cliente(request) == "192.168.1.30"


def test_recorre_la_cadena_de_proxies_de_confianza_de_derecha_a_izquierda(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "proxy_confianza", "198.51.100.0/24, 203.0.113.12/32")
    request = _request(
        "198.51.100.5",
        {"X-Forwarded-For": "203.0.113.11, 203.0.113.12"},
    )

    assert obtener_ip_cliente(request) == "203.0.113.11"


def test_ignora_una_ip_inventada_delante_del_cliente_real(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "proxy_confianza", "198.51.100.0/24")
    request = _request(
        "198.51.100.5",
        {"X-Forwarded-For": "1.2.3.4, 203.0.113.20"},
    )

    assert obtener_ip_cliente(request) == "203.0.113.20"


def test_no_confia_en_una_cadena_x_forwarded_for_corrupta(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "proxy_confianza", "198.51.100.0/24")
    request = _request("198.51.100.5", {"X-Forwarded-For": "203.0.113.30, no-es-una-ip"})

    assert obtener_ip_cliente(request) == "198.51.100.5"


def test_configuracion_rechaza_una_red_de_proxy_invalida():
    from pydantic import ValidationError

    from app.core.config import Settings

    try:
        Settings(proxy_confianza="198.51.100.0/24, no-es-una-red")
    except ValidationError as exc:
        assert "PROXY_CONFIANZA" in str(exc)
    else:
        raise AssertionError("Una red inválida no debe aceptarse")


def test_las_revisiones_de_estado_jamas_devuelven_429():
    from fastapi.testclient import TestClient

    from app.core.limite import RUTAS_SIN_LIMITE, limiter
    from app.main import app

    assert RUTAS_SIN_LIMITE == {"/api/v1/salud", "/api/v1/vivo", "/api/v1/listo"}
    limiter.reset()
    cliente = TestClient(app)
    try:
        for _ in range(130):
            assert cliente.get("/api/v1/vivo").status_code == 200
    finally:
        limiter.reset()
        cliente.close()


def test_el_limite_global_sigue_activo_fuera_de_las_rutas_de_estado():
    from fastapi.testclient import TestClient

    from app.core.limite import limiter
    from app.main import app

    limiter.reset()
    cliente = TestClient(app)
    try:
        for _ in range(120):
            assert cliente.get("/docs").status_code == 200
        assert cliente.get("/docs").status_code == 429
    finally:
        limiter.reset()
        cliente.close()


def test_encuentra_el_handler_a_traves_de_los_routers_anidados():
    from app.core.limite import buscar_handler
    from app.main import app

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [],
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
    }

    handler = buscar_handler(app.routes, scope)

    assert handler is not None
    assert handler.__name__ == "iniciar_sesion"
