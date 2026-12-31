# Fase 1: ingesta y diagnóstico

**Estado:** construida y probada con plantas sintéticas. Se cierra cuando se pruebe con archivos reales.

## Qué hace

1. Se crea un proyecto y se sube un DXF o DWG desde la web.
2. El original se guarda por su huella SHA-256 y nunca se modifica ni se sobrescribe.
3. El `worker` analiza una copia en un proceso aislado, con límite de tiempo y memoria y sin credenciales.
4. La web muestra el plano por capas, con zoom, medición y los hallazgos señalados, junto al reporte: escala, capas, bloques, textos, referencias externas, láminas, dibujos separados,
   posibles bloques explotados y calidad estimada.

También funciona sin servidor: `electricos diagnosticar plano.dxf`. Así un plano se puede revisar sin subirlo.

## Cómo se decide

| Dato | Método |
|---|---|
| Escala | Compara la unidad declarada con el radio de los arcos de puerta (0,55 a 1,25 m). Necesita 2 puertas y 70 % de acuerdo. Solo informa: la aprueba una persona en la fase 2 |
| Bloques explotados | Busca grupos sueltos, pequeños e idénticos. Es un indicio, no una certeza |
| Dibujos separados | Grupos a más de 2 m entre sí con al menos 5 % de las entidades |
| Calidad | **Baja** si algo bloquea, **media** si algo pide atención, **alta** si no hay hallazgos. Sin puntajes ocultos |

Los umbrales son provisionales y están en `ingest/diagnostico.py` y `ingest/geometria.py`.

Los proyectos **reservados** se guardan sin analizar, para no ajustar nada con ellos antes de la fase 7.

## Resultados

- 158 pruebas pasan y 8 se omiten: los casos de cálculo que esperan a los ingenieros.
- La imagen de Docker se construyó y se probó completa con un navegador y Postgres 16: entrada, subida, análisis,
  reporte y descarga idéntica al original.
- 100 000 entidades muy encimadas: 16 s de análisis y menos de 1 s para abrir el plano en la web.

## Limitaciones

- La vista previa es solo para mirar: no muestra imágenes incrustadas y se recorta en planos enormes. Ningún cálculo
  sale de ella.
- **Ningún plano real probado.** La calidad estimada puede cambiar al ver archivos reales.
- **DWG:** lo abre LibreDWG (ver `convertidor/`). Se probó con archivos 2000, 2013 y 2018 hechos por otro programa y con
  uno original de AutoCAD (formato 2018). Si no se puede abrir, el reporte pide exportarlo a DXF.
- En Railway se comprobó que la web responde, exige sesión y migró la base. Falta la primera subida con un usuario real,
  que también probará el bucket: hasta ahora solo se usó un S3 simulado.
- Cada equipo ve solo sus proyectos. Los permisos de aprobación llegan en la fase 2.
- Los proyectos no se pueden mover a otro equipo. Al eliminarlos dejan de verse, pero sus archivos siguen guardados.
