# Preguntas para los ingenieros

Marcadas por la fase que bloquean. Lo que no tenga respuesta sale como `revisar`.

## Antes de la fase 1

1. ¿Pueden guardar los planos de sus clientes en un servidor externo (Railway)? ¿Necesitan permiso del cliente?
2. ¿Cuántos pares arquitectónico/eléctrico hay? ¿Cuáles 5 se reservan para la evaluación final?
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
18. ¿Cuántas horas toma hoy un plano eléctrico de vivienda, hecho a mano?
20. ¿Desde qué tamaño ponen un tablero en la planta alta, y con qué interruptor lo alimentan? Hoy es desde 60 m² y con 60 A como mínimo.
21. ¿Suman la caída de tensión del alimentador del segundo tablero con la de sus circuitos? Hoy cada tramo se compara por aparte con el máximo.
22. ¿Usan una plantilla propia de memoria de cálculo? La del programa sigue el orden del art. 32 del reglamento.
23. Cerca del transformador la falla entre fase y neutro puede ser mayor que entre fases. ¿Qué valor les da la compañía eléctrica, y cómo lo usan?
24. ¿Qué marca de interruptores instalan normalmente? Con sus curvas se podría completar la coordinación.
25. ¿Qué diámetro mínimo de tubo de acometida les pide cada compañía eléctrica? Hoy sale el menor donde caben los conductores.
31. ¿Qué medidas de zanja usan? Hoy son 0,50 m sobre el tubo, 0,30 m hasta el de telecomunicaciones y relleno compactado al 90 %.
32. ¿Reducen el alimentador de cada apartamento al 83 %, como en la acometida de una casa? Hoy sí: cobre 4 AWG para 100 A.
33. En un edificio, ¿ponen el supresor en cada tablero o en el panel de medidores? Hoy va en cada tablero.
34. ¿Está bien la demanda de las cocinas juntas? Hoy cuentan 8, 11, 14, 17 y 20 kW para una a cinco. No pude confirmar los tres primeros valores.
35. ¿A qué altura pide cada compañía los medidores agrupados? Hoy el centro va de 0,80 a 2,00 m.
36. ¿El tablero de áreas comunes lleva también 100 A? Su carga suele ser mucho menor.
37. ¿Exigen detector o alarma en pasillos y gradas comunes, y cada cuánto ponen lámparas de emergencia? Hoy solo hay lámparas, cada 10 m como máximo.
38. En sus planos la demanda es el 50 % de la carga. El cálculo del código dio 75 y 82 % en dos casas que probamos. ¿Lo firman con el 50 %? Hoy el plano muestra los dos y dimensiona con el del código.

## Ya respondidas

Salen de sus planos de ejemplo o de lo que nos dijeron. El programa sigue estos valores.

| Tema | Respuesta |
|---|---|
| Archivos | DWG y DXF |
| Interruptores | No hay de 35 A. Cocina 2P-40 A con cable 8; secadora 2P-30 con 10; calentador 2P-50 con 6; minisplit de 12 000 BTU 2P-20 con 12; circuitos de 120 V con 20 A y 12 |
| Acometida | La caída se calcula a 40 m, con una nota para recalcular si la distancia es otra. Un ejemplo usa 25 m y otro 30 m |
| Desconexión exterior | Interruptor principal 2P-100 A junto al medidor, en caja NEMA 3R |
| Baños | 250 W cada uno |
| Alturas | Apagadores 1,10 m; tomacorrientes 0,30 y 1,20 m; cocina, horno y secadora 0,60 m; luz de pared 2,25 m |
| Tablero y supresor | De 24 polos o más, CH, Square D o equivalente. Supresor tipo 2 de 50 kA, 2P-30 A con cable 8 |
| Conductor de acometida | Aluminio XHHW-2 serie 8000, con tierra de equipos desde el pedestal |
| Puesta a tierra | Tres varillas en triángulo a 3 m, y otra en el pedestal |
| Previstas | Horno 2P-30 A, dos minisplits 2P-20 A y cargador 2P-40 A, sin carga |
| Aparatos y luces | Aparatos de 15 A; spots de 6 y 12 W; luces de cielo, de pared y colgantes de 15 W; proyector doble de 2 x 15 W |
| Telecomunicaciones | RJ45, UTP categoría 6 |
| Nombre del tablero | TA |
| Láminas | Luces y tomacorrientes en plantas separadas |
