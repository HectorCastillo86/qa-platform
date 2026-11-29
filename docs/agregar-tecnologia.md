# Agregar una tecnología

Las tecnologías se declaran en la política: no hay que tocar workflows ni el CLI.
Una tecnología nueva puede vivir en:

- `policy/defaults.yml` de la plataforma, para que esté disponible en todos los repos (publique un nuevo tag), o
- `.qa/policy.yml` de un repo, para probarla primero en un piloto.

## Campos de un stack

| Campo | Obligatorio | Para qué |
|---|---|---|
| `markers` | sí | Archivos que identifican la tecnología (se buscan hasta 2 niveles: soporta monorepos) |
| `reports` | sí, para cobertura | Globs del reporte. Formatos aceptados: LCOV, Cobertura XML, JaCoCo XML, `go cover` |
| `commands.coverage` | sí, para cobertura | Ejecuta las pruebas unitarias y genera el reporte |
| `setup` | si no hay acción integrada | Instala el toolchain en el runner |
| `prepare` | no | Se ejecuta antes de cada comando (instalar dependencias) |
| `replaces` | no | Stacks que esta tecnología reemplaza en el mismo directorio (ej. `angular` reemplaza a `node`) |
| `source_roots` | solo JaCoCo | Carpetas de fuentes para ubicar los archivos |
| `commands.integration` | no | Suite `servicios` |
| `commands.build`, `e2e`, `lighthouse` | no | Suite `front` |
| `commands.lint`, `typecheck` | no | Suite `practicas` |

Cada comando puede tener `when` (solo corre si existe alguno de esos archivos), `blocking: false`
(falla como advertencia) y `prepare: false` (no ejecuta `prepare`).
Si un comando decide que no aplica al repo, debe **salir con código 78**: queda como «omitido» y no bloquea.

Los toolchains integrados (`setup-stack`) son Java, Node/Angular, Python, Go, .NET y PHP. Las versiones
se fijan en `toolchain`. Cualquier otra tecnología usa `setup`.

## Umbrales propios

```yaml
coverage:
  by_stack:
    rust:
      branches:
        main: { global: 75, new_code: 85 }
```

Se combinan con `coverage.branches` y aplican solo a los archivos de ese stack.
En un monorepo, cada tecnología se evalúa con sus umbrales y aparece por separado en la evidencia.

## Ejemplo completo: Rust

```yaml
stacks:
  rust:
    markers: [Cargo.toml]
    setup: |
      curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
      echo "$HOME/.cargo/bin" >> "$GITHUB_PATH"
      "$HOME/.cargo/bin/cargo" install cargo-llvm-cov --locked
    prepare: 'export PATH="$HOME/.cargo/bin:$PATH"'
    reports: ["lcov.info"]
    commands:
      coverage: { run: "cargo llvm-cov --workspace --lcov --output-path lcov.info" }
      integration: { run: "cargo test --test '*'" }
      lint: { run: "cargo clippy --all-targets -- -D warnings && cargo fmt --check" }
```

`setup` corre una vez por job; lo que agregue a `GITHUB_PATH` queda disponible en los pasos siguientes.

## Probar antes de publicar

```bash
cd mi-repo
PYTHONPATH=../qa-platform QA_RESULTS_DIR=/tmp/qa python -m qa plan            # ¿detecta el stack?
PYTHONPATH=../qa-platform QA_RESULTS_DIR=/tmp/qa python -m qa exec-stack --suite cobertura --kind coverage --name "Unitarias"
PYTHONPATH=../qa-platform QA_RESULTS_DIR=/tmp/qa python -m qa coverage collect --out /tmp/qa/cobertura/coverage.xml
```
