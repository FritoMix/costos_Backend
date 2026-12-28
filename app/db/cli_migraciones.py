"""Aplica las migraciones pendientes sin arrancar la API.

Se usa cuando la API corre con `MIGRAR_AL_ARRANCAR=false` y las migraciones
se ejecutan como un paso separado del despliegue (por ejemplo, un job o un
pre-deploy de Render). Así, el usuario que atiende las peticiones puede ser
un rol sin permisos de DDL.

Uso:
    python -m app.db.cli_migraciones

Variables:
    DATABASE_URL_MIGRACIONES
        Cadena de conexión del usuario migrador. Si no existe, se usa la
        configuración normal de la aplicación (`DATABASE_URL` o `POSTGRES_*`).
        No se imprime la contraseña.

Código de salida:
    0  migraciones al día o aplicadas correctamente.
    1  error de conexión, integridad o migración.
"""

from __future__ import annotations

import logging
import os
import sys

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, settings
from app.db.migraciones import aplicar_migraciones_pendientes

logger = logging.getLogger("datacontrol.migraciones")


def _url_de_migraciones() -> str:
    """Prioriza el usuario migrador; si no está, usa la configuración normal."""
    cruda = os.getenv("DATABASE_URL_MIGRACIONES", "").strip()
    if cruda:
        return Settings._normalizar(cruda)
    return settings.database_url


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    url = _url_de_migraciones()
    # make_url evita imprimir la contraseña al mostrar el destino.
    destino = settings.destino_base_datos if url == settings.database_url else "DATABASE_URL_MIGRACIONES"
    engine = create_engine(url, pool_pre_ping=True)

    try:
        aplicadas = aplicar_migraciones_pendientes(engine)
    except (SQLAlchemyError, RuntimeError) as exc:
        logger.error(
            "No se pudieron aplicar las migraciones en %s (%s).",
            destino,
            type(exc).__name__,
        )
        return 1
    finally:
        engine.dispose()

    if aplicadas:
        logger.info("Migraciones aplicadas: %d.", aplicadas)
    else:
        logger.info("Base de datos al día; no había migraciones pendientes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
