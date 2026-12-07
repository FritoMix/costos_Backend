# Despliegue de la separación de roles de base de datos

**Estado:** preparado, **sin aplicar** en staging ni en producción.
**Fecha:** 07/12/2026.
**Alcance:** pasar la API a `datacontrol_app` y ejecutar las migraciones con
el usuario dueño, primero en staging y después en producción.

Documentos relacionados:

- `SEGURIDAD_BASE_DATOS.md` — diseño de roles, permisos y rollback.
- `PRUEBA_FASE2.md`, `PRUEBA_FASE3.md`, `PRUEBA_FASE4.md` — evidencia local.
- `scripts/seguridad_roles.sql` — creación y endurecimiento de roles.
- `scripts/verificar_seguridad_bd.sql` — verificación de solo lectura.
- `app/db/cli_migraciones.py` — migraciones sin arrancar la API.

> **Regla de oro:** primero se despliega el código que permite insertar la
> auditoría sin `SELECT` (`EventoOperacion.__table__.implicit_returning =
> False`); solo después se cambia `DATABASE_URL` al rol restringido. Si se
> cambia el rol antes, la API vieja fallará al registrar la auditoría.

---

## 1. Decisión aplicada: ruta A

Este runbook usa la **ruta A**:

| Pieza | Usuario | Uso |
|---|---|---|
| API en ejecución | `datacontrol_app` | Solo DML; sin DDL ni auditoría legible |
| Migraciones | **dueño actual de las tablas** | DDL y propietario de objetos |
| Reportes/soporte | `datacontrol_readonly` | Solo `SELECT`, opcional |

En la ruta A **no se crea un migrador nuevo ni se transfieren tablas**. El
usuario que ya es dueño (`datacontrol`, el usuario por defecto de Render, etc.)
sigue migrando. Por eso, al ejecutar el script, `migrator_user` debe ser el
nombre de ese dueño actual, **no** `datacontrol_migrator`.

La ruta B (migrador dedicado con `REASSIGN OWNED`) queda para una fase
posterior, con backup y ventana propias. No mezclar ambas rutas.

### Aislamiento de credenciales

El objetivo es que la API **no tenga** la contraseña del dueño. Por eso:

- El servicio web de Render solo recibe `DATABASE_URL` (usuario
  `datacontrol_app`).
- `DATABASE_URL_MIGRACIONES` (usuario dueño) se usa desde un paso externo:
  una máquina segura, un job de CI o un one-off job con su propio entorno.
- No se recomienda dejar `DATABASE_URL_MIGRACIONES` en las variables del
  servicio web: el proceso de la API podría leerla y se perdería parte del
  aislamiento.

`preDeployCommand` de Render es cómodo, pero ejecuta el comando con las mismas
variables del servicio. Si se usa, el dueño queda expuesto al runtime de la
API. La variante con `preDeployCommand` se documenta más abajo, marcada como
**opción con riesgo aceptado**.

---

## 2. Prerrequisitos

Antes de tocar staging:

- [ ] Backup reciente y **restauración probada**.
- [ ] Ventana de mantenimiento acordada (producción).
- [ ] Acceso al panel de Render y a la base.
- [ ] URL externa de la base (con TLS) para el paso de migraciones.
- [ ] Gestor de contraseñas para guardar las credenciales nuevas.
- [ ] Código de la rama `seguridad/roles-bd` revisado y aprobado.
- [ ] Confirmar que el despliegue incluye el cambio de auditoría de la Fase 4.

No pegar URLs con contraseña en el chat, en capturas, en issues ni en el
historial del shell. Usar el gestor de secretos o `read -s`.

### 2.1 Comprobar el usuario administrador

Conectarse con la URL del dueño actual (la que hoy usa la API) y verificar:

```sql
SELECT current_user,
       r.rolsuper,
       r.rolcreatedb,
       r.rolcreaterole,
       r.rolbypassrls
FROM pg_roles r
WHERE r.rolname = current_user;

SELECT current_database(),
       pg_get_userbyid(datdba) AS dueno_base
FROM pg_database
WHERE datname = current_database();

SELECT nspname,
       pg_get_userbyid(nspowner) AS dueno_esquema
FROM pg_namespace
WHERE nspname = 'public';
```

Se necesita `rolcreaterole = true` o un superusuario para crear los roles. En
Render el usuario por defecto suele tener `CREATEROLE`, pero hay que
confirmarlo, no asumirlo. Si no lo tiene, ejecutar el script desde el panel SQL
del proveedor o pedir soporte; no continuar a ciegas.

