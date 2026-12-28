"""
Pruebas de la API HTTP completa contra PostgreSQL real.

Complementan las pruebas de servicios: ejercitan routers, dependencias,
serializacion, permisos y el flujo que usa el frontend. Usan la misma
sesion de la prueba (con savepoints) para que cada caso quede aislado.
"""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.limite import limiter
from app.core.seguridad import hash_password
from app.db.session import get_db
from app.main import app

PASSWORD = "clave-api-123"
API = "/api/v1"


@pytest.fixture
def cliente(db: Session, datos_base):
    """Cliente HTTP con la sesion de prueba y todos los usuarios habilitados."""
    for usuario in (
        datos_base.admin,
        datos_base.supervisor,
        datos_base.operario_horno,
        datos_base.operario_saborizado,
        datos_base.bodeguero,
    ):
        usuario.password_hash = hash_password(PASSWORD)
    db.flush()

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    limiter.reset()
    cliente = TestClient(app)
    try:
        yield cliente
    finally:
        cliente.close()
        app.dependency_overrides.pop(get_db, None)


def _login(cliente: TestClient, nombre: str = "admin_prueba") -> TestClient:
    respuesta = cliente.post(
        f"{API}/auth/login",
        json={"nombre_usuario": nombre, "password": PASSWORD},
    )
    assert respuesta.status_code == 200, respuesta.text
    return cliente


def _json(respuesta, estado: int = 200):
    assert respuesta.status_code == estado, respuesta.text
    return respuesta.json()


def test_salud_login_cambio_de_password_y_logout(cliente: TestClient, db: Session):
    _json(cliente.get(f"{API}/salud"))

    assert cliente.post(
        f"{API}/auth/login",
        json={"nombre_usuario": "admin_prueba", "password": "incorrecta"},
    ).status_code == 401

    _login(cliente)
    _json(cliente.get(f"{API}/auth/yo"))

    cookie_vieja = cliente.cookies.get("datacontrol_sesion")
    assert cookie_vieja

    respuesta = cliente.post(
        f"{API}/auth/cambiar-password",
        json={"password_actual": PASSWORD, "password_nueva": "clave-nueva-456"},
        headers={"X-Real-IP": "10.10.10.10"},
    )
    assert respuesta.status_code == 204, respuesta.text
    # El cliente conserva la sesion porque la API reemite la cookie.
    _json(cliente.get(f"{API}/auth/yo"))

    # Un token anterior (otra pestana/equipo) queda revocado.
    cliente_viejo = TestClient(app)
    cliente_viejo.cookies.set("datacontrol_sesion", cookie_vieja)
    assert cliente_viejo.get(f"{API}/auth/yo").status_code == 401
    cliente_viejo.close()

    assert cliente.post(f"{API}/auth/logout").status_code == 204
    assert cliente.get(f"{API}/auth/yo").status_code == 401


def test_catalogos_crud_configuracion_y_densidad(
    cliente: TestClient, datos_base
):
    _login(cliente)

    # CRUD de catalogos simples: crear, listar, editar y borrar.
    for ruta in ("categorias", "sabores", "tipos-desperdicio"):
        creado = _json(
            cliente.post(f"{API}/catalogos/{ruta}", json={"nombre": f"API {ruta}"}),
            201,
        )
        _json(cliente.get(f"{API}/catalogos/{ruta}?solo_activas=true"))
        _json(
            cliente.put(
                f"{API}/catalogos/{ruta}/{creado['id']}",
                json={"nombre": f"API {ruta} editada"},
            )
        )
        assert cliente.delete(f"{API}/catalogos/{ruta}/{creado['id']}").status_code == 204

    turno = _json(
        cliente.post(
            f"{API}/catalogos/turnos",
            json={"nombre": "Turno API", "hora_inicio": "06:00:00", "hora_fin": "14:00:00"},
        ),
        201,
    )
    _json(cliente.get(f"{API}/catalogos/turnos"))
    _json(
        cliente.put(
            f"{API}/catalogos/turnos/{turno['id']}",
            json={"nombre": "Turno API editado", "hora_inicio": "07:00:00", "hora_fin": "15:00:00"},
        )
    )
    assert cliente.delete(f"{API}/catalogos/turnos/{turno['id']}").status_code == 204

    horno = _json(
        cliente.post(
            f"{API}/catalogos/hornos",
            json={
                "nombre": "Horno API",
                "categoria_ids": [datos_base.categoria.id],
                "tanque_diametro_cm": "100",
            },
        ),
        201,
    )
    _json(cliente.get(f"{API}/catalogos/hornos"))
    _json(
        cliente.put(
            f"{API}/catalogos/hornos/{horno['id']}",
            json={"nombre": "Horno API editado", "categoria_ids": []},
        )
    )
    assert cliente.delete(f"{API}/catalogos/hornos/{horno['id']}").status_code == 204

    producto = _json(
        cliente.post(
            f"{API}/catalogos/productos",
            json={
                "nombre_comercial": "Producto API",
                "categoria_id": datos_base.categoria.id,
                "peso_estandar_canastilla_kg": "6.00",
            },
        ),
        201,
    )
    _json(cliente.get(f"{API}/catalogos/productos"))
    _json(
        cliente.put(
            f"{API}/catalogos/productos/{producto['id']}",
            json={
                "nombre_comercial": "Producto API editado",
                "categoria_id": datos_base.categoria.id,
            },
        )
    )
    assert cliente.delete(f"{API}/catalogos/productos/{producto['id']}").status_code == 204

    _json(cliente.get(f"{API}/catalogos/configuracion"))
    _json(
        cliente.put(
            f"{API}/catalogos/configuracion",
            json={
                "peso_estandar_bulto_kg": "25.00",
                "peso_estandar_canastilla_kg": "6.00",
            },
        )
    )

    muestra = _json(
        cliente.post(
            f"{API}/catalogos/densidad-aceite",
            json={
                "horno_id": datos_base.horno.id,
                "fecha": date.today().isoformat(),
                "densidad_kg_por_litro": "0.910",
            },
        ),
        201,
    )
    assert muestra["horno_id"] == datos_base.horno.id
    _json(cliente.get(f"{API}/catalogos/densidad-aceite"))
    _json(cliente.get(f"{API}/catalogos/densidad-aceite/vigentes"))


