# SQLite sin herramienta de migraciones

Con `database.engine: sqlite` la suite `bd` cambia de objetivo. No hay migraciones que probar: el
riesgo es que un cambio de esquema llegue a producción sin un plan para aplicarlo sobre la base que ya
tiene datos. Ejemplo típico: se agrega una columna a una entidad, los tests pasan contra una base
nueva y en producción la app falla al arrancar o la columna nunca se crea.

## De dónde sale el esquema

| Modo | Cuándo | Cómo |
|---|---|---|
| `file` | Existe `schema.sql` (Spring con `spring.sql.init.mode=always`) | Aplica `schema.sql` y `data.sql` sobre una base vacía con el SQLite de Python |
| `app` | El esquema lo crea Hibernate (`ddl-auto`) u otro mecanismo al arrancar | Levanta la app con Docker compose y copia el `.db` con `docker compose cp` |
| `auto` (defecto) | — | `file` si existe `schema_file`; si no, `app` |

En modo `file`, el esquema de la rama destino se reconstruye desde sus propios scripts. En modo `app`
se usa el esquema publicado en el último push exitoso a esa rama (artefacto `qa-db-schema-baseline`):
el primer PR después de instalar la plataforma no tiene contra qué comparar hasta que corra un push a `main`/`develop`.

## Controles

| Control | Bloquea | Por qué importa con SQLite |
|---|---|---|
| Esquema aplica sobre base vacía | Sí | Un error de sintaxis deja la app sin arrancar |
| Datos iniciales cargan | Sí | `data.sql` suele romperse al agregar columnas NOT NULL |
| `schema.sql` / `data.sql` soportan reinicios | Sí (`require_idempotent_init`) | Spring no considera «embebida» a SQLite: con `mode=always` los scripts corren **en cada arranque**. Sin `IF NOT EXISTS` / `INSERT OR IGNORE`, el segundo arranque falla |
| Integridad del archivo | Sí | `PRAGMA integrity_check` |
| Claves foráneas consistentes | Sí | `PRAGMA foreign_key_check`: filas huérfanas |
| Cambios de esquema destructivos | Sí (`block_destructive`) | Columna o tabla eliminada, cambio de tipo, NOT NULL sin DEFAULT, cambio de PK o FK: SQLite no los aplica con `ALTER TABLE` y exige recrear la tabla |
| Cambios que exigen script manual | Advertencia (bloquea con `block_all`) | Tabla o columna nueva: sin herramienta, alguien debe aplicarla a mano |
| Reglas de datos (`checks_file`) | Sí | Consultas que deben devolver 0 filas |
| Planes de consulta (`explain_file`) | Sí | `EXPLAIN QUERY PLAN`: falla si una consulta crítica recorre la tabla completa |
| Configuración de Spring | Advertencia | Falta `foreign_keys=on` (SQLite ignora las FK por defecto), `ddl-auto=update/create`, falta `busy_timeout` |
| Bases versionadas en el repo | Advertencia (suite seguridad) | Un `.db` en git puede contener datos reales |

## Recomendaciones de configuración

```properties
spring.datasource.url=jdbc:sqlite:/data/app.db?foreign_keys=on&busy_timeout=5000&journal_mode=WAL
spring.jpa.database-platform=org.hibernate.community.dialect.SQLiteDialect
spring.jpa.hibernate.ddl-auto=validate     # o none; evite update/create en producción
spring.sql.init.mode=always                # solo si usa schema.sql, y con scripts idempotentes
```

En Docker compose, el `.db` debe estar en un volumen (si no, se pierde en cada despliegue) y el servicio
necesita un `healthcheck` para que `docker compose up --wait` espere a la app. Ver
`templates/ejemplos/sqlite/docker-compose.ci.yml`.

## Camino a migraciones con Flyway

Flyway soporta SQLite y el CLI ya incluye su driver. En Spring Boot basta con `flyway-core`.

1. Exporte el esquema actual de producción: `sqlite3 app.db .schema > V1__esquema_inicial.sql`.
2. Guárdelo en `src/main/resources/db/migration/` y agregue `org.flywaydb:flyway-core` al pom.
3. Configure `spring.flyway.baseline-on-migrate=true` y `spring.flyway.baseline-version=1`: la base
   existente queda marcada en la versión 1 sin volver a ejecutar el script.
4. Quite `schema.sql`, deje `ddl-auto=validate` y escriba cada cambio como `V2__...sql`.
5. La suite no cambia de modo: con `schema_source: app` sigue copiando la base que deja la app, ahora
   creada por Flyway, y los cambios «manuales» dejan de ser riesgo porque viajan en el script versionado.
   Cuando el equipo lo adopte, puede subir `schema_changes` a `report`.
