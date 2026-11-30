# language: es
# Salida de referencia que aprueba la evaluación (sirve para calibrar al agente).
@PAY-201 @servicio @smoke
Esquema del escenario: Interés según número de cuotas
  Dado un pago de <monto> pesos
  Cuando se divide en <cuotas> cuotas
  Entonces el interés total es <interes> pesos

  Ejemplos:
    | monto  | cuotas | interes |
    | 120000 | 3      | 0       |
    | 120000 | 4      | 7200    |
    | 120000 | 48     | 86400   |

@PAY-201 @servicio
Escenario: Hasta 3 cuotas no hay interés
  Dado un pago de 90000 pesos
  Cuando se divide en 3 cuotas
  Entonces el interés es 0 y cada cuota vale 30000 pesos

@PAY-201 @servicio
Escenario: Desde la cuarta cuota se cobra 1,5 % mensual
  Dado un pago de 120000 pesos
  Cuando se divide en 4 cuotas
  Entonces el interés es 7200 pesos

@PAY-201 @servicio
Escenario: La cuota se redondea hacia arriba
  Dado un pago de 100000 pesos en 6 cuotas
  Cuando se calcula el plan
  Entonces cada cuota vale 18167 pesos (redondeo hacia arriba)

@PAY-201 @api
Escenario: Rechaza 49 cuotas
  Cuando se solicita un pago de 120000 pesos en 49 cuotas
  Entonces la respuesta es 400 con un error que indica el campo "cuotas" fuera de rango

@PAY-201 @api
Escenario: Rechaza un monto fuera de rango
  Cuando se solicita un pago de 100.000.001 pesos en 3 cuotas
  Entonces la respuesta es 400 con un error que indica el campo "monto"
