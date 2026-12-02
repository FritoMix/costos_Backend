# DATACONTROL · documentación técnica

Estado de referencia: `costos_Backend` en `e7cb686` y `costos_frontend` en `848fce8`, revisados el 1 de diciembre de 2026. El código y la configuración del entorno desplegado pueden evolucionar por separado. Esta guía describe lo implementado en esas revisiones; las guías de operación enlazadas contienen procedimientos específicos.

## 1. Alcance y arquitectura

DATACONTROL registra la producción por orden en varias líneas, controla la mezcla de papa, la ocupación de hornos, las tandas o lotes, la recepción de saborizado y los indicadores. Los administradores mantienen catálogos, usuarios y parámetros productivos.

| Capa | Tecnología y ubicación | Responsabilidad |
| --- | --- | --- |
| Interfaz | Angular 22, TypeScript 6, Signals, RxJS, Tailwind CSS 4, `costos_frontend/src/app` | Pantallas, formularios, navegación y presentación |
| API | Python 3.12, FastAPI, Pydantic 2, `app/api` y `app/modules` | Contratos HTTP, permisos y procesos de negocio |
| Datos | PostgreSQL, SQLAlchemy 2, psycopg 3, `app/db` y `migraciones` | Persistencia, transacciones, restricciones y migraciones |
| Sesiones | JWT firmado, cookie HttpOnly, sesiones persistentes en PostgreSQL | Autenticación y revocación |
| Exportación | openpyxl y CSV, `app/modules/analitica` | Indicadores y archivos descargables |
| Despliegue previsto | Render para API, Supabase para PostgreSQL, Vercel para Angular | Infraestructura configurada en `render.yaml` y `vercel.json` |
| Verificación | Pytest, Ruff, pip-audit, Karma, ESLint, Playwright, npm audit, k6 | Calidad y flujos HTTP sobre un stack desechable |

El navegador llama a `/api/v1` en su mismo origen. En desarrollo Angular utiliza `proxy.conf.json`; el frontend servido por Nginx utiliza `nginx.conf`; Vercel reescribe `/api/*` hacia Render. La API no se consume directamente desde otro origen en los flujos normales de la interfaz. La conexión PostgreSQL la establece exclusivamente la API.

## 2. Estructura de repositorios

| Backend | Función |
| --- | --- |
| `app/main.py`, `app/api` | Inicio, middleware, registro de rutas, salud, errores y mediciones |
| `app/core` | Configuración, seguridad, tiempo, límites, cache y errores propios |
| `app/db` | Sesión, migrador, transacciones, auditoría e idempotencia |
| `app/modules/identidad` | Usuarios, roles, login, sesiones y recuperación |
| `app/modules/catalogos` | Productos, categorías, hornos, líneas, turnos, sabores, aceite y parámetros |
| `app/modules/bodega` | Referencias de papa y proyecciones |
| `app/modules/produccion` | Órdenes, fórmulas, horno, saborizado, estados y cálculos |
| `app/modules/analitica`, `app/modules/notificaciones` | KPIs, exportaciones y avisos |
| `migraciones`, `tests`, `loadtests`, `scripts`, `deploy` | Esquema, pruebas, carga, mantenimiento y respaldos |

El router recibe datos tipados y llama a servicios. Los modelos SQLAlchemy describen las tablas y los schemas Pydantic el contrato de entrada y salida. Las reglas de estados, límites y cálculos compartidos se ubican en `app/modules/produccion/dominio`. Las escrituras críticas usan `@atomica`, bloqueo de orden y auditoría en la misma operación. Las órdenes conservan una fachada estable en `servicios/ordenes.py` con lectura, numeración, validaciones y cantidades extraídas a archivos propios.

La interfaz organiza pantallas en `src/app/features`, tipos de datos en `core/modelos`, acceso a API en `core/servicios`, guards e interceptores en `core`, y componentes compartidos en `ui`. `app.routes.ts` carga las pantallas bajo demanda. `layout/shell.component.ts` muestra los módulos según rol y usa el estado del router para marcar la sección activa también en subrutas.

## 3. Datos y migraciones