def test_bodega_referencias_crud_y_permisos(cliente: TestClient, datos_base):
    _login(cliente)
    _json(cliente.get(f"{API}/bodega/referencias-papa"))

    payload = {
        "nombre": "Papa API",
        "tipo": "Papa lavada",
        "peso_promedio_bulto_kg": "48.50",
        "rendimiento_fritura_pct": "24.50",
        "porcentaje_produccion_pct": "33.33",
    }
    creada = _json(
        cliente.post(f"{API}/bodega/referencias-papa", json=payload),
        201,
    )
    assert creada["peso_promedio_bulto_kg"] == "48.50"
    assert creada["tipo"] == "Papa lavada"
    assert creada["rendimiento_fritura_pct"] == "24.5000"
    assert creada["porcentaje_produccion_pct"] == "33.3300"
    assert creada["fecha_actualizacion"]
    _json(cliente.get(f"{API}/bodega/referencias-papa/{creada['id']}"))

    # Bodega ya no captura tipo, rendimiento ni participación: se pueden
    # omitir y la referencia queda solo con nombre, peso y estado.
    minimas = _json(
        cliente.post(
            f"{API}/bodega/referencias-papa",
            json={"nombre": "Papa minima", "peso_promedio_bulto_kg": "47.00"},
        ),
        201,
    )
    assert minimas["tipo"] is None
    assert minimas["rendimiento_fritura_pct"] is None
    assert minimas["porcentaje_produccion_pct"] is None
    assert cliente.delete(f"{API}/bodega/referencias-papa/{minimas['id']}").status_code == 204
    _json(cliente.get(f"{API}/bodega/referencias-papa?solo_activas=true"))

    # Nombre duplicado sin importar mayusculas.
    assert cliente.post(
        f"{API}/bodega/referencias-papa",
        json={**payload, "nombre": "papa api"},
    ).status_code == 400
    # Valores fuera de rango: los rechaza el contrato con un mensaje legible.
    for cambio in (
        {"rendimiento_fritura_pct": "0"},
        {"rendimiento_fritura_pct": "101"},
        {"porcentaje_produccion_pct": "-1"},
        {"porcentaje_produccion_pct": "100.01"},
        {"peso_promedio_bulto_kg": "0"},
    ):
        respuesta = cliente.post(
            f"{API}/bodega/referencias-papa", json={**payload, **cambio}
        )
        assert respuesta.status_code == 422, respuesta.text
        assert "IntegrityError" not in respuesta.text
        assert "Traceback" not in respuesta.text

    actualizada = _json(
        cliente.put(
            f"{API}/bodega/referencias-papa/{creada['id']}",
            json={
                **payload,
                "nombre": "Papa API corregida",
                "tipo": "Papa pareja",
                "peso_promedio_bulto_kg": "49.25",
                "rendimiento_fritura_pct": "26.75",
                "porcentaje_produccion_pct": "50",
                "activo": False,
            },
        )
    )
    assert actualizada["activo"] is False
    assert actualizada["tipo"] == "Papa pareja"

    # El Supervisor tambien administra el catalogo.
    supervisor = TestClient(app)
    _login(supervisor, "supervisor_prueba")
    creada_supervisor = _json(
        supervisor.post(
            f"{API}/bodega/referencias-papa",
            json={**payload, "nombre": "Papa del supervisor"},
        ),
        201,
    )
    supervisor.close()

    # El bodeguero gestiona su catalogo, pero no los demas modulos.
    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")
    _json(bodeguero.get(f"{API}/bodega/referencias-papa"))
    for ruta in (
        "/ordenes",
        "/catalogos/productos",
        "/catalogos/configuracion",
        "/usuarios",
    ):
        assert bodeguero.get(f"{API}{ruta}").status_code == 403
    creada_bodeguero = _json(
        bodeguero.post(
            f"{API}/bodega/referencias-papa",
            json={**payload, "nombre": "Papa del bodeguero", "porcentaje_produccion_pct": "16.67"},
        ),
        201,
    )
    assert bodeguero.post(
        f"{API}/catalogos/categorias", json={"nombre": "No permitido"}
    ).status_code == 403
    bodeguero.close()

    # El operario puede leerlas para registrar la tanda, pero no editarlas.
    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    _json(operario.get(f"{API}/bodega/referencias-papa"))
    assert operario.post(
        f"{API}/bodega/referencias-papa",
        json={**payload, "nombre": "No permitido"},
    ).status_code == 403
    operario.close()

    for referencia_id in (
        creada["id"],
        creada_supervisor["id"],
        creada_bodeguero["id"],
    ):
        assert cliente.delete(
            f"{API}/bodega/referencias-papa/{referencia_id}"
        ).status_code == 204