---

## 3. Crear y verificar los roles (staging)

### 3.1 Ejecutar el script

Desde `backdata`, con la URL del dueño actual:

```bash
cd backdata

psql "$DATABASE_URL_ADMIN" \
  -v db_name=datacontrol \
  -v app_user=datacontrol_app \
  -v migrator_user=datacontrol \
  -v readonly_user=datacontrol_readonly \
  -f scripts/seguridad_roles.sql
```

Sustituir `datacontrol` por el dueño real:

- En local: `datacontrol`.
- En Render: el usuario por defecto de la base.
- En Supabase: el rol dueño (normalmente `postgres`).

El script no asigna contraseñas y no mueve datos. Es idempotente para los
roles: si ya existen, los endurece.

### 3.2 Asignar contraseñas

En una sesión interactiva, para que la contraseña no quede en el historial:

```bash
psql "$DATABASE_URL_ADMIN"
```

```text
\password datacontrol_app
\password datacontrol_readonly
\q
```

Generar contraseñas largas y únicas (por ejemplo, con un gestor de
contraseñas). No reutilizar la del dueño. Guardarlas en el gestor, no en el
repositorio.

Si el proveedor no permite `\password`, usar su panel de usuarios o una sesión
segura con `ALTER ROLE ... PASSWORD`. No dejar la contraseña en un archivo sin
cifrar.

### 3.3 Verificar permisos

```bash
psql "$DATABASE_URL_ADMIN" \
  -v app_user=datacontrol_app \
  -f scripts/verificar_seguridad_bd.sql
```

Resultado esperado:

```text
puede_crear_bd | puede_crear_en_public | puede_insertar_migraciones |
puede_leer_auditoria | puede_editar_auditoria | puede_borrar_auditoria
---------------+-----------------------+--------------------------+...
f              | f                     | f                        | f | f | f

lee_ordenes | crea_ordenes | escribe_auditoria
------------+--------------+-------------------
t           | t            | t

Tablas sin SELECT para la API: auditoria_operaciones
```

También se puede comprobar directamente:

```sql
SELECT has_schema_privilege('datacontrol_app', 'public', 'CREATE');      -- false
SELECT has_database_privilege('datacontrol_app', current_database(), 'CREATE'); -- false
SELECT has_table_privilege('datacontrol_app', 'auditoria_operaciones', 'SELECT'); -- false
SELECT has_table_privilege('datacontrol_app', 'auditoria_operaciones', 'INSERT'); -- true
```

### 3.4 Probar la conexión de la API

Con la URL del rol restringido:

```bash
psql "$DATABASE_URL_APP" -c "SELECT current_user, current_database();"
```

Debe devolver `datacontrol_app`. Probar que el DDL falla:

```bash
psql "$DATABASE_URL_APP" -c "CREATE TABLE prueba_rol_app (id int);"
```

Debe responder `permission denied for schema public`.

---

## 4. Migraciones antes del cambio de rol

El CLI usa `DATABASE_URL_MIGRACIONES` si existe; si no, cae en la
configuración normal. Para la ruta A, esa URL es la del dueño actual.

### Opción recomendada: paso externo

Desde `backdata`, en una máquina segura o en CI:

```bash
cd backdata

DATABASE_URL_MIGRACIONES="$DATABASE_URL_ADMIN" \
  python -m app.db.cli_migraciones
```

Resultado esperado:

```text
Base de datos al día; no había migraciones pendientes.
```

o

```text
Migraciones aplicadas: N.
```

Si falla, **no desplegar la API nueva**. El CLI devuelve código 1 y no imprime
la contraseña.

### Opción con Docker

Si no hay entorno Python local:

```bash
docker run --rm \
  -e DATABASE_URL_MIGRACIONES="$DATABASE_URL_ADMIN" \
  ghcr.io/fritomix/costos_backend:main \
  python -m app.db.cli_migraciones
```

Ajustar la imagen al registro real. La imagen debe incluir `app/db/cli_migraciones.py`.

### Opción con one-off job de Render

Render permite ejecutar un comando con el build y las variables de un
servicio. Si se usa un one-off job basado en el servicio web, **hereda
`DATABASE_URL_MIGRACIONES` si está definida allí**. Para mantener el
aislamiento, crear un servicio/job de migraciones con su propio entorno, o
usar el paso externo. Ver la nota de la sección 6.

---

## 5. Orden de despliegue en staging

### Fase A — desplegar el código con el dueño todavía

1. Desplegar la rama/commit aprobado con `DATABASE_URL` apuntando al dueño
   actual y `MIGRAR_AL_ARRANCAR` como esté hoy (`true`).
