# DATACONTROL · backend

API de control de producción para Productos Alimenticios Fritomix SAS. Registra órdenes, fórmulas, trabajo de horno y saborizado, bodega de papa, catálogos, usuarios y análisis. El frontend se encuentra en `FritoMix/costos_frontend`.

## Documentación

- [Visión técnica y arquitectura](docs/PROYECTO.md). Módulos, tecnologías, datos, API, seguridad, ejecución y calidad.
- [Procesos y reglas de producción](docs/PROCESOS.md). Roles, estados, fórmulas, horno batch, saborizado y trazabilidad.
- [Operación, despliegue y mantenimiento](docs/OPERACION.md). Salud, conexiones y diagnóstico.
- [Autenticación y recuperación de acceso](docs/autenticacion.md).
- [Respaldos de Supabase a Google Drive](docs/RESPALDOS_DRIVE.md). Incluye los pasos de activación y verificación pendientes.
- [Refactorización de órdenes](docs/refactorizacion-servicio-ordenes.md) y [consultas y limpieza](docs/LIMPIEZA_Y_CONSULTAS.md).

## Desarrollo rápido

Requiere Python 3.12 y PostgreSQL. En una base de desarrollo aislada, configurar `DATABASE_URL`, `JWT_SECRET_KEY`, `ADMIN_PASSWORD`, `APP_ENV=development` y `CORS_ORIGINS=http://localhost:3000` en un `.env` local. El migrador aplica los scripts SQL pendientes al arrancar. No reutilizar una base real para pruebas de integración.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Con la API activa, consultar `/docs` para los esquemas y parámetros OpenAPI en desarrollo. La suite completa de integración exige `TEST_DATABASE_URL` con nombre terminado en `_test`; su fixture recrea el esquema `public`.

```bash
ruff check app tests scripts/backup_postgres.py scripts/backup_render.py
pytest tests/ -q
```

La [guía técnica](docs/PROYECTO.md) detalla la configuración de producción y la ejecución conjunta con Angular.