def test_proyeccion_distribuye_capacidad_y_valida_porcentajes(
    cliente: TestClient, db: Session, datos_base
):
    from app.modules.bodega.models import ReferenciaPapa

    _login(cliente)
    # La referencia del fixture queda con 66,67 % y se agrega otra con 33,33 %.
    datos_base.referencia_papa.porcentaje_produccion_pct = Decimal("66.67")
    otra = ReferenciaPapa(
        nombre="Papa Proyeccion",
        tipo="Papa lavada",
        peso_promedio_bulto_kg=Decimal("50.00"),
        rendimiento_fritura_pct=Decimal("25.00"),
        porcentaje_produccion_pct=Decimal("33.33"),
        activo=True,
    )
    db.add(otra)
    db.flush()

    proyeccion = _json(
        cliente.get(
            f"{API}/bodega/proyeccion",
            params={"horno_id": datos_base.horno.id},
        )
    )
    assert proyeccion["total_bultos"] == 50
    assert proyeccion["total_kg_crudos"] == "2500.00"
    assert proyeccion["total_kg_fritos_estimados"] == "625.00"
    assert {fila["nombre"]: fila["bultos"] for fila in proyeccion["referencias"]} == {
        "Papa de Prueba": 33,
        "Papa Proyeccion": 17,
    }

    # 2 horas duplican la capacidad, no cambian el reparto porcentual.
    proyeccion_2h = _json(
        cliente.get(
            f"{API}/bodega/proyeccion",
            params={"horno_id": datos_base.horno.id, "horas": 2},
        )
    )
    assert proyeccion_2h["total_bultos"] == 100
    assert proyeccion_2h["total_kg_crudos"] == "5000.00"

    # Sin tipo ni rendimiento la referencia sigue proyectando: los kg fritos
    # quedan sin estimar.
    otra.tipo = None
    otra.rendimiento_fritura_pct = None
    db.flush()
    sin_rendimiento = _json(
        cliente.get(
            f"{API}/bodega/proyeccion",
            params={"horno_id": datos_base.horno.id},
        )
    )
    fila_sin_rendimiento = next(
        fila for fila in sin_rendimiento["referencias"] if fila["nombre"] == "Papa Proyeccion"
    )
    assert fila_sin_rendimiento["rendimiento_fritura_pct"] is None
    assert fila_sin_rendimiento["kg_fritos_estimados"] is None
    assert sin_rendimiento["total_kg_fritos_estimados"] is None
    otra.rendimiento_fritura_pct = Decimal("25.00")
    db.flush()

    # Una participacion que no suma 100 % ya no bloquea: se reparte en
    # partes iguales (Bodega dejo de capturar la participacion).
    datos_base.referencia_papa.porcentaje_produccion_pct = Decimal("50")
    db.flush()
    iguales = _json(
        cliente.get(
            f"{API}/bodega/proyeccion",
            params={"horno_id": datos_base.horno.id},
        )
    )
    assert {fila["bultos"] for fila in iguales["referencias"]} == {25}
    assert "Traceback" not in str(iguales)

    # El operario no proyecta.
    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    assert operario.get(
        f"{API}/bodega/proyeccion", params={"horno_id": datos_base.horno.id}
    ).status_code == 403
    operario.close()

    # El Bodeguero administra referencias, pero la proyeccion es de
    # Administracion/Supervision.
    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")
    assert bodeguero.get(
        f"{API}/bodega/proyeccion", params={"horno_id": datos_base.horno.id}
    ).status_code == 403
    bodeguero.close()

    # Sin capacidad configurada no hay proyeccion posible.
    datos_base.horno.capacidad_bultos_hora = None
    db.flush()
    respuesta = cliente.get(
        f"{API}/bodega/proyeccion",
        params={"horno_id": datos_base.horno.id},
    )
    assert respuesta.status_code == 400
    assert "no tiene configurada su capacidad" in respuesta.json()["detail"]


