# Prueba local de la Fase 2 — roles y permisos

**Fecha:** 07/12/2026.
**Alcance:** base desechable, sin producción y sin la base de desarrollo.
**Ruta aplicada:** A (el dueño actual de las tablas sigue migrando; solo la
API cambia a un rol sin DDL).

## Entorno de prueba

| Elemento | Valor |
|---|---|
| Motor | PostgreSQL 16.15 (contenedor `postgres:16-alpine`) |
| Base | copia de la base local (`pg_dump` + `pg_restore`) |
| Esquema | V33, 36 tablas |
| Propietario de las tablas | `datacontrol` |
| Usuario migrador | `datacontrol` (dueño actual) |
| Usuario de la API | `datacontrol_app` |
| Usuario de solo lectura | `datacontrol_readonly` |

Las contraseñas de prueba se asignaron únicamente dentro del contenedor
temporal y no se registran aquí.

## Resultado de la verificación

| Comprobación | Resultado |
|---|---|
| `datacontrol_app` es superusuario | `false` |
| Puede crear bases de datos | `false` |
| Puede crear objetos en `public` | `false` |
| Puede insertar en `esquema_migraciones` | `false` |
| Puede leer la auditoría | `false` |
| Puede editar la auditoría | `false` |
| Puede borrar la auditoría | `false` |
| Puede insertar eventos de auditoría | `true` |
| Puede leer y crear órdenes | `true` |
| `PUBLIC` puede crear en `public` | `false` |

La única tabla sin `SELECT` para la API es `auditoria_operaciones`, lo cual es
intencional: la aplicación solo inserta eventos.

## Pruebas negativas ejecutadas

| Operación como `datacontrol_app` | Resultado |
|---|---|
| `SELECT count(*) FROM ordenes_produccion` | Correcto |
| `CREATE TABLE prueba_seguridad` | `permission denied for schema public` |
| `UPDATE auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| `DELETE FROM auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| `SELECT count(*) FROM auditoria_operaciones` | `permission denied for table auditoria_operaciones` |
| `INSERT INTO esquema_migraciones` | `permission denied for table esquema_migraciones` |
| `INSERT INTO auditoria_operaciones` + `ROLLBACK` | Correcto |

| Operación como `datacontrol_readonly` | Resultado |
|---|---|
| `SELECT count(*) FROM ordenes_produccion` | Correcto |
| `SELECT count(*) FROM usuarios` | `permission denied for table usuarios` |

## Conclusión

La ruta A funciona sobre el esquema real: la API conserva la capacidad de
operar (leer, insertar, actualizar y borrar datos de negocio) pero pierde el
DDL, el acceso al historial de migraciones y la posibilidad de leer, editar o
borrar la auditoría. El usuario de solo lectura no accede a credenciales ni
sesiones.

## Limpieza

El contenedor temporal se llama `dc-staging-f2` y escucha en
`127.0.0.1:55435`. Se puede eliminar cuando termine la Fase 3:

```bash
docker rm -f dc-staging-f2
rm -f /tmp/dc_f2.dump
```
