# Base de conocimiento

El programa aprende cómo resuelve una casa cada equipo. Aprende de dos fuentes:

- **Planos eléctricos ya hechos**, que se suben todos juntos sin crear proyectos.
- **Proyectos entregados**: los que se cierran con «Dar por entregado».

## Subir planos ya hechos

En **Base de conocimiento**, arrastrar los DXF: uno por casa. Cada archivo tiene que cumplir esto:

- Ser DXF. Un DWG se guarda, pero no se puede leer.
- Traer la casa dibujada con los nombres de los cuartos. Si es una referencia externa, hay que unirla al archivo.
- Tener los símbolos como bloques.

Las láminas de luces y de tomacorrientes pueden venir en el mismo archivo: se toman como una sola casa.

Si un símbolo no se reconoce, la página muestra su dibujo y pregunta qué es. La respuesta vale para todos los planos del equipo. **No usar** saca un plano del aprendizaje sin borrarlo.

## Dar por entregado

Es el último paso de un proyecto y lo hace quien administra el equipo. Si el plano se retocó en AutoCAD, se sube el DXF final y también se aprende de esos retoques. El proyecto queda cerrado hasta que se reabra.

## Cómo aprende

1. Lee los cuartos y los símbolos del plano.
2. Propone la instalación sobre esos mismos cuartos.
3. Compara las dos. Lo que se repite en al menos 3 casas, y en 6 de cada 10, sale como sugerencia.
4. Una persona la adopta o la descarta. Se puede deshacer.

Una costumbre no cambia reglas, cálculos ni los tomacorrientes que pide la norma.

Desde la terminal: `electricos leer-electrico plano.dxf` muestra qué se reconoció.

## Pruebas

`tests/test_conocimiento.py` usa **planos sintéticos**: los que dibuja el programa, disfrazados con otros nombres de bloque, otra simbología y dos láminas.

## Limitaciones

- No se ha probado con un plano real de una oficina. Es probable que haya que ajustar los nombres de `src/electricos/extract/base.yaml`.
- No reconoce símbolos explotados en líneas sueltas.
- No lee los circuitos ni los calibres del plano, solo qué hay y dónde.
- Si el plano no dice la altura, no la supone como costumbre.
- El DXF final solo se compara si el proyecto tiene un único plano arquitectónico.
- Aprende de las 40 casas más recientes y prueba cada sugerencia en 16.
