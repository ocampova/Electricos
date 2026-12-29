# Fase 3: datos eléctricos y patrones

**Estado:** los datos eléctricos están construidos y probados con plantas sintéticas. La biblioteca de patrones espera los
pares reales de planos.

## Datos eléctricos

Es la etapa 3 del flujo. Después de aprobar los recintos, una persona indica:

| Grupo | Datos |
|---|---|
| Equipos con carga propia | Tipo, recinto, vatios, tensión y si usa neutro |
| Conductores y canalización | Material, aislamiento, canalización, temperatura, caída máxima y factor de potencia |
| Servicio | Corriente de cortocircuito disponible |
| Fuera de alcance | Solar o baterías, cargador de vehículo, generador, trifásico, piscina |

- Un dato vacío queda en `revisar` y no impide avanzar. Desde la fase 4 el cuadro lo calcula con un valor habitual y lo dice.
- Los equipos dibujados en el plano se ofrecen como sugerencia. No se agregan solos: una cocina puede ser de gas.
- En la segunda casa se pueden traer los datos de conductores del último proyecto del mismo equipo de trabajo.
- Guardar crea una revisión y no invalida la aprobación de los recintos.
- Si un recinto se elimina o el plano se lee de nuevo, sus equipos se conservan sin ubicación.

## Resultados

- 220 pruebas pasan y 8 se omiten: los casos de cálculo que esperan a los ingenieros.
- Recorrido completo probado en un navegador, en computadora y teléfono.

## Limitaciones

- No comprueba que un dato tenga sentido eléctrico, solo que no sea un error evidente de digitación.
- La carga se escribe en vatios: no convierte desde amperios, HP ni BTU.
- La longitud del alimentador y la ubicación del tablero se indican en la etapa de diseño.

## Supuestos

- 120 V siempre usa neutro.
- Una piscina queda fuera de alcance, igual que solar, cargadores, generadores y trifásico. Falta confirmarlo.
- Guardar los datos no pide la clave: no es una aprobación.
