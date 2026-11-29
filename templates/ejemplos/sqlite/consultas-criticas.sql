-- Consultas críticas: la suite «bd» ejecuta EXPLAIN QUERY PLAN y falla si alguna recorre una tabla completa.
-- Use valores literales (no parámetros ?). Copie aquí las consultas de los repositorios más usados.
-- Para revisar solo algunas tablas, defina database.large_tables en la política.

SELECT * FROM pago WHERE cliente_id = 1 ORDER BY id DESC LIMIT 20;

SELECT * FROM cliente WHERE rut = '11111111-1';
