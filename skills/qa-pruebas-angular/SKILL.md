---
name: qa-pruebas-angular
description: Escribe pruebas unitarias y de componentes Angular (Jasmine/Karma, Jest o Vitest) con TestBed, harnesses y HttpTestingController, siguiendo las convenciones del repo. Úsala al agregar o completar pruebas de componentes, servicios, pipes o guards.
---

# Pruebas Angular

## Antes de escribir

1. Revisa `angular.json` y `package.json`: qué runner usa el repo (Karma/Jasmine, Jest o Vitest)
   y si los componentes son standalone. Copia el estilo de los `*.spec.ts` vecinos.
2. Identifica qué se prueba:
   | Pieza | Enfoque |
   |---|---|
   | Pipe, función pura | Prueba directa, sin TestBed |
   | Servicio con HTTP | `provideHttpClientTesting()` + `HttpTestingController` |
   | Componente | TestBed con el componente real; interactúa como el usuario |
   | Componente de Material | `TestbedHarnessEnvironment` y los harnesses del componente |
   | Guard o resolver | `TestBed.runInInjectionContext` |

## Cómo escribirlas

- Consulta el DOM por rol o texto visible (Testing Library si el repo la tiene); evita selectores CSS
  frágiles y `fixture.debugElement.query(By.css('.btn-3'))`.
- Simula eventos de usuario y luego `fixture.detectChanges()` / `await fixture.whenStable()`.
- Señales: verifica el valor renderizado, no solo el de la señal.
- HTTP: `httpMock.expectOne(...)` con método y cuerpo; `httpMock.verify()` en `afterEach`.
- Errores: prueba qué ve el usuario cuando la API responde 400, 404 y 500.
- Tiempo: `fakeAsync` + `tick()`; nunca `setTimeout` real ni `waitForAsync` con esperas arbitrarias.
- Formularios: válido, inválido, mensajes de error y botón deshabilitado.

## Verificación

```bash
npx ng test --watch=false --code-coverage
```

La plataforma usa Stryker sobre los archivos cambiados cuando el riesgo es medio o alto.

## Prohibido

- `xit`, `xdescribe`, `fit`, `fdescribe` o `it.skip`.
- `expect(component).toBeTruthy()` como única verificación de un componente nuevo.
- Mockear el componente bajo prueba.
