-- ---------------------------------------------------------------------------
-- DATACONTROL - separación de roles y permisos de la base de datos
--
-- Objetivo:
--   * datacontrol_app       -> usuario de la API, solo DML (sin DDL).
--   * datacontrol_migrator  -> usuario exclusivo para migraciones (DDL).
--   * datacontrol_readonly  -> consulta de reportes/soporte (opcional).
--
-- Este script NO cambia contraseñas y NO mueve datos. Se ejecuta como
-- administrador de PostgreSQL (el usuario dueño de la base o un superusuario).
--
-- Uso recomendado:
--   1. Probar primero en una base temporal o en staging.
--   2. Ejecutar:
--        psql "$DATABASE_URL_ADMIN" \
--          -v db_name=datacontrol \
--          -v app_user=datacontrol_app \
--          -v migrator_user=datacontrol_migrator \
--          -v readonly_user=datacontrol_readonly \
--          -f scripts/seguridad_roles.sql
--   3. Asignar contraseñas de forma interactiva (no en el archivo):
--        \password datacontrol_app
--        \password datacontrol_migrator
--        \password datacontrol_readonly
--   4. Configurar la API con el usuario datacontrol_app.
--   5. Configurar el job de migraciones con datacontrol_migrator.
--
-- Importante: si la base es de Render/Supabase, el usuario administrador
-- puede no tener privilegios para crear roles. En ese caso, ejecutar el
-- script desde el panel SQL del proveedor con un usuario con CREATEROLE.
-- ---------------------------------------------------------------------------

\set ON_ERROR_STOP on

BEGIN;

-- Crear los roles si faltan. No se asignan contraseñas aquí.
SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
    :'app_user'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')
\gexec

SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
    :'migrator_user'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'migrator_user')
\gexec

SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
    :'readonly_user'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'readonly_user')
\gexec

-- Endurecer los roles de la API y de solo lectura si ya existían.
ALTER ROLE :"app_user" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE :"readonly_user" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

-- Importante: si migrator_user es el usuario dueño actual (por ejemplo
-- datacontrol) o un superusuario del proveedor (por ejemplo postgres), NO
-- se alteran sus atributos aquí. Ese rol conserva la propiedad de las tablas
-- y solo se usa para migrar. Si se quiere un migrador nuevo y separado,
-- crear la propiedad con REASSIGN OWNED en una fase aparte.

-- Conexión y esquema.
GRANT CONNECT ON DATABASE :"db_name" TO :"app_user", :"migrator_user", :"readonly_user";

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app_user", :"readonly_user";
GRANT USAGE, CREATE ON SCHEMA public TO :"migrator_user";

-- Objetos existentes.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO :"app_user";

GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"readonly_user";
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO :"readonly_user";

-- Objetos que cree el usuario de migraciones en el futuro.
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
    GRANT SELECT ON TABLES TO :"readonly_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
    GRANT SELECT ON SEQUENCES TO :"readonly_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
    GRANT EXECUTE ON FUNCTIONS TO :"app_user";

-- La API no debe poder modificar el historial de migraciones ni la auditoría.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON esquema_migraciones FROM :"app_user";
GRANT SELECT ON esquema_migraciones TO :"app_user";

-- Auditoría append-only: la API solo puede insertar, nunca leer el historial
-- completo, editarlo ni borrarlo. Si algún día se agrega una pantalla de
-- auditoría, se concede SELECT de forma explícita y consciente.
REVOKE SELECT, UPDATE, DELETE, TRUNCATE ON auditoria_operaciones FROM :"app_user";
GRANT INSERT ON auditoria_operaciones TO :"app_user";

-- El rol de solo lectura no debe ver credenciales, sesiones ni códigos.
REVOKE ALL ON usuarios, sesiones_usuario, codigos_recuperacion, codigos_correo,
    configuracion_correo, auditoria_operaciones FROM :"readonly_user";

-- La API tampoco necesita crear bases, roles ni extensiones.
REVOKE CREATE ON DATABASE :"db_name" FROM :"app_user", :"readonly_user";

COMMIT;

-- ---------------------------------------------------------------------------
-- Comprobación rápida (opcional, ejecutar aparte):
--
--   \du datacontrol_app
--   \du datacontrol_migrator
--   SELECT has_table_privilege('datacontrol_app', 'auditoria_operaciones', 'UPDATE');
--     -- Debe devolver false.
--   SELECT has_table_privilege('datacontrol_app', 'auditoria_operaciones', 'INSERT');
--     -- Debe devolver true.
--
-- Rollback (solo si se aborta el cambio y ningún objeto pertenece a los roles):
--   REVOKE ALL ON DATABASE datacontrol FROM datacontrol_app, datacontrol_migrator, datacontrol_readonly;
--   DROP ROLE datacontrol_app, datacontrol_migrator, datacontrol_readonly;
-- ---------------------------------------------------------------------------