def test_capacidad_de_horno_la_configura_admin_o_supervisor(
    cliente: TestClient, db: Session, datos_base
):
    from app.modules.catalogos.models import Horno

    _login(cliente)
    horno = db.get(Horno, datos_base.horno.id)
    horno.capacidad_bultos_hora = None
    db.flush()

    respuesta = cliente.patch(
        f"{API}/catalogos/hornos/{horno.id}/capacidad",
        json={"capacidad_bultos_hora": "50"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["capacidad_bultos_hora"] == "50.00"

    assert cliente.patch(
        f"{API}/catalogos/hornos/{horno.id}/capacidad",
        json={"capacidad_bultos_hora": "50.5"},
    ).status_code == 422
    assert cliente.patch(
        f"{API}/catalogos/hornos/{horno.id}/capacidad",
        json={"capacidad_bultos_hora": "0"},
    ).status_code == 422

    supervisor = TestClient(app)
    _login(supervisor, "supervisor_prueba")
    assert supervisor.patch(
        f"{API}/catalogos/hornos/{horno.id}/capacidad",
        json={"capacidad_bultos_hora": "60"},
    ).status_code == 200
    # El Supervisor no puede cambiar el resto de la configuracion del horno.
    assert supervisor.put(
        f"{API}/catalogos/hornos/{horno.id}",
        json={"nombre": "Horno cambiado por supervisor"},
    ).status_code == 403
    supervisor.close()

    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")
    assert bodeguero.patch(
        f"{API}/catalogos/hornos/{horno.id}/capacidad",
        json={"capacidad_bultos_hora": "70"},
    ).status_code == 403
    bodeguero.close()

def test_usuarios_crud_y_permisos(cliente: TestClient, datos_base):
    _login(cliente)
    _json(cliente.get(f"{API}/usuarios/roles"))
    _json(cliente.get(f"{API}/usuarios/supervisores"))
    _json(cliente.get(f"{API}/usuarios"))

    creado = _json(
        cliente.post(
            f"{API}/usuarios",
            json={
                "nombre_completo": "Usuario API",
                "nombre_usuario": "usuario_api",
                "password": PASSWORD,
                "rol_id": datos_base.operario_horno.rol_id,
            },
        ),
        201,
    )
    _json(cliente.get(f"{API}/usuarios/{creado['id']}"))
    _json(
        cliente.put(
            f"{API}/usuarios/{creado['id']}",
            json={
                "nombre_completo": "Usuario API Editado",
                "nombre_usuario": "usuario_api",
                "rol_id": datos_base.operario_horno.rol_id,
                "activo": True,
            },
        )
    )

    # Un operario puede consultar catalogos, pero no administrar usuarios.
    operario = TestClient(app)
    _login(operario, "usuario_api")
    _json(operario.get(f"{API}/auth/yo"))
    _json(operario.get(f"{API}/catalogos/productos"))
    assert operario.get(f"{API}/usuarios").status_code == 403
    assert operario.post(
        f"{API}/catalogos/categorias", json={"nombre": "No permitido"}
    ).status_code == 403
    operario.close()

    assert cliente.delete(f"{API}/usuarios/{creado['id']}").status_code == 204
    assert cliente.get(f"{API}/usuarios/{creado['id']}").status_code == 404


def test_flujo_de_orden_registros_notificaciones_y_analitica(
    cliente: TestClient, datos_base, db: Session
):
    _login(cliente)

    orden = _json(
        cliente.post(
            f"{API}/ordenes",
            json={
                "turno_id": datos_base.turno.id,
                "horno_id": datos_base.horno.id,
                "categoria_id": datos_base.categoria.id,
                "producto_id": datos_base.producto.id,
                "destino": "nacional",
                "unidad_solicitada": "kg",
                "cantidad_kg": "100.00",
                "horas_produccion": 2,
            },
        ),
        201,
    )
    orden_id = orden["id"]

    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}",
            json={
                "turno_id": datos_base.turno.id,
                "horno_id": datos_base.horno.id,
                "categoria_id": datos_base.categoria.id,
                "producto_id": datos_base.producto.id,
                "destino": "nacional",
                "unidad_solicitada": "kg",
                "cantidad_kg": "120.00",
                "horas_produccion": 2,
            },
        )
    )
    # Bodega define la mezcla de 2 horas antes de que la orden pueda iniciar.
    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}/formula",
            json={
                "referencias": [
                    {
                        "referencia_papa_id": datos_base.referencia_papa.id,
                        "bultos_por_tanda": 10,
                    }
                ],
                "notas": "Mezcla de prueba",
            },
        )
    )
    _json(cliente.post(f"{API}/ordenes/{orden_id}/iniciar"))
    _json(cliente.get(f"{API}/ordenes"))
    _json(cliente.get(f"{API}/ordenes?estado=en_produccion"))
    _json(cliente.get(f"{API}/ordenes/{orden_id}"))

    registro = _json(
        cliente.post(
            f"{API}/ordenes/{orden_id}/registros-horno",
            json={
                "hora_inicio": "06:00:00",
                "hora_fin": "07:00:00",
                "referencia_papa_id": datos_base.referencia_papa.id,
                "cantidad_bultos": "10",
                "operarios_seleccion": 2,
                "operarios_horno": 1,
                "nivel_aceite_inicial_cm": "20",
                "nivel_aceite_final_cm": "18",
                "temperatura_aceite_c": "175",
                "tipo_desperdicio_id": datos_base.tipo_desperdicio.id,
                "cantidad_desperdicio_kg": "2.5",
            },
        ),
        201,
    )
    _json(cliente.get(f"{API}/ordenes/{orden_id}/registros-horno"))
    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}/registros-horno/{registro['id']}",
            json={
                "hora_inicio": "06:00:00",
                "hora_fin": "07:00:00",
                "referencia_papa_id": datos_base.referencia_papa.id,
                "cantidad_bultos": "11",
                "operarios_seleccion": 2,
                "operarios_horno": 1,
                "nivel_aceite_inicial_cm": "20",
                "nivel_aceite_final_cm": "18",
                "temperatura_aceite_c": "175",
            },
        )
    )

    recepcion = _json(
        cliente.post(
            f"{API}/ordenes/{orden_id}/recepciones",
            json={
                "hora_inicio": "07:00:00",
                "hora_fin": "08:00:00",
                "sabor_id": datos_base.sabor.id,
                "cantidad_sabor_kg": "1.00",
                "pesos_canastillas": ["6.00", "5.50"],
            },
        ),
        201,
    )
    _json(cliente.get(f"{API}/ordenes/{orden_id}/recepciones"))
    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}/recepciones/{recepcion['id']}",
            json={
                "hora_inicio": "07:00:00",
                "hora_fin": "08:30:00",
                "sabor_id": datos_base.sabor.id,
                "cantidad_sabor_kg": "1.00",
                "pesos_canastillas": ["6.00", "5.50", "5.00"],
            },
        )
    )

    # Las notificaciones de la orden nueva llegan a los operarios.
    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    pendientes = _json(operario.get(f"{API}/notificaciones/pendientes"))
    assert pendientes["sin_leer"] >= 1
    aviso_id = pendientes["pendientes"][0]["id"]
    assert operario.post(f"{API}/notificaciones/{aviso_id}/leida").status_code == 204
    _json(operario.get(f"{API}/notificaciones"))
    assert operario.post(f"{API}/notificaciones/leidas").status_code == 204
    operario.close()

    # Analitica: lectura, filtros, exportaciones y permisos.
    parametros = {"producto_id": datos_base.producto.id}
    indicadores = _json(cliente.get(f"{API}/analitica/indicadores", params=parametros))
    assert indicadores["numero_ordenes"] == 1
    assert Decimal(indicadores["kg_papa_frita"]) == Decimal("16.50")
    assert indicadores == _json(cliente.get(f"{API}/analitica/indicadores", params=parametros))
    vacios = _json(cliente.get(f"{API}/analitica/indicadores", params={"producto_id": 999999}))
    assert vacios["numero_ordenes"] == 0
    _json(cliente.get(f"{API}/analitica/por-categoria"))
    tandas = _json(cliente.get(f"{API}/analitica/baches"))
    assert len(tandas) == 1
    pagina_tandas = f"{API}/analitica/baches/pagina"
    assert _json(cliente.get(pagina_tandas, params={"tamano": 1})) == {
        "items": tandas, "hay_siguiente": False,
    }
    assert _json(cliente.get(pagina_tandas, params={"tamano": 1, "pagina": 2})) == {
        "items": [], "hay_siguiente": False,
    }
    assert cliente.get(pagina_tandas, params={"tamano": 101}).status_code == 422
    assert cliente.get(f"{API}/analitica/exportar.csv").status_code == 200
    assert cliente.get(f"{API}/analitica/exportar.xlsx").status_code == 200

    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    assert operario.get(f"{API}/analitica/indicadores").status_code == 403
    assert operario.get(pagina_tandas).status_code == 403
    operario.close()

    assert cliente.delete(
        f"{API}/ordenes/{orden_id}/registros-horno/{registro['id']}"
    ).status_code == 204
    assert cliente.delete(
        f"{API}/ordenes/{orden_id}/recepciones/{recepcion['id']}"
    ).status_code == 204
    _json(cliente.post(f"{API}/ordenes/{orden_id}/finalizar"))
    _json(cliente.delete(f"{API}/ordenes/{orden_id}"))
    assert cliente.get(f"{API}/ordenes/{orden_id}").status_code == 404


