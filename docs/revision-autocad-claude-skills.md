# Revisión de `autocad-claude-skills`

Repositorio: https://github.com/santmun/autocad-claude-skills (MIT), commit `5151675`.
Se leyeron completas `diagrama-unifilar` y `planta-arquitectonica`, y se ejecutaron con los casos de este proyecto.

## Decisión

| Parte | Uso |
|---|---|
| Dibujo de `diagrama-unifilar` | Prototipo en `prototipos/electricos_proto/dibujo/unifilar.py`, con el aviso MIT |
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

Lo que debe aprobar el ingeniero está en [preguntas-ingenieros.md](preguntas-ingenieros.md).
