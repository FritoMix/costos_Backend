-- ---------------------------------------------------------------------------
-- DATACONTROL - verificación de seguridad de la base de datos
--
-- Solo lectura. No modifica permisos ni datos.
--
-- Uso:
--   psql "$DATABASE_URL_ADMIN" -v app_user=datacontrol_app \
--     -f scripts/verificar_seguridad_bd.sql
-- ---------------------------------------------------------------------------

\set ON_ERROR_STOP on

\echo '=== Versión del servidor y TLS ==='
SHOW server_version;
SHOW ssl;

\echo '=== Roles de la aplicación ==='
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolcanlogin, rolbypassrls
FROM pg_roles
WHERE rolname IN (:'app_user', 'datacontrol_migrator', 'datacontrol_readonly')
ORDER BY rolname;

\echo '=== Superusuarios (debe ser el mínimo necesario) ==='
SELECT usename FROM pg_user WHERE usesuper ORDER BY usename;

\echo '=== ¿Público puede crear objetos en public? (debe ser false) ==='
SELECT has_schema_privilege('public', 'public', 'CREATE') AS public_puede_crear;

\echo '=== Privilegios peligrosos del usuario de la API ==='
SELECT
    has_database_privilege(:'app_user', current_database(), 'CREATE') AS puede_crear_bd,
    has_schema_privilege(:'app_user', 'public', 'CREATE') AS puede_crear_en_public,
    has_table_privilege(:'app_user', 'esquema_migraciones', 'INSERT') AS puede_insertar_migraciones,
    has_table_privilege(:'app_user', 'auditoria_operaciones', 'SELECT') AS puede_leer_auditoria,
    has_table_privilege(:'app_user', 'auditoria_operaciones', 'UPDATE') AS puede_editar_auditoria,
    has_table_privilege(:'app_user', 'auditoria_operaciones', 'DELETE') AS puede_borrar_auditoria;

\echo '=== Privilegios de escritura que sí debe tener ==='
SELECT
    has_table_privilege(:'app_user', 'ordenes_produccion', 'SELECT') AS lee_ordenes,
    has_table_privilege(:'app_user', 'ordenes_produccion', 'INSERT') AS crea_ordenes,
    has_table_privilege(:'app_user', 'auditoria_operaciones', 'INSERT') AS escribe_auditoria;

\echo '=== Tablas sin SELECT para el usuario de la API (revisar vacío) ==='
SELECT table_schema, table_name
FROM information_schema.tables t
WHERE t.table_schema = 'public'
  AND t.table_type = 'BASE TABLE'
  AND NOT has_table_privilege(:'app_user', format('%I.%I', t.table_schema, t.table_name), 'SELECT')
ORDER BY table_name;

\echo '=== Conexiones y actividad ==='
SELECT count(*) AS conexiones_totales,
       count(*) FILTER (WHERE state = 'active') AS activas,
       count(*) FILTER (WHERE state = 'idle in transaction') AS idle_en_transaccion
FROM pg_stat_activity
WHERE datname = current_database();

SELECT pid, usename, state, wait_event_type,
       now() - query_start AS duracion,
       left(query, 120) AS consulta
FROM pg_stat_activity
WHERE datname = current_database()
  AND state <> 'idle'
ORDER BY duracion DESC
LIMIT 10;

\echo '=== Tamaño y salud general ==='
SELECT pg_size_pretty(pg_database_size(current_database())) AS tamano_bd;
SELECT datname, numbackends, xact_commit, xact_rollback, deadlocks
FROM pg_stat_database
WHERE datname = current_database();

\echo '=== Sesiones y códigos vigentes ==='
SELECT count(*) AS sesiones_abiertas FROM sesiones_usuario;
SELECT count(*) AS codigos_admin_vigentes
FROM codigos_recuperacion WHERE usado_en IS NULL;
SELECT estado_envio, count(*) AS cantidad
FROM codigos_correo
WHERE expira_en > now()
GROUP BY estado_envio
ORDER BY estado_envio;

\echo '=== Auditoría ==='
SELECT count(*) AS eventos_auditoria FROM auditoria_operaciones;
SELECT max(creado_en) AS ultimo_evento FROM auditoria_operaciones;

\echo '=== Migraciones aplicadas ==='
SELECT version, aplicada_en
FROM esquema_migraciones
ORDER BY version DESC
LIMIT 5;