2. Verificar arranque y salud:
   - `GET /api/v1/salud` → `ok`, `base_de_datos: conectada`.
   - Login.
   - Crear una orden de prueba y confirmar que se inserta la auditoría.
3. Confirmar en los logs que no hay `Traceback`.

Esta fase garantiza que el código con `implicit_returning=False` ya está
corriendo antes de quitarle permisos de DDL.

### Fase B — cambiar la API al rol restringido

1. Ejecutar las migraciones con el dueño (sección 4). Debe decir “al día”.
2. En Render, cambiar:
   - `DATABASE_URL` → URL de `datacontrol_app`.
   - `MIGRAR_AL_ARRANCAR` → `false`.
3. **No** definir `DATABASE_URL_MIGRACIONES` en el servicio web si se usa el
   paso externo.
4. Desplegar/reiniciar.
5. Revisar logs:
   - Sin líneas de migraciones al arrancar.
   - Sin errores de permisos.
   - Conexiones de base con `datacontrol_app`.
6. Ejecutar el smoke de la sección 7.
7. Ejecutar las pruebas negativas de la sección 8.

Si algo falla, aplicar el rollback de la sección 9.

---

## 6. Cambio propuesto en `render.yaml`

**No aplicar hasta que los roles existan en el entorno destino y la Fase A
esté desplegada.**

### 6.1 Variante recomendada (sin credencial del dueño en la API)

```diff
@@
             plan: free
             region: oregon
             dockerContext: .
             dockerfilePath: ./Dockerfile
             healthCheckPath: /api/v1/listo
             autoDeployTrigger: commit
             envVars:
@@
               # Cadena de conexion de la base de Render (Internal Database
-              # URL). Tiene prioridad sobre las piezas POSTGRES_*.
+              # URL). Usa el rol datacontrol_app: solo DML, sin DDL.
               - key: DATABASE_URL
                 sync: false
+              # Las migraciones se ejecutan aparte con el usuario dueño.
+              # MIGRAR_AL_ARRANCAR=false evita que la API intente crear
+              # tablas con un rol que no tiene permisos de esquema.
+              - key: MIGRAR_AL_ARRANCAR
+                value: "false"
```

No se agrega `DATABASE_URL_MIGRACIONES` aquí. El paso de migraciones se
ejecuta desde fuera o desde un job separado.

> Si `autoDeployTrigger: commit` sigue activo, el orden depende de ejecutar
> la migración **antes** de hacer push del cambio que activa
> `MIGRAR_AL_ARRANCAR=false`. Para una ventana estricta, cambiar
> temporalmente a `autoDeployTrigger: 'off'`, migrar, desplegar a mano y
> volver a activar el auto-deploy.

### 6.2 Variante con `preDeployCommand` (plan pago, riesgo aceptado)

Render ejecuta `preDeployCommand` solo en planes pagos. El comando corre con
las variables del servicio, así que esta variante deja la URL del dueño en el
entorno de la API:

```diff
@@
-            plan: free
+            plan: starter          # ajustar al plan pago contratado
@@
             healthCheckPath: /api/v1/listo
             autoDeployTrigger: commit
+            # Migraciones antes de arrancar la version nueva.
+            # Requiere plan pago. El comando usa DATABASE_URL_MIGRACIONES.
+            preDeployCommand: "python -m app.db.cli_migraciones"
             envVars:
@@
               - key: DATABASE_URL
                 sync: false
+              - key: DATABASE_URL_MIGRACIONES
+                sync: false          # URL del usuario dueño
+              - key: MIGRAR_AL_ARRANCAR
+                value: "false"
```

Antes de elegir esta variante, confirmar que se acepta el riesgo de que el
runtime de la API pueda leer la credencial del dueño. Si el objetivo es
aislamiento estricto, usar la variante 6.1 y un paso externo/CI.

### 6.3 Por qué no se cambia `render.yaml` todavía

El blueprint actual no tiene roles creados ni credenciales configuradas. Un
cambio prematuro dejaría el servicio sin poder conectar o sin poder migrar.
El archivo real se modifica solo después de la validación en staging.

---

## 7. Smoke de staging

Ejecutar con la API ya usando `datacontrol_app`:

