# Fase 5: propuesta, editor y plano eléctrico

**Estado:** construida y probada con planos sintéticos. Falta probarla con un plano real. Las 32 reglas siguen en borrador.

## Qué hace

1. Con los recintos aprobados, el programa propone tomacorrientes, luces, apagadores, equipos, telecomunicaciones y tablero.
2. La persona corrige sobre el plano: mueve, agrega, elimina, cambia de circuito y elige qué luces enciende cada apagador.
3. Quien administra el equipo aprueba con su clave. El `worker` genera entonces el DXF.
4. Queda guardado qué se movió, cambió, eliminó o agregó. De ahí aprenderá el programa.

El plano lleva la planta con circuitos, el cuadro del tablero, la tabla B, la simbología con alturas, las notas y el unifilar.
Todo va en capas `E-*` nuevas y con la marca de borrador.

## Dónde está

| Parte | Archivo |
|---|---|
| Propuesta y comparación | `diseno/propuesta.py`, `diseno/paredes.py` |
| Circuitos, recorridos y resultados | `diseno/asentar.py` |
| Avisos y reglas de ubicación | `diseno/revisar.py` |
| Símbolos, capas y alturas | `diseno/catalogo.yaml` |
| Plano, cuadros y unifilar | `diseno/plano.py`, `diseno/cuadros.py`, `diseno/unifilar.py` |
| Editor | `web/src/Diseno.tsx` |

Por consola: `electricos proponer` y `electricos electrico`.

## Por qué coinciden plano, tabla y JSON

Cada guardado rehace circuitos, longitudes, resultados y validaciones. El plano, los cuadros y la web leen esa misma revisión.
`tests/test_diseno.py` compara los tres, y comprueba que cada entidad del DXF original siga igual.

## Supuestos

- La encimera ocupa la pared de la cocina y el fregadero. El programa avisa para que se compruebe.
- Sin cuarto de pilas, la lavadora va en la fachada de atrás. También avisa.
- Cielo a 2,60 m y 3,00 m entre plantas, para medir los recorridos.
- Los recorridos siguen líneas paralelas a los ejes del plano, por el cielo.
- Las alturas de montaje son las habituales y se pueden cambiar.

## Limitaciones

- El medidor lo ubica la persona. Sin él, la longitud y la caída de la acometida quedan en `REVISAR`.
- Un solo tablero.
- Solo DXF. El DWG necesita ODA, que no está instalado.
- No produce la memoria de cálculo que pide el art. 32.
- No aprovecha todavía las correcciones: las guarda para la biblioteca de patrones.
- No comprueba el espacio de trabajo frente al tablero. Solo que no quede en un lugar prohibido.
