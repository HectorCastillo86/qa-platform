-- Reglas de datos para la suite «bd». Cada consulta debe devolver 0 filas; si devuelve filas, la regla falla.
-- Se ejecutan sobre la base construida en CI (schema.sql + data.sql, o la que crea la app).
-- Reemplace los nombres de tablas y columnas por los de su modelo.

-- Montos siempre positivos
SELECT id FROM pago WHERE monto <= 0;

-- Sin clientes duplicados por RUT (normalizado)
SELECT upper(replace(replace(rut, '.', ''), '-', '')) AS rut_normalizado, count(*)
FROM cliente GROUP BY 1 HAVING count(*) > 1;

-- Fechas en formato ISO-8601 (SQLite guarda fechas como texto)
SELECT id FROM pago WHERE creado IS NOT NULL AND creado NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*';
