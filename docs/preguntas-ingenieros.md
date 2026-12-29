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

## Antes de la fase 4

7. ¿Qué edición del código rige hoy y desde cuándo? El plan supone NEC 2020 en español, sin confirmar.
8. ¿Qué excepciones nacionales aplican a viviendas?
9. ¿Qué método de demanda usan?
10. ¿Qué valores usan de material, aislamiento, temperatura, canalización y caída de tensión máxima, en circuitos y en
    alimentador?
11. ¿De dónde obtienen la corriente de cortocircuito de la compañía eléctrica? ¿Cuándo la exigen en viviendas?
12. ¿Cuándo exigen GFCI, AFCI y supresor de sobretensiones?
13. Al aumentar las fases por caída de tensión, ¿cómo aumentan el conductor de tierra?
14. ¿Quién puede aprobar reglas?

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

## Antes de la fase 5

15. ¿Qué debe contener el plano según el CFIA para una vivienda: tablas, unifilar, notas, escalas y simbología?
16. ¿Prefieren la arquitectura copiada en el archivo eléctrico o como referencia externa?
17. ¿Qué alturas y separaciones usan por costumbre y cuáles exige la norma?
18. ¿Cuántas horas toma hoy un plano eléctrico de vivienda, hecho a mano?
