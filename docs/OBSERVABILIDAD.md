# Observabilidad y alertas — DATACONTROL

Estado: señales implementadas en código; **alertas externas pendientes de activar**
en el servidor de producción. No se ha modificado `render.yaml` ni Vercel.

## 1. Señales emitidas por la API

En `APP_ENV=production` los logs salen por `stdout` en una sola línea JSON
(`FormatoJSON` en `app/main.py`). Cada línea lleva `hora`, `nivel`, `logger` y
`mensaje`; los eventos de alerta añaden los campos `evento`, `estado`,
`latencia_ms` y `request_id` (nunca cabeceras, parámetros ni cuerpo).

| Evento | Nivel | Condición |
|---|---|---|
| `api.error_5xx` | `ERROR` | Cualquier respuesta `>= 500`, incluidas excepciones no controladas |
| `api.lento` | `WARNING` | Duración `>= LOG_LATENCIA_MS` (1500 ms por defecto) y estado `< 500` |

El `request_id` se devuelve al navegador en `X-Request-ID` y se propaga en la
cabecera entrante del mismo nombre cuando es válida. `X-Operacion-ID` permite
relacionar varias peticiones de una misma acción del operario.

Las revisiones de salud (`/api/v1/salud`, `/vivo`, `/listo`) no generan línea de
log cuando responden `200`, pero **sí** cuando fallan (`>= 400`), por lo que
`/listo` en `503` dispara `api.error_5xx` y puede alertar de pérdida de base.

Configuración opcional:

| Variable | Valor | Uso |
|---|---|---|
| `LOG_LATENCIA_MS` | `1500` (100–60 000) | Umbral del evento `api.lento` |

## 2. Señales del frontend (chunks obsoletos)

`ManejadorErrores` (`frontdata/src/app/core/servicios/manejador-errores.service.ts`)
recarga una sola vez cuando un despliegue deja un chunk viejo (PWA) y emite por
consola un objeto JSON con `evento: "chunk_obsoleto"`, `recarga: true|false`,
`origen: "frontend"` y `hora`. Si la recarga ya se usó en los últimos 60 s,
`recarga: false` indica un fallo persistente (no solo un despliegue).

El aviso normal de nueva versión sigue en `ActualizacionesService`, sin cambios.

## 3. Reglas de alerta recomendadas (pendientes de configurar en el servidor)

Ajustar los umbrales al volumen real de la planta antes de activarlas:

1. **Errores del servidor:** `evento == "api.error_5xx"` más de 3 veces en 5 min
   → aviso operativo. Una sola ocurrencia en `/listo` también merece aviso.
2. **Latencia:** `p95(latencia_ms)` de rutas `/api/*` superior a 3 000 ms durante
   10 min, o más de 10 eventos `api.lento` en 5 min.
3. **Disponibilidad:** 2 comprobaciones seguidas de `/api/v1/vivo` o `/listo` con
   estado distinto de `200`.
4. **Errores de chunks:** el evento `chunk_obsoleto` con `recarga: false` en la
   consola del navegador, capturado con Sentry (SDK de navegador) o la herramienta
   de monitorización de la empresa; `recarga: true` es informativo y no debe
   despertar a nadie.
5. **Respaldos:** fallo del Cron Job o antigüedad de la última copia superior al
   RPO acordado (ver `RESPALDOS_DRIVE.md`).

En Render, las reglas se configuran sobre el *log drain* del servicio con
consultas sobre el JSON de `stdout`. Para capturar también los eventos del
navegador hace falta un SDK de frontend (p. ej. Sentry Browser) o un recogedor
de consola; **no hay DSN configurado** y no se añadió ninguna dependencia nueva.
Nunca poner el DSN ni secretos en el repositorio.

## 4. Verificación local

```bash
pytest tests/test_disponibilidad.py -q
ruff check .
```

Los tests comprueban el contenido JSON de `api.error_5xx` y `api.lento`, el
`request_id` y que un mensaje de excepción con supuesta credencial no aparece
en el log.
