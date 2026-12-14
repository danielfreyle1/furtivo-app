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

**Fase 1B (en curso): panel administrativo**

- [x] Usuarios con PIN y roles (admin, caja, cocina); el primer uso crea el administrador
- [x] Catálogo: categorías (con impresora destino), productos, precios y modificadores
- [x] Clientes con búsqueda en vivo y consentimiento de datos (Ley 1581)
- [x] Historial de pedidos con filtros por fecha, tipo, estado y cliente
- [x] Mantenimiento: respaldo, restauración y registro de errores
- [ ] Prueba de impresora (Fase 1D, falta marca y modelo)

**Fase 1C (en curso): pedidos y comandas**

- [x] Apertura y cierre de turno de caja, con totales por medio de pago y efectivo esperado
- [x] Pantalla de caja táctil: productos por categoría, modificadores, notas, tipo de pedido,
      cobro con varios medios de pago y cálculo del cambio (doble clic en un medio pone el total)
- [x] Pantalla de cocina que se actualiza cada segundo: recibido → en preparación → listo → entregado
- [x] Cada pedido deja su comanda en la cola de impresión (se imprimirá en la Fase 1D)
- [x] Anulación de pedidos (solo admin)

## Instalar en Windows (una sola vez)

Necesitas Python 3.12 o más nuevo (ya tienes Anaconda, sirve).
La forma fácil: doble clic en `instalar.bat`, y después `iniciar.bat` para abrir la app.

O a mano, desde "Anaconda Prompt" o PowerShell en esta carpeta:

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

Luego abre http://localhost:8000 en el navegador (o doble clic en `iniciar.bat`).
La primera vez te pide crear el usuario administrador con un PIN.
Desde otro equipo de la misma red se entra con la IP de este computador, por ejemplo http://192.168.1.50:8000.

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
  rutas/             páginas: acceso, finanzas, catálogo, clientes, pedidos, usuarios, mantenimiento
  seguridad.py       PIN y permisos por rol
  mantenimiento.py   respaldos y registro de errores
  main.py            arranque de la app web
alembic/             cambios de estructura de la base, versionados
scripts/             crear_base, migrar_airtable
ajustes/             decisiones manuales para la migración (CSV)
datos/               base SQLite y archivos (no se sube a GitHub)
tests/
```
