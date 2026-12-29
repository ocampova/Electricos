# Fase 2: recintos

**Estado:** construida y probada con plantas sintéticas. Falta probarla con planos reales y la aprobación de la fase.

## Qué hace

1. Después del diagnóstico, el `worker` reconoce recintos, puertas, ventanas, pasos sin puerta y muebles.
2. El resultado es la primera **revisión** del proyecto, en el contrato JSON. Cada cambio crea otra; ninguna se modifica.
3. La web muestra los recintos sobre el plano. Se pueden renombrar, mover, dibujar, dividir, unir y eliminar.
4. Una persona que administra el equipo confirma la escala y aprueba con su clave. Queda su nombre, la fecha y la huella.
5. Se genera un **DXF de control**: el original más capas `E-CTRL-*`, para comprobar el resultado en AutoCAD.

Sin servidor: `electricos reconocer plano.dxf` y `electricos control plano.dxf revision.json <id del archivo> salida.dxf`.

## Cómo se reconoce

| Elemento | Método |
|---|---|
| Muros | Dos líneas paralelas a 7–32 cm. Si las capas dicen cuáles son muros, solo esas; si no, los espesores que se repiten en la casa |
| Puertas | Arcos de 90° que tocan un muro |
| Ventanas | Por capa o bloque; si no, tres o más líneas paralelas dentro de un muro |
| Pasos | Una punta de muro frente a otro muro |
| Recintos | Lo que queda encerrado al tapar las aberturas |
| Exteriores sin muros | El contorno cerrado que tiene un solo nombre y colinda con la casa |
| Tipo | El texto escrito dentro. Con varios nombres o ninguno, queda en `revisar` |
| Muebles | El nombre del bloque |

Los nombres de capas, bloques y recintos se configuran en `extract/base.yaml`, o en otro archivo con
`ELECTRICOS_MAPEO`. Los umbrales están en `extract/planta.py` y son provisionales.

## Resultados

Comparado con la verdad conocida de dos casas sintéticas (12 recintos). Acierto: misma forma (80 % de coincidencia) y mismo tipo.

| Plano | Recintos | Puertas y ventanas |
|---|---|---|
| Limpio | 12 de 12 | 19 de 19 |
| Todo en una capa | 12 de 12 | 19 de 19 |
| Bloques explotados | 12 de 12 | 19 de 19 |
| Una capa, explotado, en milímetros y con unidad equivocada | 12 de 12 | 19 de 19 |
| Girado 30°, limpio y desordenado | 12 de 12 | 19 de 19 |

Estos números **no predicen el acierto en planos reales**: los umbrales se ajustaron con estas mismas casas. El acierto real
se mide solo: al aprobar, el sistema compara lo que reconoció con lo que aprobó la persona, y lo guarda.

- 214 pruebas pasan y 8 se omiten: los casos de cálculo que esperan a los ingenieros.
- 100 000 entidades: 7 s.

## Limitaciones

- **Ningún plano real probado.** Muros curvos, muros de una sola línea y muros sólidos sin bordes no se reconocen.
- Las puertas corredizas y las dibujadas sin arco salen como paso o no salen.
- Sin capas ni bloques, un mueble pegado a la pared puede recortar un recinto. La web avisa y se corrige a mano.
- Los muebles de bloques explotados no se reconocen y todavía no se agregan a mano. Los equipos se confirman en la etapa 3.
- Reconocer un plano de nuevo reemplaza las correcciones de ese plano. Las revisiones anteriores quedan en la base.
- La web no compara ni recupera revisiones anteriores.

## Supuestos

- Un proyecto es una casa. Cada dibujo separado con recintos es una planta; la web permite descartar los que no lo sean.
- Una cochera sin muros se marca a la intemperie solo si su contorno es una línea sola; la persona lo corrige.
- El área es interior, sin muros: no coincide con la que suelen escribir los planos, a ejes.
