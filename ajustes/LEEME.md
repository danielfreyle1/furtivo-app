# Ajustes de la migración

Estos archivos guardan las decisiones que se toman a mano. Se abren con Excel
(guardar como "CSV UTF-8"). La migración se puede volver a correr cuantas veces
haga falta: siempre aplica lo que digan estos archivos.

| Archivo | Para qué | Ejemplo |
|---|---|---|
| `proveedores_equivalencias.csv` | Unificar nombres repetidos. `-` descarta el proveedor | `Fadel,Fadel SAS` |
| `omitir.csv` | Registros de Airtable que no se migran (ej. el cierre duplicado de un día) | `recXXXXXXXXXXXXXX,duplicado del 3-mar` |
| `correcciones.csv` | Corregir un valor. Campos: `fecha`, `venta_bruta`, `venta_rappi`, `numero_ordenes`, `monto`, `descripcion` | `recXXXXXXXXXXXXXX,venta_bruta,421010,error de digitación` |

El id `rec...` de cada registro aparece en el reporte de migración (`reportes/`).
