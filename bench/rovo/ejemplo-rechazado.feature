# language: es
# Salida débil: sin límites, sin capas y con resultados vagos.
@PAY-201
Escenario: Pago en cuotas
  Dado un pago
  Cuando se divide en cuotas
  Entonces funciona correctamente
