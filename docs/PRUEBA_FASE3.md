# Prueba local de la Fase 3 — migraciones separadas de la API

**Fecha:** 07/12/2026.
**Alcance:** base desechable y API temporal, sin producción y sin la base de
desarrollo.
**Ruta aplicada:** A (el dueño actual migra; la API usa `datacontrol_app`).

## Entorno de prueba

| Elemento | Valor |
|---|---|
| Base temporal | contenedor `dc-staging-f2`, `127.0.0.1:55435` |
| Esquema | V33, 33 migraciones aplicadas |
| API temporal | contenedor `dc-api-f3`, puerto `58000` |
| Usuario de la API | `datacontrol_app` |
| Usuario de migraciones | `datacontrol` (dueño actual) |
| `MIGRAR_AL_ARRANCAR` | `false` |

Las contraseñas de prueba se asignaron únicamente dentro de los contenedores
temporales y no se registran aquí.

## Paso 1 — Migraciones con el usuario dueño

```bash
docker run --rm --network host \
  -e APP_ENV=development \
  -e DATABASE_URL='postgresql+psycopg://datacontrol_app:***@127.0.0.1:55435/datacontrol' \
  -e DATABASE_URL_MIGRACIONES='postgresql+psycopg://datacontrol:***@127.0.0.1:55435/datacontrol' \
  datacontrol-api python -m app.db.cli_migraciones
```

Resultado:

```text
Migraciones aplicadas: 0
Base de datos al día; no había migraciones pendientes.
```

## Paso 2 — API conectada como `datacontrol_app`

Configuración usada:

```dotenv
APP_ENV=development
MIGRAR_AL_ARRANCAR=false
DATABASE_URL=postgresql+psycopg://datacontrol_app:***@127.0.0.1:55435/datacontrol
```

Resultados:

| Prueba | Resultado |
|---|---|
| `GET /api/v1/salud` | `200`, `base_de_datos: conectada` |
| `GET /api/v1/listo` | `200` |
| `POST /api/v1/auth/login` | `200`, cookie `HttpOnly`, `SameSite=strict` |
| `GET /api/v1/auth/yo` | `200` |
| `GET /api/v1/ordenes` | `200`, lectura de las 27 órdenes |
| Conexiones del API en `pg_stat_activity` | solo `datacontrol_app` |
| Líneas de migración al arrancar | ninguna (correcto) |

El esquema siguió en V33 y no hubo intentos de DDL por parte de la API.

## Conclusión

La separación funciona: la API atiende peticiones, autentica y lee datos de
negocio usando `datacontrol_app`, mientras las migraciones se ejecutan aparte
con el usuario dueño. La API no intenta migrar al arrancar.

## Nota para producción

En producción hay que usar además:

```dotenv
APP_ENV=production
JWT_SECRET_KEY=<clave propia de al menos 32 bytes>
DATABASE_URL=postgresql+psycopg://datacontrol_app:***@host:5432/datacontrol?sslmode=require
```

La cookie `Secure` exige HTTPS. El restablecimiento de administrador usado en
esta prueba (`ADMIN_RESET_PASSWORD=true`) fue solo para la base temporal y no
debe quedar activo.

## Limpieza

```bash
docker rm -f dc-api-f3 dc-staging-f2
rm -f /tmp/dc_f2.dump /tmp/dc_f3.*
```