Hay 33 scripts numerados `V1` a `V33` en `migraciones/` y un manifiesto SHA-256 en `checksums.json`. La secuencia cubre el esquema inicial, sesiones, auditoría, fórmulas, líneas, tipos de horno, recuperación de acceso y estado de entrega del correo. Al arrancar, el backend puede aplicar pendientes con `MIGRAR_AL_ARRANCAR=true`; el migrador compara checksums, versiones propias y el historial de Flyway y adquiere un bloqueo transaccional de PostgreSQL. Utilizar un solo mecanismo de ejecución de migraciones por despliegue. Agregar versiones nuevas sin reescribir los scripts aplicados.

Entidades principales: `ordenes_produccion` con `orden_referencias`, plantillas `formulas_papa` con `formula_papa_referencias`, `registro_horno` con sus referencias y desperdicios, `registro_saborizado` con `canastillas`, `referencias_papa`, catálogos de líneas y hornos, `usuarios`, `sesiones_usuario`, `auditoria_operaciones` y `operaciones_idempotentes`. La fórmula aplicada a una orden queda copiada para preservar su composición histórica. Los cambios de estado y las correcciones generan eventos auditables.

Las cantidades y medidas calculadas se guardan con `Decimal`/`Numeric` donde corresponde. Los cálculos de producción usan funciones de dominio con reglas explícitas de redondeo; los litros y kg de aceite se redondean a dos decimales con `ROUND_HALF_UP`. Consultar `dominio/calculos.py` y las columnas concretas de cada modelo antes de añadir una unidad o modificar una fórmula.

## 4. Contrato HTTP

Prefijo común `/api/v1`. OpenAPI en `/openapi.json` y la interfaz `/docs` cuando el entorno no es producción. Los siguientes grupos son puntos de entrada; consultar OpenAPI para cuerpos, filtros y errores precisos.

| Grupo | Operaciones principales |
| --- | --- |
| `/auth`, `/usuarios` | Login, sesión, actividad, contraseñas, correo y códigos de recuperación, gestión de usuarios y roles |
| `/catalogos` | Líneas, variedades, categorías, productos, hornos, capacidad, sabores, turnos, aceite, densidad y configuración |
| `/bodega/referencias-papa`, `/bodega/formulas-papa`, `/bodega/formula-noche`, `/bodega/ordenes` | Existencias de referencia y parámetros, plantillas, fórmula nocturna y asignación por orden |
| `/ordenes` | Alta, listado paginado, detalle, inicio, fin, cancelación, fórmula, registros de horno y recepciones |
| `/analitica` | Indicadores, categorías, baches paginados, CSV, Excel e informe diario |
| `/notificaciones` | Pendientes y marcado como leído |
| `/vivo`, `/listo`, `/salud`, `/mediciones/turno` | Salud y telemetría de operaciones |

`GET /ordenes/pagina` usa `pagina` y `tamano` (máximo 100). `GET /analitica/baches/pagina` entrega `items` y `hay_siguiente`. `GET /analitica/informe-diario.xlsx` descarga el informe del día de planta, con la fecha calculada en `America/Bogota`. Las exportaciones generales admiten filtros del módulo de Análisis. Las escrituras devuelven errores de validación o permisos, `409` para corrección obsoleta y `503` ante fallos temporales controlados. `X-Request-ID` permite correlacionar solicitudes.

## 5. Seguridad y permisos

Roles presentes: `admin`, `supervisor`, `bodeguero`, `operario_horno` y `operario_saborizado`. Los guards del frontend controlan navegación y las dependencias del backend vuelven a comprobar permisos y, en ciertos casos, autoría y línea de producción. La matriz funcional está en [PROCESOS.md](PROCESOS.md); para un endpoint concreto prevalece la dependencia declarada en su router.

El JWT se almacena en cookie `HttpOnly`, `SameSite=Strict` y `Secure` en producción. El servidor conserva un hash de la sesión, valida inactividad y expiración absoluta, y revoca al cerrar sesión o cambiar la contraseña. `APP_ENV=production` exige un `JWT_SECRET_KEY` propio de al menos 32 bytes y orígenes HTTPS explícitos en `CORS_ORIGINS`. El backend limita intentos por cuenta/IP; Nginx suma un límite para login. La recuperación contempla contraseña temporal supervisada, códigos personales del administrador y correo verificado mediante Google Apps Script configurado por un administrador. Ver [autenticacion.md](autenticacion.md) para la comprobación personal del buzón y el historial de las migraciones V30–V33. No publicar contraseñas, URL de base, códigos ni tokens en el repositorio.

## 6. Desarrollo y ambientes

