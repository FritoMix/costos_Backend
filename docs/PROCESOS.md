# DATACONTROL · procesos y reglas de planta

Esta descripción corresponde al backend `e7cb686` y al frontend `848fce8` (1 de diciembre de 2026). Es una guía para operación, soporte y desarrollo. La validación definitiva de cada petición reside en los servicios y dependencias del backend.

## 1. Personas y acceso

| Rol | Trabajo habitual en el sistema |
| --- | --- |
| Administrador (`admin`) | Usuarios, parámetros, catálogos, análisis e informe diario. Puede operar y corregir registros de horno y saborizado. |
| Supervisor (`supervisor`) | Crea y gestiona sus órdenes, consulta fórmulas activas, ve la bodega, configura capacidad de hornos y puede facilitar recuperación temporal según el endpoint. |
| Bodega (`bodeguero`) | Mantiene referencias de papa, fórmulas reutilizables y nocturnas, confirma o define mezclas para órdenes. |
| Horno (`operario_horno`) | Toma órdenes pendientes y registra tandas de su línea. Corrige sus propios registros mientras la orden esté activa. |
| Saborizado (`operario_saborizado`) | Toma órdenes pendientes y registra las recepciones y canastillas de su línea. |

La navegación oculta módulos sin permiso. Las APIs también verifican el rol, la línea y la autoría cuando corresponda. El detalle de una orden se puede consultar con sesión aunque la lista y gestión de órdenes estén limitadas a supervisión y administración. Las operaciones administrativas específicas deben confirmarse en el router antes de delegarlas.

## 2. Preparación y fórmula

1. El administrador define líneas, hornos, categorías compatibles, productos, turnos, sabores, aceites y, cuando aplique, densidades y capacidad de horno. Bodega mantiene los parámetros de las referencias de papa.
2. Bodega crea una fórmula por producto con sus referencias y cantidades. La activación hace que pueda aplicarse a órdenes nuevas de ese producto. También puede preparar una fórmula de la noche por horno.
3. Supervisor o administrador crea la orden con producto, línea implícita por horno, destino, unidad solicitada, cantidad y horas. El servicio valida compatibilidad y registra el consecutivo. Los productos y líneas con papa exigen mezcla; otras líneas no esperan fórmula de Bodega.
4. Al crear una orden de papa, el sistema copia la plantilla activa del producto si aplica. Si falta, intenta la fórmula nocturna del horno. Bodega puede completar o confirmar la mezcla pendiente. El detalle de la orden conserva su propia composición, por lo que cambios posteriores de la plantilla no reescriben la fórmula histórica.
5. Al iniciar una orden que aún no tiene mezcla, el servicio vuelve a buscar primero la plantilla activa y luego la nocturna. Solo se inicia cuando la mezcla obligatoria queda definida y válida. Los avisos a Bodega y al personal se guardan junto con los cambios del proceso.

La pantalla **Fórmulas** tiene catálogo de plantillas, órdenes y fórmula de la noche. La pantalla **Bodega** gestiona referencias y proyecciones. El menú superior mantiene visible la ruta activa, incluidas las subpantallas de Fórmulas.

## 3. Orden y estados

```mermaid
stateDiagram-v2
    [*] --> Pendiente: crear
    Pendiente --> EnProduccion: iniciar
    Pendiente --> Cancelada: cancelar
    EnProduccion --> Finalizada: finalizar
    EnProduccion --> Cancelada: cancelar
```

Una petición repetida hacia el estado destino no repite la transición. No se edita una orden finalizada o cancelada. El supervisor gestiona sus propias órdenes y el administrador todas. Operarios autorizados pueden tomar órdenes pendientes. Una restricción de base de datos y el servicio evitan que dos órdenes ocupen el mismo horno simultáneamente. Los cambios críticos bloquean la orden antes de escribir.

