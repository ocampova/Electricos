# Qué rige en Costa Rica y de dónde sale cada regla

Consultado el 29 de diciembre de 2026 en publicaciones oficiales. Todo está resumido en palabras propias.

## Norma vigente

| Norma | Estado | Fuente |
|---|---|---|
| **NFPA 70, edición 2020, en español** | Código Eléctrico de Costa Rica desde el 10 de julio de 2024 | [La Gaceta 126](https://ciemicr.org/wp-content/uploads/2024/07/Gaceta-Oficializacion-NFPA-70-2020-MEIC.pdf) |
| Decreto 36979-MEIC (RTCR 458:2011) y sus reformas de 2014, 2019 y 2022 | Oficializa el código y sus modificaciones nacionales | [Texto consolidado](https://cfia.or.cr/site/wp-content/uploads/2024/pdf/formularios/inspecciones/decreto-36979-meic-codigo-electrico-de-costa-rica-y-sus-reformas-a-febrero-2022.pdf) |
| Reglamento para el trámite de planos y la conexión de los servicios eléctricos, CFIA, 2020 | Contenido de los planos y circuitos mínimos | [Reglamento](https://cfia.or.cr/site/wp-content/uploads/2024/pdf/descargas/reglamentos/ejercicio/reglamento-para-el-tramite-de-planos-y-la-conexion-de-los-servicios-electricos.pdf) |

- Una edición nueva solo rige cuando el MEIC la comunica en La Gaceta. No encontré ninguna posterior a la 2020.
- El CIEMI, con la aprobación del CFIA, interpreta el código.

## Lo que cambia para una vivienda

- **Circuitos mínimos** (reglamento del CFIA, art. 15): dos de iluminación y tomacorrientes de 15 o 20 A, dos de cocina
  de 20 A y 1500 VA, uno de baño de 20 A, uno de lavandería de 20 A y 1500 VA, uno de cocina eléctrica de 8000 VA o más
  y uno de calentador de 6000 VA o más, ambos a 240 V. También una salida de telecomunicaciones.
- **AFCI:** la reforma de 2022 derogó la modificación nacional de 210.12. Rige lo que diga la edición 2020.
- **Vivienda de interés social:** el decreto da otra carga mínima en 220.14(M). El piloto no la aplica.
- **Quién firma** (art. 9): ingeniería eléctrica, electromecánica o en mantenimiento industrial. Civil, construcción y
  arquitectura solo hasta 80 m² y 18,5 kVA, con cursos aprobados.

## Contenido del plano eléctrico (art. 14 y 18)

Ubicación, simbología con alturas de montaje, unifilar, planta con todos los circuitos, recorrido de alimentadores,
puesta a tierra, notas y detalle de tableros. Cada circuito lleva posición, calibre, aislamiento, tubo, protección,
polos, VA, tensión y **caída de tensión**. La tabla resumen B va arriba a la derecha de la primera lámina. La corriente de
cortocircuito en cada tablero solo es obligatoria en el plano si hay transformador, pero la memoria de cálculo la pide (art. 32).
La fase 5 genera los unifilares, la planta, los cuadros, la simbología, las notas y la tabla B. También los detalles de
acometida y de puesta a tierra, el cajetín, y la tabla B en su lugar. La lámina de ubicación sale si alguien la
llena, con coordenadas en CRTM05. La memoria de cálculo trae demanda, cortocircuito y coordinación, que es lo que pide el art. 32.

## Valores de las reglas

Están en `src/electricos/calc/reglas.yaml`. El texto oficial del código no es de acceso abierto, así que los valores se
contrastaron con resúmenes de búsqueda de sitios técnicos, **no con el libro**. Un ingeniero debe compararlos antes de
aprobar cada regla.

| Regla | Contraste |
|---|---|
| Ampacidad del cobre, factores de temperatura, tierra de equipos, electrodo, calibres pequeños | Coinciden. Sin segunda fuente: ampacidad de 300 y 400 kcmil |
| Acometida de vivienda | El 83 % coincide, y también los calibres publicados para 100 y 200 A |
| Resistencia del cobre | Coincide. Sin segunda fuente: 3 y 3/0 AWG y de 300 kcmil en adelante. Todos cumplen la relación física entre resistencia y área |
| Áreas de conductores y tubos | Coinciden. Sin segunda fuente: conductores de 250 kcmil en adelante y tubos de 2 1/2" y EMT de 3" |
| Demanda general, fijos, secadora y cocina de hasta 12 kW o más | Coinciden. Sin segunda fuente: 80 % para una cocina de menos de 8,75 kW y el tramo de más de 120 kVA |
| Servicio mínimo de 100 A y supresor | Coinciden |
| Separación en paredes (1,80 m), pared mínima (0,60 m), encimera desde 0,30 m, baño a 0,90 m del lavatorio, pasillo desde 3 m | Coinciden |
| Lugares con GFCI y con AFCI; tablero fuera de baños y clósets | Coinciden |
| Separación en encimera (1,20 m), salidas exteriores y de cochera, espacio frente al tablero, iluminación mínima | Sin segunda fuente |
| Aluminio: tierra de 100 A (#6) y 200 A (#4), y electrodo hasta 3/0 | Coinciden |
| Aluminio: ampacidad, resistencia, calibres pequeños, resto de tierra y electrodo; áreas del XHHW-2 | **Sin segunda fuente.** Cumplen la relación física entre resistencia y área |
| Altura del medidor (1,75 a 2 m) y de la conduleta (3 m), tubo expuesto metálico | Leído en la guía de Coopeguanacaste de 2024, que remite a la norma AR-NT-SUINAC de ARESEP. No leí esa norma ni las guías de otras compañías |
| Protección de aires y motores (hasta 1,75 veces su corriente) y cortocircuito supuesto de 10 000 A | Sin segunda fuente. Manda la placa del equipo y el dato de la compañía |
| Tubo PVC enterrado: 0,45 m en la casa, 0,60 m bajo calle | Coincide con resúmenes técnicos |
| Cinta de aviso 0,30 m sobre el tubo de la acometida | Sin segunda fuente |
| Tamaño del tablero, supresor, telecomunicaciones, medidas de la zanja, longitud supuesta de la acometida, carga de los baños, circuito del calentador, watts de luminarias y amperios de aparatos | Criterio de diseño, no norma |
| Detectores de humo: ubicación y distancias | Sin segunda fuente. No confirmé que sean obligatorios en Costa Rica, ni en qué viviendas |
| Cocinas de varios apartamentos: 17 kW para cuatro, 20 para cinco, 21 para seis; factores de secadoras | Coinciden. Sin segunda fuente: 8, 11 y 14 kW para una a tres cocinas |
| Reducción del alimentador de un apartamento, supresor en cada tablero, altura de los medidores agrupados | Sin segunda fuente |
| Coeficientes de temperatura del cobre y del aluminio, para el cortocircuito | Sin segunda fuente |
| Margen de carga continua y de motores, columna de los terminales, lista de protecciones | Sin segunda fuente |
