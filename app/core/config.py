"""
Configuracion central de la aplicacion.

Todo lo que cambia entre un computador de pruebas y el servidor real de la
fabrica (claves, host de la base de datos, duracion de la sesion) se lee
del archivo .env con pydantic-settings. En el codigo NUNCA hay contrasenas
escritas a mano.
"""

from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_network

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url


class Settings(BaseSettings):
    # --- Aplicacion ---
    app_name: str = "DATACONTROL"
    app_env: str = "development"
    tz: str = "America/Bogota"

    # --- Base de datos ---
    # Si el proveedor de nube entrega una URL completa (Render, Railway...),
    # se usa esa y se ignoran las piezas sueltas de abajo. El alias
    # DATABASE_URL es el nombre estandar que usan esos servicios.
    database_url_externa: str = Field(default="", alias="DATABASE_URL")

    postgres_user: str = "datacontrol"
    postgres_password: str = "datacontrol"
    postgres_db: str = "datacontrol"
    postgres_host: str = "db"
    postgres_port: int = 5432

    # --- Pool de conexiones ---
    # En local se carga poco y bastan unas pocas conexiones. En el servidor
    # real, con varios operarios metiendo datos a la vez, se sube el tamaño
    # con DATABASE_POOL_SIZE / DB_MAX_OVERFLOW. El maximo real lo pone
    # PostgreSQL (default: 100 conexiones).
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_recycle_segundos: int = Field(default=1800, ge=60)
    db_pool_timeout_segundos: int = Field(default=10, ge=1, le=120)
    db_connect_timeout_segundos: int = Field(default=5, ge=1, le=60)
    db_statement_timeout_ms: int = Field(default=30_000, ge=100, le=600_000)
    db_lock_timeout_ms: int = Field(default=5_000, ge=100, le=60_000)
    db_idle_transaction_timeout_ms: int = Field(default=60_000, ge=1000, le=600_000)

    # Aplicar las migraciones al arrancar la API. Imprescindible cuando no
    # hay contenedor de Flyway (despliegues en la nube). En local es
    # inofensivo: ve que Flyway ya las aplico y no repite nada.
    migrar_al_arrancar: bool = True

    # --- Seguridad (JWT) ---
    jwt_secret_key: str = "clave-de-desarrollo-cambiar-en-produccion"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    # Registro por hora (V17): bajo este numero de bultos sin parada anotada
    # la tanda queda con alerta; y un registro guardado mas de estos minutos
    # despues de terminar su hora tambien.
    bultos_minimos_tanda: int = Field(default=30, ge=0, le=999)
    minutos_tolerancia_registro: int = Field(default=60, ge=0, le=24 * 60)
    session_idle_minutes: int = Field(default=30, ge=1, le=480)
    login_account_attempts: int = Field(default=5, ge=2, le=100)
    login_ip_attempts: int = Field(default=20, ge=5, le=500)

    # --- Limite de peticiones (rate limiting) ---
    # 120/min por IP es de sobra para un operario humano. Se baja con
    # RATE_LIMIT_MINUTE si hace falta apretar la proteccion.
    rate_limit_minute: str = "120/minute"
    # Redes de proxies externos de confianza (CIDRs separadas por comas),
    # ademas de loopback y RFC 1918. Sirve cuando la API esta detras de un
    # proveedor que anade X-Forwarded-For (Vercel, Cloudflare, balanceador).
    # Solo se debe configurar si ese proxy SIEMPRE sobrescribe o anade la
    # cabecera: de lo contrario un cliente podria inventar su IP.
    proxy_confianza: str = ""

    # --- Cookie de sesion ---
    # El token de sesion viaja en una cookie HttpOnly: el JavaScript del
    # navegador NUNCA puede leerla, asi que un ataque XSS no puede robar la
    # sesion (a diferencia de guardarla en localStorage). El navegador la
    # envia sola en cada peticion a la API.
    cookie_nombre: str = "datacontrol_sesion"
    # Solo se manda por HTTPS. En desarrollo (http://localhost) tiene que ser
    # False o el navegador descarta la cookie; en produccion, con HTTPS, se
    # activa sola (ver la propiedad cookie_secure).
    cookie_secure_forzar: bool = False

    # --- CORS ---
    # Se lee como texto separado por comas (ver la propiedad origenes_cors).
    # Si se declarara como list[str], pydantic-settings exigiria escribirlo
    # en el .env como una lista JSON, que es mucho mas incomodo de mantener.
    cors_origins: str = "http://localhost:4200"

    # Umbral de latencia para emitir el evento `api.lento` en el log.
    # Sirve de señal temprana antes de que los usuarios reporten lentitud.
    log_latencia_ms: int = Field(default=1500, ge=100, le=60_000)

    # --- Administrador inicial ---
    admin_username: str = "admin"
    admin_nombre_completo: str = "Administrador DATACONTROL"
    admin_password: str = ""
    # Por defecto el administrador solo se crea la PRIMERA vez: si ya existe,
    # no se toca su contrasena (evita pisar un cambio hecho desde la pantalla
    # de Usuarios). Cuando se necesita recuperar el acceso en un despliegue
    # (contrasena perdida/desconocida), se pone ADMIN_RESET_PASSWORD=true y,
    # al arrancar, la contrasena del admin se restablece a ADMIN_PASSWORD.
    # Es un interruptor de un solo uso: se quita despues de entrar.
    admin_reset_password: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # populate_by_name: permite que el campo se llene tanto por su alias
        # (DATABASE_URL) como por su nombre en Python.
        populate_by_name=True,
    )

    @field_validator("proxy_confianza")
    @classmethod
    def validar_proxy_confianza(cls, valor: str) -> str:
        for entrada in valor.split(","):
            entrada = entrada.strip()
            if not entrada:
                continue
            try:
                ip_network(entrada, strict=False)
            except ValueError as exc:
                raise ValueError(f"PROXY_CONFIANZA contiene una red inválida: {entrada}") from exc
        return valor

    @property
    def redes_proxy_confianza(self) -> list[IPv4Network | IPv6Network]:
        """Redes adicionales cuyo X-Forwarded-For se acepta, ya validadas."""
        return [
            ip_network(entrada.strip(), strict=False)
            for entrada in self.proxy_confianza.split(",")
            if entrada.strip()
        ]

    @model_validator(mode="after")
    def validar_produccion(self) -> "Settings":
        if self.es_produccion:
            if len(self.jwt_secret_key.encode("utf-8")) < 32 or self.jwt_secret_key == (
                "clave-de-desarrollo-cambiar-en-produccion"
            ):
                raise ValueError("JWT_SECRET_KEY debe ser una clave propia de al menos 32 bytes.")
            if not self.origenes_cors or any(
                origen == "*" or not origen.startswith("https://")
                for origen in self.origenes_cors
            ):
                raise ValueError("CORS_ORIGINS debe contener orígenes HTTPS explícitos en producción.")
        return self

    @property
    def origenes_cors(self) -> list[str]:
        """CORS_ORIGINS=a,b,c -> ["a", "b", "c"]."""
        return [origen.strip() for origen in self.cors_origins.split(",") if origen.strip()]

    @property
    def database_url(self) -> str:
        """
        Cadena de conexion que usa SQLAlchemy para hablar con PostgreSQL.

        Dos formas de configurarla:
          1) DATABASE_URL completa. Es lo que entregan los servicios de nube
             (Render, Railway, Heroku...) y tiene prioridad.
          2) Las piezas sueltas POSTGRES_USER/PASSWORD/HOST/PORT/DB, que es
             lo comodo en local con Docker Compose.
        """
        if self.database_url_externa:
            return self._normalizar(self.database_url_externa)
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    @property
    def destino_base_datos(self) -> str:
        """
        A donde se esta intentando conectar, SIN la contrasena. Sirve para
        escribirlo en el log sin filtrar credenciales.
        """
        url = make_url(self.database_url)
        return f"{url.host}:{url.port or 5432}/{url.database}"

    @property
    def usa_host_de_compose(self) -> bool:
        """
        True cuando se va a conectar al host "db", que SOLO existe dentro de
        Docker Compose. Si esto pasa en un servidor de nube, es que falta
        configurar DATABASE_URL.
        """
        return not self.database_url_externa and self.postgres_host == "db"

    @staticmethod
    def _normalizar(url: str) -> str:
        """
        Ajusta la URL al driver que usamos (psycopg 3).

        Los proveedores entregan "postgres://" o "postgresql://"; SQLAlchemy
        necesita saber el driver, o intentaria usar psycopg2 (que no esta
        instalado).
        """
        url = url.strip()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def es_produccion(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def cookie_secure(self) -> bool:
        """
        La cookie de sesion se marca Secure (solo HTTPS) en produccion, o si
        se fuerza a mano. En desarrollo por HTTP queda en False para que el
        navegador no la rechace.
        """
        return self.es_produccion or self.cookie_secure_forzar


@lru_cache
def get_settings() -> Settings:
    """
    Instancia unica de la configuracion (se lee del entorno una sola vez).
    Se expone como funcion para poder sustituirla en las pruebas.
    """
    return Settings()


settings = get_settings()
