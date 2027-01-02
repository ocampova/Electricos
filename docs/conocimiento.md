# Base de conocimiento

El programa aprende cómo resuelve una casa cada equipo. Aprende de dos fuentes:

- **Planos eléctricos ya hechos**, que se suben todos juntos sin crear proyectos.
- **Proyectos entregados**: los que se cierran con «Dar por entregado».

## Subir planos ya hechos

En **Base de conocimiento**, arrastrar los planos en DWG o DXF: uno por casa. El programa aprovecha lo que traiga cada uno.

- **Tamaño del dibujo:** si la unidad del archivo no cuadra con las puertas, manda el tamaño de los muebles.
- **Rayas de los conductores en las tuberías:** las reconoce por su dibujo; no son un aparato ni pregunta por ellas.
- **Cuartos sin nombre:** los deduce por lo que tienen adentro: camas, inodoros, fregaderos, cocinas, sofás, comedores, pilas, clósets y gradas, aunque estén dibujados con líneas sueltas. Una sala con cocina abierta llega hasta la línea que marca el borde de la planta. Si no hay seguridad, el cuarto queda sin nombre y se aprende lo demás.
- **Láminas metidas en un bloque, o ampliadas:** las abre y saca la escala del ancho de las puertas.
- **Símbolos en líneas sueltas:** los vuelve a juntar y los busca en la simbología del plano. Reconoce los que son un círculo con algo, los apagadores con una S y el tablero.
- **Sin cuartos:** si la casa no se pudo leer (por ejemplo, es una referencia externa sin unir), aprende las alturas que dice la simbología.

Para aprender cuántas luces van en cada circuito, el plano necesita una de estas dos cosas:

- El cuadro del tablero como texto o tabla, con el número del circuito y una descripción que empiece por «Iluminación», «Alumbrado» o «Luces».
- El circuito escrito junto a las luces, como `TA/ 1` o `C-1`, en al menos la mitad de ellas.

Si las dos no coinciden, no se usa ninguna. La lista de planos dice cuántos circuitos de luces se leyeron.

Las láminas de luces y de tomacorrientes pueden venir en el mismo archivo: se toman como una sola casa.

Con el asistente activo, cada plano pasa también por una mirada interna (`flujo/ejemplos.py`):

- **Cuartos:** nombra los que quedaron sin nombre, hasta en 2 plantas. Una planta repetida en otra lámina se mira una sola vez.
- **Símbolos:** dice qué son los que faltan, por su dibujo y por dónde están. Quedan en **Lo aprendido**, donde se pueden corregir.
- **Costumbres:** anota cómo ubica las cosas la oficina. Las usa el repaso de la instalación, no la propuesta del programa.

Recibe imágenes sin textos del plano. El límite es de 40 lecturas al día. Si falla, queda lo que leyó el programa.

Sin asistente, si un símbolo no se reconoce la página muestra su dibujo y pregunta qué es. La respuesta de una persona vale para todos los planos del equipo y manda sobre la del asistente. **No usar** saca un plano del aprendizaje sin borrarlo.

## Dar por entregado

Es el último paso de un proyecto y lo hace quien administra el equipo. Si el plano se retocó en AutoCAD, se sube el archivo final y también se aprende de esos retoques. El proyecto queda cerrado hasta que se reabra.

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

- Se ha probado con un solo plano real, y no todos sus cuartos quedaron con nombre. Es probable que haya que ajustar los nombres de `src/electricos/extract/base.yaml`.
- Un símbolo explotado que no es un círculo, un apagador con S ni un tablero no se reconoce.
- Un espacio abierto y sin nombre, como una cochera, no cuenta como cuarto.
- De los circuitos solo lee cuántos son de luces. No lee calibres ni protecciones.
- Un cuadro pegado como imagen no se puede leer.
- Si el plano no dice la altura, no la supone como costumbre.
- El plano final solo se compara si el proyecto tiene un único plano arquitectónico.
- Aprende de las 40 casas más recientes y prueba cada sugerencia en 16.
