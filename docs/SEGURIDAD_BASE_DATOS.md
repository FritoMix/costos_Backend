# Seguridad de la base de datos — separación de roles y migraciones

**Estado:** propuesta preparada, **sin aplicar** en producción ni en GitHub.
**Fecha:** 07/12/2026.

Esta guía acompaña a:

- `scripts/seguridad_roles.sql` — crea/endurece los roles y permisos.
- `scripts/verificar_seguridad_bd.sql` — auditoría de solo lectura.
- `app/db/cli_migraciones.py` — aplica migraciones sin arrancar la API.
- `DESPLIEGUE_SEGURIDAD_BD.md` — runbook de despliegue (staging/producción) y diff propuesto de `render.yaml`.

El objetivo es que la API use un usuario **sin permisos de DDL** y que las
migraciones se ejecuten en un paso separado con un usuario distinto. Así, un
fallo o una inyección SQL en la API no puede alterar el esquema ni borrar la
auditoría.

---

## 1. Diseño de roles

| Rol | Uso | Permisos |
|---|---|---|
| `datacontrol_app` | API en ejecución | `SELECT`, `INSERT`, `UPDATE`, `DELETE` sobre tablas; secuencias; sin DDL |
| `datacontrol_migrator` | Job de migraciones | DDL y propietario de objetos nuevos |
| `datacontrol_readonly` | Reportes/soporte (opcional) | Solo `SELECT`; sin usuarios, sesiones, códigos ni auditoría |

La API **no** debe usar el usuario dueño de la base ni un superusuario.

Hay dos rutas para el usuario de migraciones:

| Ruta | Ventaja | Riesgo |
|---|---|---|
| **A. Recomendada** | El dueño actual (`datacontrol`, `postgres`…) sigue migrando; solo la API cambia a un rol sin DDL | El usuario de migraciones sigue siendo potente, pero solo se usa en el job |
| **B. Aislamiento total** | Migrador dedicado, sin reutilizar el dueño | Requiere transferir la propiedad de las tablas; más riesgo y requiere staging |

La ruta A ya elimina el riesgo principal: **la API no puede alterar el esquema
ni borrar la auditoría**. La ruta B se puede hacer después, con más calma.

---

## 2. Antes de empezar

1. **Backup verificado** de la base.
2. Probar todo en una base temporal o en staging. No ejecutar primero en
   producción.
3. Confirmar cuál es la base real:
   - `render.yaml` apunta a la base interna de Render.
   - `RESPALDOS_DRIVE.md` habla de Supabase.
   - Anotar proveedor, nombre de base y usuario administrador.
4. Confirmar que el usuario administrador puede `CREATEROLE` y otorgar
   privilegios. En Render/Supabase puede que solo el panel SQL lo permita.

---

## 3. Crear los roles (staging primero)

```bash
cd backdata

psql "$DATABASE_URL_ADMIN" \
  -v db_name=datacontrol \
  -v app_user=datacontrol_app \
  -v migrator_user=datacontrol_migrator \
  -v readonly_user=datacontrol_readonly \
  -f scripts/seguridad_roles.sql
```

El script **no** asigna contraseñas. Asignarlas de forma interactiva para que
no queden en el historial:

```sql
\password datacontrol_app
\password datacontrol_migrator
\password datacontrol_readonly
```

> Si el proveedor no permite `\password`, usar su panel de usuarios o
> `ALTER ROLE ... PASSWORD` en una sesión segura. No guardar la contraseña en
> el repositorio ni en el chat.

### Verificar que los roles quedaron bien

```bash
psql "$DATABASE_URL_ADMIN" \
  -v app_user=datacontrol_app \
  -f scripts/verificar_seguridad_bd.sql
```

Revisar especialmente:

- `puede_crear_bd`, `puede_crear_en_public` → deben ser `false`.
- `puede_insertar_migraciones` → `false`.
- `puede_leer_auditoria`, `puede_editar_auditoria`, `puede_borrar_auditoria` → `false`.
- `escribe_auditoria` → `true`.
- La consulta "Tablas sin SELECT para el usuario de la API" debe mostrar
  únicamente `auditoria_operaciones` (es intencional: la app solo inserta
  eventos; una pantalla de auditoría requeriría conceder `SELECT` aparte).
- El ORM inserta la auditoría con `implicit_returning=False`
  (`app/db/auditoria.py`). Sin esa opción, SQLAlchemy usa `RETURNING id,
  fecha` y PostgreSQL exige `SELECT` para devolver esas columnas, lo que
  rompe el registro con el rol restringido. La prueba
  `test_la_auditoria_se_inserta_sin_returning` protege esta configuración.

---

## 4. Cadenas de conexión separadas

| Variable | Usuario | Dónde se usa |
|---|---|---|
| `DATABASE_URL` | `datacontrol_app` | Servicio web de la API |
| `DATABASE_URL_MIGRACIONES` | `datacontrol_migrator` | Job/paso de migraciones |

Ambas deben usar TLS. En el proveedor, añadir `sslmode=require` si la URL no
lo trae.

