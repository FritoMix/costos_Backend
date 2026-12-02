# Dependencias y verificación de seguridad

Esta guía describe la comprobación declarada en la CI, no el estado permanente de las vulnerabilidades externas. Consultar el resultado de la ejecución correspondiente a cada commit antes de aprobar una actualización.

## Backend

- `requirements.txt` fija las versiones utilizadas por la imagen Python 3.12 de producción; `requirements-dev.txt` agrega Pytest, Ruff y pip-audit.
- GitHub Actions ejecuta `pip-audit -r requirements.txt --strict`, `ruff check app tests scripts/backup_postgres.py scripts/backup_render.py` y la suite Pytest con PostgreSQL 16 y cobertura mínima del 70 %.
- Dependabot abre solicitudes de actualización. Después de cambiar una dependencia revisar el lock/versión instalada, la compatibilidad de Python, los resultados de auditoría y las pruebas antes de integrarla.

Una ejecución aprobada solo acredita la revisión de dependencias en ese momento. No documentar un número fijo de vulnerabilidades como si fuera una garantía futura. Si se aceptara temporalmente una vulnerabilidad, registrar identificador, alcance, motivo y fecha de nueva revisión junto al cambio correspondiente.
