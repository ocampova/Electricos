# Edificios pequeños de apartamentos

Un proyecto puede ser una casa o un edificio de hasta 20 apartamentos con servicio monofásico de 120/240 V.

## Cómo funciona

1. **Cuartos.** El programa agrupa los cuartos por sus puertas. Un grupo con cocina y baño o dormitorio es un apartamento; pasillos, gradas y demás son áreas comunes. En la pantalla de cuartos cada uno tiene su color y se puede corregir, o decir que es una sola vivienda. Lo que corrige la persona no se vuelve a deducir.
2. **Instalación.** Cada apartamento se resuelve como una vivienda aparte. Los que tienen los mismos cuartos, aunque estén reflejados o en otra planta, reciben la misma instalación. **Copiar a los iguales** lleva la corrección de uno a los demás.
3. **Áreas comunes.** Luces, lámparas de emergencia y tomacorrientes salen de su propio tablero, con su medidor. Ahí van también el portón y la bomba de agua.
4. **Conjunto.** El panel de medidores se calcula con la demanda de todos, que es menor que la suma. Está donde se ponga el medidor.

| Nombre | Qué es |
|---|---|
| `PM` | Panel de medidores |
| `TA`, `TB`… | Tablero de cada apartamento. `TA2` si lleva otro en la planta alta |
| `TSC` | Tablero de servicios comunes |
| `CA1`, `CSC1` | Circuito 1 del apartamento A y de áreas comunes |

## Qué se dibuja

Además de las plantas: acometida y medidores con el unifilar general, los tableros y los detalles. Los tableros iguales van en un solo cuadro. La memoria de cálculo agrega la demanda del conjunto.

## Limitaciones

- Solo se ha probado con un edificio sintético: dos plantas y cuatro apartamentos iguales.
- No hace servicio trifásico, ascensores, locales comerciales, alarma de incendio ni bombas contra incendio.
- No dice si hace falta un transformador: lo define la compañía eléctrica.
- El edificio va en un solo proyecto. Si el plano solo trae el apartamento típico, hay que dibujar los demás.
- Las lámparas de emergencia van en pasillos y gradas comunes. No calcula rutas de salida.
- Un proyecto guardado antes como una sola vivienda sigue igual hasta que se vuelvan a guardar sus cuartos.