def test_los_registros_no_superan_las_horas_de_la_orden(cliente: TestClient, datos_base):
    _login(cliente)

    orden = _json(
        cliente.post(
            f"{API}/ordenes",
            json={
                "turno_id": datos_base.turno.id,
                "horno_id": datos_base.horno.id,
                "categoria_id": datos_base.categoria.id,
                "producto_id": datos_base.producto.id,
                "destino": "nacional",
                "unidad_solicitada": "kg",
                "cantidad_kg": "100.00",
                "horas_produccion": 1,
            },
        ),
        201,
    )
    orden_id = orden["id"]
    # Fórmula holgada: la segunda tanda que se intenta después debe fallar por
    # tiempo, no por bultos restantes.
    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}/formula",
            json={
                "referencias": [
                    {
                        "referencia_papa_id": datos_base.referencia_papa.id,
                        "bultos_por_tanda": 20,
                    }
                ]
            },
        )
    )
    _json(cliente.post(f"{API}/ordenes/{orden_id}/iniciar"))

    datos_horno = {
        "hora_inicio": "06:00:00",
        "hora_fin": "07:00:00",
        "referencia_papa_id": datos_base.referencia_papa.id,
        "cantidad_bultos": "10",
        "operarios_seleccion": 2,
        "operarios_horno": 1,
        "nivel_aceite_inicial_cm": "20",
        "nivel_aceite_final_cm": "18",
        "temperatura_aceite_c": "175",
    }
    primera_tanda = _json(
        cliente.post(f"{API}/ordenes/{orden_id}/registros-horno", json=datos_horno),
        201,
    )

    # V17: la orden de 1 hora tiene una sola tanda. Otra (aunque se digite
    # otro horario) es un duplicado: la hora la pone la app y se corrige.
    duplicada = cliente.post(
        f"{API}/ordenes/{orden_id}/registros-horno", json=datos_horno
    )
    assert duplicada.status_code == 400, duplicada.text
    assert "ya está registrada" in duplicada.json()["detail"]

    excedida = cliente.post(
        f"{API}/ordenes/{orden_id}/registros-horno",
        json={**datos_horno, "hora_inicio": "07:00:00", "hora_fin": "08:00:00"},
    )
    assert excedida.status_code == 400, excedida.text
    assert "ya está registrada" in excedida.json()["detail"]

    # Corregir la tanda existente no se bloquea a si misma.
    _json(
        cliente.put(
            f"{API}/ordenes/{orden_id}/registros-horno/{primera_tanda['id']}",
            json={**datos_horno, "cantidad_bultos": "12"},
        )
    )

    datos_recepcion = {
        "hora_inicio": "07:00:00",
        "hora_fin": "08:00:00",
        "sabor_id": datos_base.sabor.id,
        "cantidad_sabor_kg": "1.00",
        "pesos_canastillas": ["6.00", "5.50"],
    }
    _json(
        cliente.post(f"{API}/ordenes/{orden_id}/recepciones", json=datos_recepcion),
        201,
    )

    recepcion_duplicada = cliente.post(
        f"{API}/ordenes/{orden_id}/recepciones", json=datos_recepcion
    )
    assert recepcion_duplicada.status_code == 400, recepcion_duplicada.text
    assert "ya está registrada" in recepcion_duplicada.json()["detail"]

    recepcion_excedida = cliente.post(
        f"{API}/ordenes/{orden_id}/recepciones",
        json={**datos_recepcion, "hora_inicio": "08:00:00", "hora_fin": "09:00:00"},
    )
    assert recepcion_excedida.status_code == 400, recepcion_excedida.text
    assert "ya está registrada" in recepcion_excedida.json()["detail"]

    # El borrado suave libera el tiempo para volver a registrar.
    assert (
        cliente.delete(
            f"{API}/ordenes/{orden_id}/registros-horno/{primera_tanda['id']}"
        ).status_code
        == 204
    )
    _json(
        cliente.post(f"{API}/ordenes/{orden_id}/registros-horno", json=datos_horno),
        201,
    )

    _json(cliente.delete(f"{API}/ordenes/{orden_id}"))


