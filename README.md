# Furtivo · app local del restaurante

Aplicación web local (Python + FastAPI + SQLite) para caja, cocina y administración
del restaurante Furtivo. Corre en un computador del local y se abre desde cualquier
navegador de la red. No depende de internet para operar.

Arquitectura y roadmap: documento "Furtivo: arquitectura local y roadmap por fases".

## Estado

**Fase 1A (en curso): base de datos e importación**

- [x] 20 tablas de la Fase 1 con migraciones versionadas (Alembic)
- [x] Cálculos financieros de Airtable en Python (`app/finanzas.py`), con pruebas
- [x] Migración repetible desde Airtable, solo lectura (`scripts/migrar_airtable.py`)
- [x] Panel de finanzas por mes y reparto entre socios (`/finanzas`)
- [ ] Importador de CSV del CRM (falta un CSV de muestra)

## Instalar en Windows (una sola vez)

Necesitas Python 3.12 o más nuevo (ya tienes Anaconda, sirve).
Abre "Anaconda Prompt" o PowerShell en esta carpeta y corre:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m scripts.crear_base
```

## Traer los datos de Airtable

1. Crea un token de solo lectura en https://airtable.com/create/tokens con los
   permisos `data.records:read` y `schema.bases:read`, solo para la base "Panel Furtivo".
2. En la misma ventana:

```
.venv\Scripts\activate
set AIRTABLE_TOKEN=pat....                       (pega tu token)
python -m scripts.migrar_airtable --plantillas   (1a vez: lista de proveedores para unificar)
python -m scripts.migrar_airtable                (migra y deja un reporte en reportes\)
```

Revisa el reporte, toma las decisiones en la carpeta `ajustes\` (ver `ajustes\LEEME.md`)
y vuelve a correr la migración. Se puede repetir cuantas veces haga falta: no duplica nada.
Agrega `--archivos` para descargar también los PDF de cierres y las facturas.

## Abrir la app

```
.venv\Scripts\activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Luego abre http://localhost:8000 en el navegador.

## Pruebas

```
python -m pytest
```

## Estructura

```
app/
  models/            tablas (catálogo, clientes, finanzas, socios, ventas, operación)
  finanzas.py        ventas, gastos, utilidad, reserva y reparto por mes
  migracion_airtable.py  reglas de migración y limpieza
  main.py            páginas web
alembic/             cambios de estructura de la base, versionados
scripts/             crear_base, migrar_airtable
ajustes/             decisiones manuales para la migración (CSV)
datos/               base SQLite y archivos (no se sube a GitHub)
tests/
```
