# Prueba local de la Fase 4 — validación funcional y negativa

**Fecha:** 07/12/2026.
**Alcance:** base desechable, sin producción y sin la base de desarrollo.
**Objetivo:** comprobar que la API puede operar todo el flujo de negocio con
`datacontrol_app` (ruta A), que los permisos peligrosos siguen bloqueados y que
la auditoría funciona sin `SELECT`.

## Entorno de prueba

| Elemento | Valor |
|---|---|
| Motor | PostgreSQL 16.15 (contenedor `postgres:16-alpine`) |
| Base | copia desechable `dc-staging-f2` en `127.0.0.1:55435` |
| Esquema | V33, 36 tablas |
| Propietario de las tablas / migrador | `datacontrol` |
| Usuario de la API | `datacontrol_app` |
| Usuario de solo lectura | `datacontrol_readonly` |
| API | imagen `datacontrol-api`, `APP_ENV=development`, `MIGRAR_AL_ARRANCAR=false` |
| Dirección de la API | `127.0.0.1:58000`, red Docker aislada `dc-f4-net` |
| Base de pruebas automatizadas | `datacontrol_test` en el mismo contenedor |

La API se levantó sin ejecutar migraciones y conectada únicamente como
`datacontrol_app`. Las credenciales son temporales y no se reutilizan fuera de
este contenedor desechable.

## Flujo funcional ejecutado

Todas las peticiones se hicieron con la sesión del administrador creado en la
base de prueba.

| Paso | Endpoint | Resultado |
|---|---|---|
| Inicio de sesión | `POST /api/v1/auth/login` | `200` |
| Catálogos base | `GET /api/v1/catalogos/{turnos,hornos,categorias,productos}` | `200` |
| Crear orden | `POST /api/v1/ordenes` | `201`, orden `29`, `OP-20261207-0001` |
| Guardar fórmula de la orden | `PUT /api/v1/ordenes/29/formula` | `200`, estado `lista`, 8 bultos de `pastusa`, 96 kg fritos estimados |
| Iniciar producción | `POST /api/v1/ordenes/29/iniciar` | `200`, estado `en_produccion` |
| Registrar tanda de horno | `POST /api/v1/ordenes/29/registros-horno` | `201`, registro `24`, 8 bultos, 400 kg crudos, 96 kg fritos |
| Registrar recepción de saborizado | `POST /api/v1/ordenes/29/recepciones` | `201`, recepción `16`, sabor BBQ, 20 kg de sabor, 24 kg recibidos |
| Finalizar orden | `POST /api/v1/ordenes/29/finalizar` | `200`, estado `finalizada` |
| Crear referencia de Bodega | `POST /api/v1/bodega/referencias-papa` | `201`, referencia `4` |
| Editar referencia de Bodega | `PUT /api/v1/bodega/referencias-papa/4` | `200`, nombre y peso actualizados |
| Eliminar referencia de Bodega | `DELETE /api/v1/bodega/referencias-papa/4` | `204` |
| Consultas analíticas | `GET /api/v1/analitica/{indicadores,por-categoria,baches}` | `200` |
| Resumen de inicio | `GET /api/v1/ordenes/resumen-inicio` | `200` |
| Notificaciones | `GET /api/v1/notificaciones` | `200` |
| Proyección de Bodega | `GET /api/v1/bodega/proyeccion?horno_id=1&horas=2` | `200`, 100 bultos y 1.233 kg fritos estimados |

Las escrituras quedaron reflejadas en la auditoría:

```text
 id |    recurso     | recurso_id |  accion   | usuario_id
----+----------------+------------+-----------+------------
  4 | orden          |         29 | crear     |          1
 11 | formula_orden  |         29 | guardar   |          1
 12 | orden          |         29 | iniciar   |          1
 13 | horno          |         24 | crear     |          1
 14 | saborizado     |         16 | crear     |          1
 15 | orden          |         29 | finalizar |          1
```

El listado completo incluye los eventos de creación de la orden, la fórmula,
la tanda de horno, la recepción de saborizado y la finalización.

## Hallazgo corregido: auditoría append-only y `RETURNING`

La primera creación de orden devolvió `500`. El registro de negocio se
insertaba, pero la auditoría fallaba con:

```text
psycopg.errors.InsufficientPrivilege: permission denied for table auditoria_operaciones
```

Causa: SQLAlchemy usa `INSERT ... RETURNING id` (y luego `SELECT` para refrescar
la fila). Al no tener `SELECT` sobre `auditoria_operaciones`, PostgreSQL
rechazaba la operación aunque el `INSERT` estuviera permitido.

Solución aplicada en `app/db/auditoria.py`:

```python
class EventoOperacion(Base):
    __tablename__ = "auditoria_operaciones"
    __table_args__ = {"implicit_returning": False}
```