def test_el_limite_global_responde_429(cliente: TestClient):
    _login(cliente)
    limiter.reset()

    # /salud, /vivo y /listo estan eximidos del limitador: se usa una ruta
    # normal autenticada para comprobar el cupo global.
    for _ in range(120):
        assert cliente.get(f"{API}/catalogos/turnos").status_code == 200

    respuesta = cliente.get(f"{API}/catalogos/turnos")
    assert respuesta.status_code == 429
    assert "Demasiadas peticiones" in respuesta.json()["detail"]


def test_el_limite_por_ruta_de_exportacion_responde_429(cliente: TestClient):
    _login(cliente)
    limiter.reset()

    for _ in range(10):
        assert cliente.get(f"{API}/analitica/exportar.csv").status_code == 200

    respuesta = cliente.get(f"{API}/analitica/exportar.csv")
    assert respuesta.status_code == 429
    assert "Demasiadas peticiones" in respuesta.json()["detail"]


def test_formula_y_bandeja_respetan_los_permisos_de_bodega(
    cliente: TestClient, datos_base, db: Session
):
    _login(cliente)
    orden = _json(
        cliente.post(
            f"{API}/ordenes",
            json={
                "turno_id": datos_base.turno.id,
                "horno_id": datos_base.horno.id,
                "categoria_id": datos_base.categoria.id,
                "producto_id": datos_base.producto.id,
                "destino": "nacional",
                "unidad_solicitada": "kg",
                "cantidad_kg": "100.00",
                "horas_produccion": 2,
            },
        ),
        201,
    )
    orden_id = orden["id"]

    # Sin fórmula, la lectura de producción devuelve el estado pendiente.
    detalle = _json(cliente.get(f"{API}/ordenes/{orden_id}"))
    assert detalle["formula"]["estado"] == "sin_formula"

    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")

    # Bodega ve su bandeja y define la fórmula, pero no entra a producción.
    pendientes = _json(bodeguero.get(f"{API}/bodega/ordenes?solo_sin_formula=true"))
    assert [fila["id"] for fila in pendientes] == [orden_id]

    formula = _json(
        bodeguero.put(
            f"{API}/ordenes/{orden_id}/formula",
            json={
                "referencias": [
                    {
                        "referencia_papa_id": datos_base.referencia_papa.id,
                        "bultos_por_tanda": 10,
                    }
                ]
            },
        )
    )
    assert formula["estado"] == "lista"
    assert formula["total_bultos_planificados"] == 20

    detalle_bodega = _json(bodeguero.get(f"{API}/bodega/ordenes/{orden_id}"))
    assert detalle_bodega["orden"]["formula_estado"] == "lista"
    assert detalle_bodega["formula"]["total_bultos_por_tanda"] == 10

    assert bodeguero.get(f"{API}/ordenes/{orden_id}").status_code == 403
    assert bodeguero.get(f"{API}/ordenes/{orden_id}/formula").status_code == 403
    assert bodeguero.get(f"{API}/ordenes/{orden_id}/registros-horno").status_code == 403
    bodeguero.close()

    # Los roles de producción sí leen la fórmula.
    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    leida = _json(operario.get(f"{API}/ordenes/{orden_id}/formula"))
    assert leida["estado"] == "lista"
    assert operario.put(
        f"{API}/ordenes/{orden_id}/formula",
        json={
            "referencias": [
                {
                    "referencia_papa_id": datos_base.referencia_papa.id,
                    "bultos_por_tanda": 5,
                }
            ]
        },
    ).status_code == 403
    operario.close()

    _json(cliente.post(f"{API}/ordenes/{orden_id}/iniciar"))

    # Con la producción iniciada la fórmula queda congelada.
    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")
    congelada = bodeguero.put(
        f"{API}/ordenes/{orden_id}/formula",
        json={
            "referencias": [
                {
                    "referencia_papa_id": datos_base.referencia_papa.id,
                    "bultos_por_tanda": 5,
                }
            ]
        },
    )
    assert congelada.status_code == 400
    assert "Pendiente" in congelada.json()["detail"]
    bodeguero.close()


def test_formulas_papa_respetan_los_permisos(
    cliente: TestClient, datos_base, db: Session
):
    bodeguero = TestClient(app)
    _login(bodeguero, "bodeguero_prueba")

    # Bodega crea y activa; la lista sale con la activa marcada.
    creada = _json(
        bodeguero.post(
            f"{API}/bodega/formulas-papa",
            json={
                "nombre": "Fórmula API",
                "producto_id": datos_base.producto.id,
                "referencias": [
                    {
                        "referencia_papa_id": datos_base.referencia_papa.id,
                        "bultos_por_tanda": 10,
                    }
                ],
                "notas": None,
            },
        ),
        201,
    )
    assert creada["activa"] is False
    _json(bodeguero.post(f"{API}/bodega/formulas-papa/{creada['id']}/activar"))
    activas = _json(bodeguero.get(f"{API}/bodega/formulas-papa?solo_activas=true"))
    assert [formula["id"] for formula in activas] == [creada["id"]]
    _json(bodeguero.get(f"{API}/bodega/formulas-papa/{creada['id']}"))
    # Reparte la capacidad del horno entre las referencias elegidas.
    sugerencia = _json(
        bodeguero.post(
            f"{API}/bodega/formulas-papa/sugerir",
            params={"referencia_ids": [datos_base.referencia_papa.id]},
        )
    )
    assert sugerencia["capacidad_bultos_hora"] == 50
    assert sugerencia["referencias"] == [
        {"referencia_papa_id": datos_base.referencia_papa.id, "bultos_por_tanda": 50}
    ]
    bodeguero.close()

    # El supervisor lee la activa del producto (la necesita al crear la orden)
    # pero no puede escribir fórmulas.
    supervisor = TestClient(app)
    _login(supervisor, "supervisor_prueba")
    activa = _json(
        supervisor.get(
            f"{API}/bodega/formulas-papa/activa",
            params={"producto_id": datos_base.producto.id, "horas": 2},
        )
    )
    assert activa["id"] == creada["id"]
    assert activa["total_bultos_planificados"] == 20
    assert supervisor.post(
        f"{API}/bodega/formulas-papa",
        json={
            "nombre": "No permitida",
            "producto_id": datos_base.producto.id,
            "referencias": [
                {
                    "referencia_papa_id": datos_base.referencia_papa.id,
                    "bultos_por_tanda": 5,
                }
            ],
        },
    ).status_code == 403
    supervisor.close()

    # Los operarios no ven el catálogo de Bodega.
    operario = TestClient(app)
    _login(operario, "operario_horno_prueba")
    assert operario.get(f"{API}/bodega/formulas-papa").status_code == 403
    operario.close()


