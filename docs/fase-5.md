# Fase 5: propuesta, editor y plano eléctrico

**Estado:** construida y probada con planos sintéticos. Falta probarla con un plano real. Las 38 reglas siguen en borrador.

## Qué hace

1. Con los recintos aprobados, el programa propone tomacorrientes, luces, apagadores, equipos, telecomunicaciones y tablero.
2. La persona corrige sobre el plano: mueve, agrega, elimina, cambia de circuito y elige qué luces enciende cada apagador.
3. Quien administra el equipo aprueba con su clave. El `worker` genera entonces el DXF.
4. Queda guardado qué se movió, cambió, eliminó o agregó. De ahí aprenderá el programa.

El plano trae tres láminas A1 listas para imprimir (con dos plantas, son más):

- **E1, iluminación:** luces, apagadores y sus circuitos, con la tabla B arriba a la derecha.
- **E2, tomacorrientes:** tomacorrientes, equipos, telecomunicaciones y detectores.
- **E3, cuadros:** circuitos, datos del tablero (espacios, barras, libres), simbología con watts, amperios y alturas, notas y unifilar.
- **E4, detalles:** acometida con alturas y tubos, zanja, puesta a tierra, unifilar de telecomunicaciones y conexión de apagadores y tomacorrientes.

Todas llevan a la derecha el cajetín con proyecto, propietario, cédula, catastro, folio real, dirección, profesional, contenido, escala,
fecha y número de lámina. Se llena en «Cajetín y ubicación».

En el modelo, las luces y los tomacorrientes son **dos dibujos separados**, como en los planos de la oficina: las luces sobre la planta
original y los tomacorrientes sobre una copia a la derecha, cada una con su título. Con dos plantas van primero las de luces. La original no
se toca (`diseno/copia.py`). El plano retocado en AutoCAD se vuelve a leer como una sola casa.

Las láminas son vistas de esos dibujos. La planta sigue los patrones de los planos de la oficina:

- Luz de dos círculos, tomacorriente con dos rayas (relleno si va alto), `WP`, `TV`, `GFCI` y la sigla del equipo: `CAL`, `SEC`, `COC`.
- El apagador es una `S` con las letras de sus luces (`B,C`), y un `3` delante si es de tres vías. Las luces llevan la misma letra.
- La tubería va en arcos de salida a salida y hasta cada apagador, con una raya por conductor: fases, neutro, retornos, viajeros y,
  con su símbolo en la punta, la tierra. Si los retornos piden un tubo mayor que el del circuito, ese tramo lo dice.
- Una sola flecha por circuito llega al tablero, con su rótulo en un recuadro: `TA/ 10-12`, tablero y espacios.
- Si la tubería sigue en otra planta, hay una flecha en cada una: `SUBE A "U"`, `BAJA A TA/ 5`.
- Los rótulos buscan un lugar donde no tapen símbolos, tubería, paredes ni textos. El que queda lejos lleva una línea a su símbolo.

Todo va en capas `E-*` nuevas y con la marca de borrador.

## Dónde está

| Parte | Archivo |
|---|---|
| Propuesta y comparación | `diseno/propuesta.py`, `diseno/paredes.py` |
| Circuitos, recorridos y resultados | `diseno/asentar.py` |
| Avisos y reglas de ubicación | `diseno/revisar.py` |
| Símbolos, capas y alturas | `diseno/catalogo.yaml` |
| Letras, retornos y viajeros de los apagadores | `diseno/control.py` |
| Dónde va cada rótulo | `diseno/rotulos.py` |
| Plano, láminas, cuadros y unifilar | `diseno/plano.py`, `diseno/copia.py`, `diseno/laminas.py`, `diseno/cajetin.py`, `diseno/detalles.py`, `diseno/telecom.py`, `diseno/cuadros.py`, `diseno/unifilar.py` |
| Editor | `web/src/Diseno.tsx` |

Por consola: `electricos proponer` y `electricos electrico`.

## Por qué coinciden plano, tabla y JSON

Cada guardado rehace circuitos, longitudes, resultados y validaciones. El plano, los cuadros y la web leen esa misma revisión.
`tests/test_diseno.py` compara los tres, y comprueba que cada entidad del DXF original siga igual.

## Costumbres de oficina

Salen de un solo proyecto real, un edificio de apartamentos. Son valores en `calc/reglas.yaml` y `diseno/catalogo.yaml`, no exigencias de la norma.

- Mínimo #12 y 20 A en los circuitos de 120 V.
- Iluminación en circuitos aparte de los tomacorrientes.
- Una luz cada 2 m, o cada 3 m afuera y en la cochera.
- Tomacorrientes a 0,30 m, apagadores a 1,10 m y televisor a 1,80 m.
- Puesta a tierra: tres varillas en apartamentos, como en ese proyecto; dos en una casa.

**Casa o apartamento.** Se elige en los datos eléctricos. Solo el apartamento lleva detectores de humo con circuito propio.

## Supuestos

- La encimera ocupa la pared de la cocina y el fregadero. El programa avisa para que se compruebe.
- Sin cuarto de pilas, la lavadora va en la fachada de atrás. También avisa.
- Cielo a 2,60 m y 3,00 m entre plantas, para medir los recorridos.
- Los recorridos siguen líneas paralelas a los ejes del plano, por el cielo.
- Las alturas de montaje son las habituales y se pueden cambiar.

## Memoria de cálculo y ubicación

| Qué | Dónde |
|---|---|
| Memoria en Word, con las operaciones y sus números | `memoria.py`; orden `electricos memoria` |
| Coordenadas de Google Maps, grados o CRTM05 | `ubicacion.py` |
| Lámina de ubicación | `diseno/croquis.py`; opción `--ubicacion` de `electricos electrico` |

La memoria se descarga junto al plano, con la instalación aprobada. Al cambiar la ubicación el plano se genera otra vez; no hace
falta aprobar de nuevo.

## Limitaciones

- El medidor lo ubica la persona. Sin él, la longitud y la caída de la acometida se calculan a 40 m, con una nota en el plano.
- Una planta alta grande lleva su propio tablero. Para varios apartamentos, vea [edificios](edificios.md).
- A la caja del apagador no se le cuenta el neutro. Hay que agregarlo si es inteligente; el plano lo dice en una nota.
- Las letras de los apagadores solo salen en el plano, no en el editor.
- Las instalaciones hechas antes de separar la iluminación deben proponerse de nuevo y aprobarse otra vez.
- El plano que se entrega es DXF, también si el original era DWG.
- La memoria de cálculo no compara curvas de protección y calcula el cortocircuito solo entre fases.
- No comprueba el espacio de trabajo frente al tablero. Solo que no quede en un lugar prohibido.
