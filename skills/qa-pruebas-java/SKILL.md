---
name: qa-pruebas-java
description: Escribe pruebas Java (JUnit 5/6, AssertJ, Spring Boot) que siguen las convenciones del repo y detectan cambios en la lógica (mutantes). Úsala al agregar o completar pruebas unitarias, de servicio o de integración en proyectos Maven o Gradle.
---

# Pruebas Java

## Antes de escribir

1. Busca 2 o 3 pruebas existentes del mismo paquete y copia su estilo: nombres, idioma,
   clases base (por ejemplo `BaseDePrueba`), fixtures y forma de armar datos.
2. Identifica el tipo de prueba que corresponde:
   | Qué cambia | Prueba | Sufijo | Plugin |
   |---|---|---|---|
   | Lógica pura (cálculos, validaciones, RUT) | Unitaria, sin Spring | `*Test` | Surefire |
   | Servicio con repositorio | Servicio sobre base real (SQLite en archivo temporal o Testcontainers) | `*Test` | Surefire |
   | Endpoint, serialización, errores HTTP | Integración con la app completa en puerto aleatorio | `*IT` | Failsafe |

## Cómo escribirlas

- Nombre que describe el comportamiento: `cuotasHastaTresNoTienenInteres()`, no `test1()`.
- Estructura dado / cuando / entonces, con una línea en blanco entre bloques.
- Aserciones AssertJ sobre valores concretos:
  `assertThat(plan.interesTotal()).isEqualByComparingTo("0")`, no `assertNotNull(plan)`.
- Dinero con `BigDecimal` y `isEqualByComparingTo`; nunca `double`.
- Excepciones: `assertThatThrownBy(...).isInstanceOf(ConflictoException.class).hasMessageContaining("RUT")`.
- Casos límite con `@ParameterizedTest` y `@CsvSource`: mínimo, máximo y justo fuera de rango.
- Tiempo: inyecta `Clock` (`Clock.fixed(...)`); nunca `LocalDate.now()` en la prueba ni `Thread.sleep`.
- Aleatoriedad: semilla fija o valores explícitos.
- Errores HTTP: verifica estado **y** cuerpo Problem Details (`type`, `title`, `detail`).
- No uses mocks para la base de datos: el piloto mostró que los errores de SQLite (bloqueos,
  claves foráneas) solo aparecen contra la base real. Mockea solo servicios externos (WireMock).

## Concurrencia y base de datos

- Si el código escribe en una transacción, agrega una prueba con varios hilos
  (`Executors.newFixedThreadPool`) que verifique que ninguna operación falla.
- Cada prueba con base de datos usa su propio archivo o esquema (`${random.uuid}`) y no depende
  del orden de ejecución.

## Verificación

```bash
mvn -q verify                  # unitarias + integración + JaCoCo
mvn -q test-compile org.pitest:pitest-maven:mutationCoverage   # si cambia lógica crítica
```

Ejecuta tres veces; descarta cualquier prueba que falle de forma intermitente.

## Prohibido

- `@Disabled`, aserciones comentadas o `assertTrue(true)`.
- Capturar la excepción para que la prueba pase.
- Cambiar código de producción para facilitar la prueba sin decirlo en el PR.