### Configuración de la API

```dotenv
APP_ENV=production
MIGRAR_AL_ARRANCAR=false
DATABASE_URL=postgresql+psycopg://datacontrol_app:...@host:5432/datacontrol?sslmode=require
```

`MIGRAR_AL_ARRANCAR=false` evita que la API intente crear tablas al arrancar.
Sin este cambio, el usuario de la API necesitaría DDL y se perdería la ventaja.

### Configuración del job de migraciones

```dotenv
APP_ENV=production
DATABASE_URL_MIGRACIONES=postgresql+psycopg://datacontrol_migrator:...@host:5432/datacontrol?sslmode=require
```

Comando:

```bash
python -m app.db.cli_migraciones
```

El CLI:

- usa `DATABASE_URL_MIGRACIONES` si existe;
- si no, usa la configuración normal;
- aplica solo las migraciones pendientes;
- devuelve código 1 si falla y no imprime contraseñas.

---

## 5. Cambio propuesto en Render (no aplicado)

La forma recomendada es un **pre-deploy command** si el plan lo permite:

```yaml
- type: web
  name: costos_Backend
  # ...
  preDeployCommand: "python -m app.db.cli_migraciones"
  envVars:
    - key: MIGRAR_AL_ARRANCAR
      value: "false"
    - key: DATABASE_URL
      sync: false          # URL de datacontrol_app
    - key: DATABASE_URL_MIGRACIONES
      sync: false          # URL de datacontrol_migrator
```

Si el plan no ofrece pre-deploy command, usar una de estas alternativas
**siempre antes** de desplegar la versión nueva:

1. Un **Render Job** (servicio aparte) con `DATABASE_URL_MIGRACIONES` y el
   comando `python -m app.db.cli_migraciones`.
2. Un paso manual desde una máquina con acceso a la base:

```bash
docker run --rm \
  -e DATABASE_URL_MIGRACIONES="$DATABASE_URL_MIGRACIONES" \
  ghcr.io/fritomix/costos_backend:main \
  python -m app.db.cli_migraciones
```

3. Ejecutarlo en CI con un secreto protegido, antes del deploy.

> El orden importa: primero migraciones, después API nueva. Si la migración
> falla, no desplegar la API.

---

## 6. Prueba local con Docker

Se puede validar el CLI contra la base local sin cambiar roles:

```bash
cd /home/clarent/Documentos/sistema_costos
docker compose exec api python -m app.db.cli_migraciones
```

Resultado esperado: `Base de datos al día; no había migraciones pendientes.`

Para probar el flujo completo de roles en local, usar una base desechable y
un contenedor PostgreSQL temporal; no crear los roles directamente en la
base de desarrollo si se quiere mantener limpia.

---

## 7. Rollback

Si se aborta el cambio y ningún objeto pertenece a los roles nuevos:

```sql
REVOKE ALL ON DATABASE datacontrol
  FROM datacontrol_app, datacontrol_migrator, datacontrol_readonly;
DROP ROLE datacontrol_app, datacontrol_migrator, datacontrol_readonly;
```

Si la API ya está usando `datacontrol_app`, primero volver a `DATABASE_URL`
con el usuario anterior y desplegar; después revocar los roles.

Las migraciones no se revierten: son aditivas y el esquema debe conservarse.

---

## 8. Checklist de puesta en marcha

- [ ] Backup verificado antes del cambio.
- [ ] Roles creados en staging.
- [ ] Contraseñas asignadas fuera del repositorio.
- [ ] `verificar_seguridad_bd.sql` sin hallazgos.
- [ ] API conectando con `datacontrol_app`.
- [ ] `MIGRAR_AL_ARRANCAR=false`.
- [ ] Job/pre-deploy de migraciones probado.
- [ ] Deploy de prueba: migración antes que API.
- [ ] Login, orden, horno, saborizado y análisis funcionando.
- [ ] Auditoría: la API puede insertar, pero no editar ni borrar.
- [ ] Backup externo activo y restauración probada.
- [ ] Repetir en producción con ventana de mantenimiento.

---

## 9. Notas específicas de proveedor

### Render (base interna)

- El usuario administrador puede tener limitaciones para `CREATEROLE`.
- Si el plan gratuito no permite pre-deploy commands, usar un Job o un paso
  manual.
- La base interna no debería ser accesible desde Internet; verificar en el
  panel.

### Supabase

- Usar la conexión directa o Session pooler para migraciones; el Transaction
  pooler no es ideal para DDL.
- Revisar que el rol tenga permisos sobre el esquema `public`.
- Activar backups/PITR del plan si está disponible.
- No usar la `service_role` key en el frontend; la app no la necesita.

---

## 10. Lo que este cambio NO resuelve

- No activa backups por sí solo.
- No rota contraseñas.
- No añade RLS (defensa en profundidad para multi-sede).
- No configura alertas del proveedor.
- No sustituye la revisión periódica de usuarios y roles.

Esos puntos siguen en el checklist de seguridad del informe general.