Se necesitan Python 3.12, Node.js 24, npm y una instancia PostgreSQL accesible. Los lockfiles y `requirements.txt` fijan el conjunto efectivo de dependencias. Crear una base de desarrollo vacía, un administrador inicial y un `.env` local ignorado por Git. Configurar, como mínimo:

```dotenv
APP_ENV=development
DATABASE_URL=postgresql+psycopg://USUARIO:CLAVE@HOST:5432/datacontrol_dev
JWT_SECRET_KEY=SECRETO_LOCAL_DE_DESARROLLO
ADMIN_PASSWORD=CLAVE_LOCAL_DEL_ADMINISTRADOR
CORS_ORIGINS=http://localhost:3000
MIGRAR_AL_ARRANCAR=true
```

Iniciar la API con `uvicorn app.main:app --reload --port 8000`. En el frontend ejecutar `npm ci` y `npm run dev`; abrir `http://localhost:3000`. El proxy lleva `/api` a `localhost:8000`. En producción, `render.yaml` construye el `Dockerfile`, verifica `/api/v1/listo` y requiere configurar `DATABASE_URL`, `ADMIN_PASSWORD` y `CORS_ORIGINS` en Render; el frontend compila con `npm run build` y Vercel publica `dist/frontend/browser`. La URL destino del proxy se configura en `vercel.json`.

La aplicación usa `APP_ENV=production` para endurecer la configuración. Antes de habilitar tráfico, comprobar migraciones, `/api/v1/listo`, login, una orden de prueba en entorno aislado y la versión del frontend conectada a la API correspondiente. No utilizar la suite de integración ni los E2E contra Supabase de producción: el fixture de integración recrea el esquema de su base de pruebas.

## 7. Pruebas, observabilidad y continuidad

En backend: `pip install -r requirements-dev.txt`, `ruff check app tests scripts/backup_postgres.py scripts/backup_render.py` y `pytest tests/ -q`. Para integración definir `TEST_DATABASE_URL` con nombre terminado en `_test`; el fixture borra y recrea `public`. En frontend: `npm ci`, `npm run lint`, `npm test -- --watch=false --browsers=ChromeHeadless`, `npm run build` y `npm run test:e2e` sobre el stack Docker local. GitHub Actions ejecuta también auditorías de dependencias, imagen de respaldo y carga de lecturas con k6. Consultar [README del frontend](https://github.com/FritoMix/costos_frontend/blob/main/README.md) para variables de E2E.

Los logs de producción son JSON. `/vivo` comprueba el proceso, `/listo` una conexión PostgreSQL. `POST /mediciones/turno` recibe cuatro acciones instrumentadas de la interfaz: abrir KPI, abrir nueva orden, guardar tanda y guardar recepción. Las métricas dependen del volumen real y se interpretan junto a logs y errores. [OPERACION.md](OPERACION.md) detalla límites de conexiones, consultas y recuperación ante fallos.

Existe código y plantilla para respaldo cifrado con `age`, transferencia mediante `rclone` y prueba de restauración. [RESPALDOS_DRIVE.md](RESPALDOS_DRIVE.md) indica los pasos para Supabase Free, Render y Drive personal. La plantilla no acredita que exista una tarea activada ni una copia reciente: confirmar ejecución y restauración independientes antes de depender de ese respaldo. La recuperación a un punto en el tiempo mediante WAL no está implementada en los scripts.

## 8. Cambios recientes a mantener sincronizados

- Líneas de producción y unidades por línea, fórmulas activas por producto y fórmulas nocturnas con confirmación de Bodega.
- Horno batch con un registro por orden; corrección parcial de baches y litros, verificación de valores anteriores y auditoría. La interfaz muestra la corrección al autor o administrador cuando la orden continúa activa.
- Recuperación por correo con verificación personal del buzón y seguimiento de entrega de códigos. Ver V29–V33 y la guía de autenticación.
- Informe diario Excel desde Inicio, listados paginados, análisis KPI y mediciones del turno.
- Barra de navegación superior con resaltado ligado a la ruta real, formularios con protección de cambios y controles ante duplicaciones.

Ante una modificación funcional actualizar el contrato Pydantic, servicio y restricciones o migración cuando proceda, el modelo y servicio Angular, las pruebas del flujo y este índice. La evidencia del comportamiento está en la implementación y en el CI de cada cambio.