@pytest.mark.parametrize("nombre,horno_permitido,saborizado_permitido,inicio_permitido,formula_permitida", [
    ("admin_prueba", True, True, True, True),
    ("supervisor_prueba", False, False, True, False),
    ("operario_horno_prueba", True, False, True, False),
    ("operario_saborizado_prueba", False, True, True, False),
    ("bodeguero_prueba", False, False, False, True),
])
def test_matriz_de_permisos_de_escritura_en_produccion(
    cliente, db, datos_base, orden_guardar, nombre, horno_permitido,
    saborizado_permitido, inicio_permitido, formula_permitida,
):
    from app.modules.produccion.servicios import ordenes

    orden = ordenes.crear_orden(db, orden_guardar(), datos_base.supervisor)
    _login(cliente, nombre)
    # El rol autorizado alcanza la validación de negocio (orden pendiente sin fórmula).
    # El resto se rechaza antes de ejecutar la escritura.
    assert cliente.post(f"{API}/ordenes/{orden.id}/iniciar").status_code == (400 if inicio_permitido else 403)
    tanda = {
        "hora_inicio": "06:00", "hora_fin": "07:00", "referencia_papa_id": datos_base.referencia_papa.id,
        "cantidad_bultos": "5.00", "operarios_seleccion": 1, "operarios_horno": 1,
        "nivel_aceite_inicial_cm": "20.00", "nivel_aceite_final_cm": "18.00",
        "temperatura_aceite_c": "175.00",
    }
    respuesta = cliente.post(f"{API}/ordenes/{orden.id}/registros-horno", json=tanda)
    assert respuesta.status_code == (400 if horno_permitido else 403), respuesta.text
    recepcion = {
        "hora_inicio": "07:00", "hora_fin": "08:00", "sabor_id": datos_base.sabor.id,
        "cantidad_sabor_kg": "1.00", "pesos_canastillas": ["6.55", "5.45"],
    }
    respuesta = cliente.post(f"{API}/ordenes/{orden.id}/recepciones", json=recepcion)
    assert respuesta.status_code == (400 if saborizado_permitido else 403), respuesta.text
    respuesta = cliente.put(f"{API}/ordenes/{orden.id}/formula", json={
        "referencias": [{"referencia_papa_id": datos_base.referencia_papa.id, "bultos_por_tanda": 10}],
    })
    assert respuesta.status_code == (200 if formula_permitida else 403), respuesta.text


def test_precision_invalida_devuelve_422_legible_sin_guardar(cliente, db, datos_base, orden_guardar):
    from sqlalchemy import func, select

    from app.modules.produccion.models import OrdenProduccion

    _login(cliente)
    antes = db.scalar(select(func.count()).select_from(OrdenProduccion))
    datos = orden_guardar().model_dump(mode="json") | {"cantidad_kg": "0.001"}
    respuesta = cliente.post(f"{API}/ordenes", json=datos)
    assert respuesta.status_code == 422
    assert respuesta.json()["detail"] == "Cantidad programada: Usa como máximo 2 decimales."
    assert db.scalar(select(func.count()).select_from(OrdenProduccion)) == antes
    datos["cantidad_kg"] = "100000000"
    respuesta = cliente.post(f"{API}/ordenes", json=datos)
    assert respuesta.status_code == 422
    assert "máximo permitido" in respuesta.json()["detail"]
    datos["cantidad_kg"] = "120.25"
    respuesta = cliente.post(f"{API}/ordenes", json=datos)
    assert respuesta.status_code == 201
    assert Decimal(respuesta.json()["cantidad_programada"]) == Decimal("120.25")


def test_resumen_inicio_coincide_con_detalle_y_respeta_roles(
    cliente, db, datos_base, orden_guardar, guardar_formula
):
    from app.modules.produccion.servicios import ordenes

    activa = ordenes.crear_orden(db, orden_guardar(), datos_base.supervisor)
    guardar_formula(activa)
    ordenes.iniciar_orden(db, activa)
    _login(cliente)
    pendiente = ordenes.crear_orden(db, orden_guardar(), datos_base.admin)

    _json(cliente.post(f"{API}/ordenes/{activa.id}/recepciones", json={
        "hora_inicio": "07:00", "hora_fin": "08:00", "sabor_id": datos_base.sabor.id,
        "cantidad_sabor_kg": "1.00", "pesos_canastillas": ["6.55", "5.45"],
    }), 201)
    detalle = _json(cliente.get(f"{API}/ordenes/{activa.id}"))
    ruta = f"{API}/ordenes/resumen-inicio"
    resumen = _json(cliente.get(ruta))
    assert resumen["pendientes_sin_formula"] == 1
    assert [item["orden"]["id"] for item in resumen["activas"]] == [activa.id]
    avance = resumen["activas"][0]["avance"]
    assert Decimal(avance["kg_papa_frita"]) == Decimal("12.00")
    assert avance["avance_porcentaje"] == detalle["totales"]["avance_porcentaje"]

    _login(cliente, "supervisor_prueba")
    assert _json(cliente.get(ruta))["pendientes_sin_formula"] == 0
    assert pendiente.supervisor_id == datos_base.admin.id

    _login(cliente, "operario_horno_prueba")
    assert _json(cliente.get(ruta))["pendientes_sin_formula"] is None

    _login(cliente, "bodeguero_prueba")
    assert cliente.get(ruta).status_code == 403


