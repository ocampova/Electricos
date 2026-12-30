# Preguntas para los ingenieros

Marcadas por la fase que bloquean. Lo que no tenga respuesta sale como `revisar`.

## Antes de la fase 1

1. ¿Pueden guardar los planos de sus clientes en un servidor externo (Railway)? ¿Necesitan permiso del cliente?
2. ¿Cuántos pares arquitectónico/eléctrico hay? ¿Cuáles 5 se reservan para la evaluación final?
3. ¿Qué versión de AutoCAD usan? ¿Pueden exportar a DXF mientras se define la conversión de DWG?
4. ¿Cada archivo trae una planta, varios niveles o varias láminas? ¿Usan referencias externas?

## Antes de la fase 2

5. ¿Comparten capas y bloques entre ustedes? ¿Hay una plantilla o lista de bloques eléctricos?
6. ¿Quién marcará a mano los recintos correctos de algunos planos, para medir el acierto?

## Antes de cerrar la fase 3

19. ¿Falta algún equipo en la lista del formulario de datos eléctricos? ¿Una piscina queda fuera del piloto?
20. ¿Prefieren escribir la carga en vatios, amperios o HP?

## Para aprobar los cálculos de la fase 4

El programa ya calcula sin estas respuestas. Lo que rige y los requisitos del plano se investigaron: están en [norma.md](norma.md).

9. ¿Están de acuerdo con las reglas y valores de `src/electricos/calc/reglas.yaml`? Hay que compararlos con su libro.
10. ¿Son correctos los valores habituales: cobre, THHN/THWN-2, PVC, 30 °C y caída máxima de 3 %?

### Casos de cálculo por aprobar

Son 8 casos en `tests/casos/`. Las entradas son propuestas y se pueden cambiar.

| Caso | Qué comprueba |
|---|---|
| `principal_dos_cargas_240` | Principal con 120/240 V |
| `mixto_120_y_240_desbalanceado` | Principal con fases desiguales |
| `principal_mayor_125` | Principal de más de 125 A |
| `ramal_mayor_125` | Circuito de más de 125 A |
| `tierra_tramo_corto` y `tierra_tramo_largo` | Tierra cuando aumentan las fases |
| `240_sin_neutro` y `240_con_neutro` | Conductores y tubo |

Para aprobar uno: confirmar los datos de entrada, llenar `esperado` y completar `aprobacion`. Si falta algo, la prueba
falla y dice qué falta.

## Para mejorar la fase 5

Nada de esto detiene el trabajo: hay un valor habitual en uso.

16. ¿Prefieren la arquitectura copiada en el archivo eléctrico o como referencia externa?
17. Las alturas y separaciones se tomaron de un proyecto de apartamentos. ¿Cuáles cambian en una casa?
18. ¿Cuántas horas toma hoy un plano eléctrico de vivienda, hecho a mano?
19. ¿Cuántas salidas de luces ponen como máximo en un circuito? Hoy sale un circuito por cada 60 m² de cada planta, unas 15 salidas, hasta que el programa lo aprenda de sus planos.
20. ¿Desde qué tamaño ponen un tablero en la planta alta, y con qué interruptor lo alimentan? Hoy es desde 60 m² y con 60 A como mínimo.
21. ¿Suman la caída de tensión del alimentador del segundo tablero con la de sus circuitos? Hoy cada tramo se compara por aparte con el máximo.
22. ¿Usan una plantilla propia de memoria de cálculo? La del programa sigue el orden del art. 32 del reglamento.
23. Cerca del transformador la falla entre fase y neutro puede ser mayor que entre fases. ¿Qué valor les da la compañía eléctrica, y cómo lo usan?
24. ¿Qué marca de interruptores instalan normalmente? Con sus curvas se podría completar la coordinación.
25. ¿Qué diámetro mínimo de tubo de acometida les pide cada compañía eléctrica? Hoy sale el menor donde caben los conductores.
26. ¿Qué tamaños de tablero usan y cuántos espacios dejan libres? Hoy es el menor de 12, 16, 20, 24, 30, 32, 40 o 42 que deje un 20 % libre.
27. ¿Está bien el supresor con interruptor de 2 polos y 30 A, y cable calibre 8?
28. ¿Qué cables y tubos ponen en cada salida de telecomunicaciones? Hoy son dos UTP categoría 6, y un coaxial si hay televisor, en tubo de 3/4".
29. ¿Ponen un interruptor o medio de desconexión exterior junto al medidor? La guía de Coopeguanacaste lo muestra. Hoy el principal va solo en el tablero y el detalle dice `REVISAR`.
30. ¿Qué luminarias usan normalmente? Hoy la simbología pone LED de 12 W en el cielo y de 15 W en pared, y aparatos de 15 A.
31. ¿Qué medidas de zanja usan? Hoy son 0,50 m sobre el tubo, 0,30 m hasta el de telecomunicaciones y relleno compactado al 90 %.
32. ¿Reducen el alimentador de cada apartamento al 83 %, como en la acometida de una casa? Hoy sí: cobre 4 AWG para 100 A.
33. En un edificio, ¿ponen el supresor en cada tablero o en el panel de medidores? Hoy va en cada tablero.
34. ¿Está bien la demanda de las cocinas juntas? Hoy cuentan 8, 11, 14, 17 y 20 kW para una a cinco. No pude confirmar los tres primeros valores.
35. ¿A qué altura pide cada compañía los medidores agrupados? Hoy el centro va de 0,80 a 2,00 m.
36. ¿El tablero de áreas comunes lleva también 100 A? Su carga suele ser mucho menor.
37. ¿Exigen detector o alarma en pasillos y gradas comunes, y cada cuánto ponen lámparas de emergencia? Hoy solo hay lámparas, cada 10 m como máximo.