Con `implicit_returning=False` el `INSERT` no pide columnas de vuelta y la API
no necesita ningún `SELECT` sobre la auditoría. Se agregó la prueba
`test_la_auditoria_se_inserta_sin_returning` en `tests/test_seguridad.py` para
evitar que la opción se quite sin darse cuenta.

Después del cambio, la orden se creó con `201` y la auditoría siguió
registrando eventos sin exponer su contenido a la API.

## Pruebas negativas

Ejecutadas directamente contra PostgreSQL con cada rol, después de la
corrección.

| Operación como `datacontrol_app` | Resultado |
|---|---|
| Crear tabla (`CREATE TABLE`) | `permission denied for schema public` |
| Leer `auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| Contar `auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| Editar `auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| Borrar `auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| Truncar `auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| Insertar migración falsa | `permission denied for table esquema_migraciones` |
| Insertar evento de auditoría simple | Correcto (`INSERT 0 1`) |

| Operación como `datacontrol_readonly` | Resultado |
|---|---|
| Leer `ordenes_produccion` | Correcto |
| Leer `usuarios` | `permission denied for table usuarios` |

## Verificación de seguridad

Salida relevante de `scripts/verificar_seguridad_bd.sql`:

```text
=== Privilegios peligrosos del usuario de la API ===
 puede_crear_bd | puede_crear_en_public | puede_insertar_migraciones | puede_leer_auditoria | puede_editar_auditoria | puede_borrar_auditoria
----------------+-----------------------+----------------------------+----------------------+------------------------+------------------------
 f              | f                     | f                          | f                    | f                      | f

=== Privilegios de escritura que sí debe tener ===
 lee_ordenes | crea_ordenes | escribe_auditoria
-------------+--------------+-------------------
 t           | t            | t

=== Tablas sin SELECT para el usuario de la API (revisar vacío) ===
 public       | auditoria_operaciones
```

La única tabla sin `SELECT` es la auditoría, tal como está diseñado.

## Pruebas automatizadas

| Comprobación | Resultado |
|---|---|
| Suite completa (`pytest -o addopts=''`) | `385 passed, 2 skipped` en 140,14 s |
| Pruebas de seguridad | `8 passed` |
| `ruff check app/db/auditoria.py tests/test_seguridad.py` | Sin hallazgos |

Las 2 pruebas omitidas son las de respaldo cifrado
(`tests/integration/test_backup_roundtrip.py`): la imagen Alpine de pruebas no
incluye `pg_dump`, `pg_restore` ni `age`, y CI las instala explícitamente.

Comando usado para la suite (montando `scripts`, que la imagen de desarrollo no
copia):

```bash
docker run --rm --network dc-f4-net \
  -v "$PWD/backdata/scripts:/code/scripts:ro" \
  -e TEST_DATABASE_URL='postgresql+psycopg://postgres:***@dc-staging-f2:5432/datacontrol_test' \
  datacontrol-api-test python -m pytest -o addopts='' -p no:warnings
```

## Conclusión

La separación de roles de la ruta A quedó validada de extremo a extremo:

- La API opera el flujo completo (orden, fórmula, horno, saborizado, cierre y
  Bodega) con `datacontrol_app`.
- No puede crear objetos ni tocar migraciones.
- No puede leer, editar, borrar ni truncar la auditoría, pero sí insertar
  eventos.
- El usuario de solo lectura no accede a credenciales ni sesiones.
- Las 385 pruebas automatizadas pasan con la conexión restringida.

## Revalidación del 28/12/2026 sobre V35

Tras fusionar V34 (`aceite palma`) y V35 (`categorias por aceite`) y aplicar el
arreglo del limitador (exención de `/salud`, `/vivo` y `/listo`), se repitió la
validación sobre una copia desechable (`dc_f4_v35`) restaurada desde la base
local y con los roles creados con `scripts/seguridad_roles.sql`:

| Comprobación | Resultado |
|---|---|
| `python -m app.db.cli_migraciones` como dueño (`datacontrol`) | `0` pendientes, salida `0` |
| API con `MIGRAR_AL_ARRANCAR=false` y `datacontrol_app` | arranca y responde |
| `/api/v1/vivo` × 130 seguidas | `200` en todas (sin `429`) |
| `POST /api/v1/auth/login`, catálogos, analítica y proyección de Bodega | `200` |
| `POST /api/v1/ordenes` (escritura + auditoría append-only) | `201`, evento registrado |
| `has_table_privilege('datacontrol_app', 'auditoria_operaciones', ...)` | `INSERT=t`, `SELECT=f`, `UPDATE=f` |
| `SELECT` sobre `auditoria_operaciones` / `CREATE TABLE` como `datacontrol_app` | `permission denied` |
| `ruff` + `pytest` sobre la rama rebaseada a `main` | limpio, 91,79 % de cobertura |

## Limpieza

Cuando termine la validación:

```bash
docker exec dc-staging-f2 dropdb -U postgres datacontrol_test
docker rm -f dc-api-f4 dc-staging-f2
docker network rm dc-f4-net
docker rmi datacontrol-api-test
```