Las creaciones principales admiten `Idempotency-Key`: el servidor registra clave, huella y respuesta junto con la operación. Si un envío de red queda incierto, el frontend reutiliza la clave del mismo formulario para recuperar el resultado dentro de la ventana de 24 horas. La interfaz deshabilita envíos mientras espera una respuesta. Una clave con otro cuerpo devuelve conflicto.

## 4. Producción en horno

En hornos continuos, cada hora de la orden corresponde a una tanda. La pantalla guía al operario por la mezcla o materia prima, temperatura, personal, aceite, paradas y desperdicios. Los horarios y límites se validan en el servidor. Se calculan kg crudos y estimación de fritos según los parámetros vigentes de la mezcla; el registro conserva los valores usados. Las alertas señalan anomalías como pocos bultos sin parada o registros tardíos.

En horno **batch** se crea un único registro para toda la orden con total de baches y litros de aceite agregado. La pantalla del registro completo permite corregir ambos campos si la orden aún está en producción y quien corrige es el autor o administrador. El endpoint `PATCH /ordenes/{orden_id}/registros-horno/{registro_id}/batch` recibe `anterior` y `nuevo`, cada uno con `cantidad_baches` (1 a 999) y `aceite_agregado_litros` (0 a 99999, dos decimales). Un cambio ajeno entre la lectura y el guardado devuelve `409`; se deben cargar los valores actuales antes de reintentar. La corrección actualiza volumen y kg de aceite con la densidad guardada originalmente, conserva los demás datos de la tanda y deja un evento de auditoría. Repetir el mismo resultado no duplica el cambio.

## 5. Saborizado y cierre

El personal de saborizado selecciona una orden de su línea y registra recepción, sabor, cantidad aplicada y pesos individuales de canastillas. Las reglas de sabor se relacionan con la categoría y el rango del producto. El sistema suma y muestra avances en el detalle de la orden. Los permisos de corrección y el estado de la orden siguen aplicando. El supervisor o administrador finaliza la orden cuando termina el proceso, o cancela si no continuará. La eliminación administrativa es lógica y deja trazabilidad de los registros afectados.

## 6. Análisis, avisos y acceso

Inicio muestra resumen de producción y permite al administrador descargar `informe-diario.xlsx` con fecha local de planta. Análisis presenta KPIs, desglose por categoría, baches paginados y exportaciones CSV/Excel. Notificaciones informan eventos de fórmula y producción; el panel permite marcar avisos leídos. Estos datos proceden del backend y los filtros se aplican en las consultas de la API.

Si se olvida la contraseña, el usuario puede solicitar una temporal a un responsable. Una cuenta con correo verificado puede solicitar un código de recuperación por correo y establecer una contraseña nueva. El administrador puede generar códigos personales de un solo uso desde **Mi cuenta**. El correo saliente depende del servicio Google Apps Script configurado en la aplicación. `docs/autenticacion.md` explica la verificación real del buzón y la recuperación después de V30–V33. No se deben registrar códigos ni contraseñas en incidencias.

## 7. Incidencias operativas frecuentes

| Síntoma | Comprobación |
| --- | --- |
| No se puede iniciar la orden por falta de fórmula | Revisar producto, fórmula activa y referencias válidas; abrir Fórmulas / orden y confirmar la nocturna si aplica. La creación anterior a la activación puede recuperar la fórmula al iniciar. |
| Horno ocupado | Revisar la orden en producción de ese horno y su estado. No iniciar otra hasta liberarlo. |
| Corrección batch rechazada con `409` | Cargar el registro actual desde la pantalla y volver a decidir los valores. |
| No llega correo de recuperación | Comprobar configuración de envío, estado del intento y buzón del titular; conservar el acceso alternativo. |
| Pantalla con `503` | Consultar `/api/v1/listo`, logs del backend y conectividad PostgreSQL. Conservar los datos introducidos y reintentar cuando se restablezca. |

Registrar fecha/hora de planta, identificador de solicitud y acción al escalar un error. La [guía de operación](OPERACION.md) cubre conexiones y recuperación.