- [ ] `GET /api/v1/salud` → `estado: ok`, `base_de_datos: conectada`.
- [ ] Login de admin → `200` y cookie de sesión.
- [ ] Crear una orden → `201`; lectura posterior → `200`.
- [ ] Guardar fórmula de la orden → `200`.
- [ ] Iniciar producción → `200`.
- [ ] Registrar una tanda de horno → `201`.
- [ ] Registrar una recepción de saborizado → `201`.
- [ ] Finalizar la orden → `200`.
- [ ] Crear/editar/eliminar una referencia de Bodega → `201/200/204`.
- [ ] Consultar analítica y proyección → `200`.
- [ ] Confirmar en auditoría (como dueño) que los eventos se insertaron.

Los payloads exactos y la secuencia usada en local están en
`PRUEBA_FASE4.md`.

---

## 8. Pruebas negativas

Como `datacontrol_app`:

| Operación | Resultado esperado |
|---|---|
| `CREATE TABLE ...` | `permission denied for schema public` |
| `SELECT ... FROM auditoria_operaciones` | `permission denied` |
| `UPDATE auditoria_operaciones` | `permission denied` |
| `DELETE FROM auditoria_operaciones` | `permission denied` |
| `TRUNCATE auditoria_operaciones` | `permission denied` |
| `INSERT INTO esquema_migraciones` | `permission denied` |
| Insertar un evento de auditoría | Correcto |

Como `datacontrol_readonly`:

| Operación | Resultado esperado |
|---|---|
| `SELECT count(*) FROM ordenes_produccion` | Correcto |
| `SELECT count(*) FROM usuarios` | `permission denied` |

Registrar la salida de `verificar_seguridad_bd.sql` como evidencia.

---

## 9. Rollback

### Si la API falla después de cambiar el rol

1. Render → *Rollback* al deploy anterior.
2. Volver `DATABASE_URL` a la URL del dueño.
3. Si hace falta, `MIGRAR_AL_ARRANCAR=true` temporalmente.
4. Desplegar y verificar salud/login.
5. Investigar el fallo antes de reintentar.

No revertir las migraciones: son aditivas.

### Si se aborta el cambio y hay que eliminar los roles

Solo si ningún objeto pertenece a los roles nuevos:

```sql
REVOKE ALL ON DATABASE datacontrol
  FROM datacontrol_app, datacontrol_readonly;
DROP ROLE datacontrol_app, datacontrol_readonly;
```

No borrar el rol dueño ni un migrador de la ruta B que sea propietario de
objetos. Si se creó `datacontrol_migrator` para la ruta B, primero hay que
transferir la propiedad con `REASSIGN OWNED` o dejarlo documentado.

### Si la auditoría falla al insertar

Comprobar que el deploy incluye `implicit_returning=False` en
`EventoOperacion`. Es el síntoma exacto que se corrigió en la Fase 4:

```text
permission denied for table auditoria_operaciones
INSERT ... RETURNING ...
```

---

## 10. Producción

Repetir el mismo orden, con ventana de mantenimiento y aprobación explícita:

1. Backup verificado y restauración de prueba reciente.
2. Crear roles y verificar.
3. Desplegar el código con el dueño todavía (Fase A).
4. Migrar con el dueño (Fase B).
5. Cambiar `DATABASE_URL` a `datacontrol_app` y `MIGRAR_AL_ARRANCAR=false`.
6. Smoke + pruebas negativas.
7. Monitorear logs y conexiones.
8. Rotar las contraseñas de los roles después de la ventana, si se usaron
   credenciales temporales.
9. Registrar evidencia y fecha.

No ejecutar primero en producción. Staging debe pasar completo antes.

---

## 11. Evidencia a registrar

| Dato | Valor |
|---|---|
| Fecha y responsable | |
| Entorno | staging / producción |
| Commits desplegados | |
| Backup y restauración probada | sí / no |
| Dueño de tablas | |
| Salida de `verificar_seguridad_bd.sql` | adjunta |
| Migraciones | “al día” / N aplicadas |
| API con `datacontrol_app` | sí / no |
| `MIGRAR_AL_ARRANCAR` | `false` |
| Smoke funcional | OK / fallos |
| Pruebas negativas | OK / fallos |
| Rollback probado | sí / no |
| Incidencias | |

---

## 12. Pendientes y decisiones abiertas

- [ ] Confirmar si se mantiene el plan free o se pasa a un plan pago.
- [ ] Decidir el mecanismo de migración: paso externo/CI (recomendado) o
      `preDeployCommand` con riesgo aceptado.
- [ ] Rotar el PAT de GitHub antes de operar los repositorios.
- [ ] Confirmar proveedor y usuario dueño real de la base de producción.
- [ ] Validar que el backup de producción es restaurable.
- [ ] Aprobar la ventana de producción.
