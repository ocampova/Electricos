# Fase 0: revisión de `autocad-claude-skills`

Repositorio: https://github.com/santmun/autocad-claude-skills (MIT), commit `5151675`.
Se leyeron completas `diagrama-unifilar` y `planta-arquitectonica`, y se ejecutaron con los casos de este proyecto.

## Decisión

| Parte | Uso |
|---|---|
| Dibujo de `diagrama-unifilar` | Adaptado en `src/electricos/dibujo/unifilar.py`, con el aviso MIT |
| Cálculos y tablas de `diagrama-unifilar` | **No se usan** (México, 220/127 V, NOM-001-SEDE) |
| `planta-arquitectonica` | Copia sin cambios en `terceros/`, solo para generar DXF de prueba |
| Lectura de DWG/DXF | No existe en la referencia. Se construye desde cero, en otra fase |

## Fallos comprobados en sus cálculos

| Tema | Qué pasa |
|---|---|
| 120/240 V | El principal y el alimentador usan 127 V fijos aunque los circuitos sean de 120/240 V. Con 10 000 W por fase da 78,7 A en lugar de 83,3 A y elige 100 A; su propio criterio (1,25 × I) con 120 V daría 125 A |
| Más de 125 A | La lista de interruptores termina en 125 A y el programa se detiene con `StopIteration` |
| Conductor de tierra | Depende solo del interruptor. A 150 m las fases suben por caída de tensión y la tierra se queda igual |
| 240 V con y sin neutro | Todo circuito de más de 127 V se trata como dos fases sin neutro. No hay forma de indicar el neutro, y el tubo se calcula sin él |
| GFCI, AFCI y sobretensiones | No aparecen |
| Caída de tensión sin solución | Si ni el calibre mayor cumple el límite, entrega el resultado sin avisar en la salida ni detenerse |

## Qué debe aprobar el ingeniero

1. **Norma y edición** que rige el proyecto.
2. **Condiciones** de cada caso (`entrada.condiciones` y `continua`): material, aislamiento, temperatura,
   canalización, caída máxima y si la carga es continua. Hoy están en `null`.
3. **Resultados esperados** de los 8 casos de `tests/casos/`. Las entradas son propuestas y también se pueden cambiar.
4. **Reglas** de GFCI, AFCI y supresor de sobretensiones, en `src/electricos/reglas.json`.

Para aprobar un caso: completar todos los `null`, poner `"estado": "aprobado"` y llenar `ingeniero`, `fecha` y `norma`.
Los datos incompletos hacen fallar la prueba. Un caso aprobado también falla hasta que exista el cálculo, a propósito.

Para una regla: `"estado": "aprobada"` con `norma`, `aprobada_por` y `fecha`, más su evaluador en `reglas.py`.
Si falta algo de eso, el resultado sigue siendo "revisar".
