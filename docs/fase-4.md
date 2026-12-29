# Fase 4: cálculo y reglas

**Estado:** construida. Ningún resultado sale aprobado porque las 26 reglas siguen en borrador y los 8 casos esperan a un ingeniero.

## Qué hace

- `calc/reglas.yaml`: las reglas, con artículo, descripción propia y valores. Las fuentes están en [norma.md](norma.md).
- `calc/motor.py`: corriente, protección, conductores, neutro, tierra, tubo, caída, demanda y principal.
- `calc/base.py`: primer cuadro de circuitos con el área, los equipos y los circuitos mínimos del reglamento.
- Web: cuadro de cargas apenas se aprueban los recintos, sin exigir ningún otro dato.
- CLI: `electricos calcular revision.json`.

## Cómo se decide el estado

Un resultado es `aprobado` solo si sus reglas están aprobadas, sus datos confirmados y sus resultados previos aprobados.
Si falta un dato, el valor queda vacío y dice por qué. Los valores habituales supuestos se muestran y nunca cuentan como confirmados.

## Pruebas

`tests/test_calculo.py` compara con cuentas hechas a mano y con los calibres publicados para acometidas de vivienda.
Comprueban el programa; no sustituyen los casos de los ingenieros.

## Criterios conservadores

- El conductor soporta la protección completa: no usa el permiso de subir a la protección siguiente.
- Terminales de 60 °C hasta 100 A, salvo la acometida de la vivienda.
- El neutro es igual a las fases.
- Varias cocinas u hornos suman la demanda de cada uno por separado.

## Limitaciones

- Solo cobre, con aislamientos THHN, THWN y THWN-2 en tubo PVC cédula 40 o EMT. Otros quedan en `revisar`.
- Cada circuito va solo en su tubo.
- La caída usa resistencia en corriente continua, sin reactancia. En calibres grandes queda algo por debajo de la real.
- La protección de motores y aires acondicionados se deja vacía: sale de la placa.
- Faltan las longitudes, así que la caída del cuadro preliminar está vacía. Se conocen al ubicar los dispositivos, en la fase 5.
- GFCI y AFCI se evalúan al ubicar las salidas, en la fase 5.
- El área se toma de los recintos con muros de 15 cm.
- No aplica el cálculo de vivienda de interés social.

## Supuestos

Cobre, THHN/THWN-2, PVC, 30 °C, caída máxima de 3 % y factor de potencia 1, solo cuando la persona no indica otra cosa.