def test_api_lineas_variedades_y_recuperar_password(cliente: TestClient, db: Session, datos_base):
    """Rutas nuevas de V21 tal como las usa el frontend."""
    # Olvidé mi contraseña: sin sesión, misma respuesta exista o no el usuario.
    for nombre in ("no_existe", datos_base.operario_horno.nombre_usuario):
        respuesta = cliente.post(f"{API}/auth/olvide-password", json={"nombre_usuario": nombre})
        assert respuesta.status_code == 202
        assert "contraseña temporal" in respuesta.json()["mensaje"]

    _login(cliente, "supervisor_prueba")
    lineas = _json(cliente.get(f"{API}/catalogos/lineas"))
    assert [linea["codigo"] for linea in lineas][:2] == ["papa", "platano"]
    platano = next(linea for linea in lineas if linea["codigo"] == "platano")
    assert platano["unidades_orden"] == ["kg"] and platano["pide_variedad"] is True
    variedades = _json(cliente.get(f"{API}/catalogos/variedades", params={"linea_id": platano["id"]}))
    assert {v["nombre"] for v in variedades} == {"Hartón", "FHIA 21"}
    # El supervisor no edita variedades, pero sí da la contraseña temporal.
    assert cliente.put(
        f"{API}/catalogos/variedades/{variedades[0]['id']}",
        json={"linea_id": platano["id"], "nombre": "X"},
    ).status_code == 403
    temporal = _json(
        cliente.post(f"{API}/usuarios/{datos_base.operario_horno.id}/password-temporal")
    )["password_temporal"]
    assert len(temporal) == 8

    # La persona entra con la temporal y la app sabe que debe cambiarla.
    cliente.post(f"{API}/auth/logout")
    respuesta = cliente.post(
        f"{API}/auth/login",
        json={"nombre_usuario": datos_base.operario_horno.nombre_usuario, "password": temporal},
    )
    usuario = _json(respuesta)["usuario"]
    assert usuario["debe_cambiar_password"] is True
    assert usuario["linea"] is None or usuario["linea"]["codigo"] == "papa"


def test_medicion_turno_validada_y_autenticada(cliente: TestClient, caplog):
    ruta = f"{API}/mediciones/turno"
    datos = dict(operacion_id="ab" * 16, accion="abrir_kpi", resultado="ok", primera=True, duracion_ms=42)
    assert cliente.post(ruta, json=datos).status_code == 401
    _login(cliente, "operario_horno_prueba")
    with caplog.at_level("INFO", logger="datacontrol.turno"):
        assert cliente.post(ruta, json=datos).status_code == 204
    assert "medicion_turno" in caplog.text
    assert cliente.post(ruta, json={**datos, "accion": "desconocida"}).status_code == 422


def test_correccion_batch_atomica_y_reintentos(cliente, db, datos_base):
    from sqlalchemy import select

    from app.db.auditoria import EventoOperacion
    from tests.integration.test_lineas_de_produccion import _orden_batch

    _, orden, autor = _orden_batch(db, datos_base)
    autor.password_hash = hash_password(PASSWORD)
    db.flush()
    _login(cliente, autor.nombre_usuario)
    base = f"{API}/ordenes/{orden.id}/registros-horno"
    anterior = {"cantidad_baches": 12, "aceite_agregado_litros": "40.00"}
    nuevo = {"cantidad_baches": 13, "aceite_agregado_litros": "42.50"}
    original = _json(cliente.post(base, json={
        **anterior, "kg_materia_prima": "300", "operarios_seleccion": 2,
        "operarios_horno": 1, "observaciones": "Registro de prueba",
    }), 201)
    ruta = f"{base}/{original['id']}/batch"
    cambio = {"anterior": anterior, "nuevo": nuevo}
    _login(cliente, "operario_horno_prueba")
    assert cliente.patch(ruta, json=cambio).status_code == 400
    _login(cliente, autor.nombre_usuario)
    assert cliente.patch(ruta, json={**cambio, "observaciones": "otra"}).status_code == 422
    corregido = _json(cliente.patch(ruta, json=cambio))
    assert corregido["cantidad_baches"] == 13
    assert Decimal(corregido["volumen_aceite_litros"]) == Decimal("42.50")
    for campo in ("id", "observaciones", "referencias", "kg_crudos_calculados",
                  "desperdicios", "densidad_aceite_usada", "hora_inicio", "hora_fin", "usuario"):
        assert corregido[campo] == original[campo]
    assert _json(cliente.patch(ruta, json=cambio)) == corregido
    obsoleto = {"anterior": anterior, "nuevo": {**nuevo, "cantidad_baches": 15}}
    assert cliente.patch(ruta, json=obsoleto).status_code == 409
    assert _json(cliente.get(base)) == [corregido]
    eventos = db.scalars(select(EventoOperacion).where(
        EventoOperacion.recurso == "horno", EventoOperacion.recurso_id == original["id"],
        EventoOperacion.accion == "editar",
    )).all()
    assert len(eventos) == 1
    assert eventos[0].antes["cantidad_baches"] == 12
    assert eventos[0].despues["cantidad_baches"] == 13
    _login(cliente)
    _json(cliente.post(f"{API}/ordenes/{orden.id}/cancelar"))
    assert cliente.patch(ruta, json={"anterior": nuevo, "nuevo": anterior}).status_code == 400
