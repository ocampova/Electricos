# Fase 6: automatización, aprendizaje y asistente

## Automatización

- Al aprobar los recintos, la instalación se propone sola.
- Si nadie la corrigió, cambiar los datos eléctricos la vuelve a ubicar completa.
- Si alguien la corrigió, se conserva y solo se agrega o quita lo que cambió, como la salida de un equipo o los detectores.
- Las dos aprobaciones, recintos e instalación, siguen siendo de una persona con su clave.

## Aprendizaje

En la página [**Base de conocimiento**](conocimiento.md). También hay un aviso en la lista de proyectos cuando aparece una sugerencia.

1. Compara la última propuesta con lo que se aprobó, en las 12 casas más recientes del equipo de trabajo.
2. Busca correcciones repetidas en al menos 3 casas y en el 60 % de las casas donde pudieron ocurrir.
3. Rehace la propuesta de esas casas con el cambio. Solo lo sugiere si hay menos que corregir y no aparecen más avisos de reglas.
4. Quien administra el equipo lo adopta o lo descarta. Cada cambio es una versión nueva y se puede deshacer.

Puede aprender la altura de montaje, la separación entre luces, cuántas luces lleva cada circuito, qué agregar en un tipo de cuarto, dónde va el tablero y si la planta alta no lleva otro. También qué no poner, pero solo televisor, telecomunicaciones y luz de pared. **No puede cambiar** reglas, cálculos, protecciones ni los tomacorrientes que pide la norma.

Al aprobar se puede marcar la casa como caso especial para que no enseñe nada. Solo enseñan las casas entregadas y los planos ya hechos que se suban. Los reservados no participan.

## Asistente

En la página de la instalación, pestaña **Pedir cambios**: es una conversación. La persona escribe el cambio y el resultado llega como una revisión sin aprobar, con un botón para deshacerlo. Solo aparece cuando Hermes está configurado.

```
web → pedido → worker → Hermes → modelo
                          ↓
                         MCP: leer_instalacion, proponer_cambios
worker ← operaciones comprobadas ← base
```

- **Qué ve el modelo:** lo que escribe la persona, geometría, tipos de cuarto, circuitos y dispositivos. No recibe nombres, textos del plano, archivos ni el identificador del proyecto.
- **Qué recuerda:** los últimos 8 pedidos del proyecto y si el plano cambió, no cambió o la persona lo deshizo. No recuerda otros proyectos.
- **Qué puede hacer:** agregar, mover, cambiar o eliminar dispositivos del pedido abierto. El código los pega a la pared, comprueba los circuitos y rehace el cálculo.
- **Qué no puede hacer:** aprobar, crear revisiones, leer cuentas o ver otros proyectos. El MCP usa su propio rol de la base, que no tiene esos permisos.
- **Límites:** un pedido a la vez por proyecto, 50 al día por equipo, 20 consultas por pedido y 4 minutos.
- Si alguien guarda otros cambios mientras trabaja, el pedido no se aplica y lo dice.

La configuración está en `deploy/hermes/`: sin terminal, archivos, memoria, habilidades propias, automejora ni envío de métricas.

## Segunda revisión de los cuartos

En **Cuartos**, el programa encuentra los espacios y el asistente los mira después. Usa la misma conexión con Hermes, sin herramientas.

1. Al leer un plano, cada planta con dudas (un cuarto sin nombre, uno nombrado por lo que tiene adentro o un nombre sin contorno) entra en la cola `segundas`. Las demás se revisan con «Revisar con IA».
2. El `worker` dibuja la planta (`extract/retrato.py`) y la envía con las medidas, los muebles y las puertas de cada cuarto.
3. El modelo contesta qué nombrar, unir, dividir, quitar o dibujar. `flujo/segunda.py` descarta lo que no se puede aplicar.
4. La persona acepta o dice que no. Aceptar es una corrección suya, igual que si la hiciera a mano.

- **Qué ve el modelo:** líneas, medidas y tipos de cuarto. No recibe textos del plano, nombres, archivo ni identificadores. Un texto dibujado con líneas sueltas dentro de la casa sí se vería.
- **Límite:** 60 plantas al día por equipo. Si falla, los cuartos quedan igual y se puede repetir.
- Leer otra vez el plano deja sin efecto las sugerencias anteriores.

## Pruebas

| Prueba | Qué comprueba |
|---|---|
| `test_aprender.py` | Cuándo se sugiere, qué no se aprende, permisos y vuelta atrás |
| `test_asistente.py` | Operaciones, cliente MCP real, roles limitados, choques y fallas |
| `test_segunda.py` | La imagen sin textos, qué sugerencias pasan, permisos, límite y fallas |
| `test_hermes.py` | Hermes Agent 1.1.2 real con un modelo simulado: recibe solo las dos herramientas y se rechazan `terminal`, `read_file`, `memory` y `delegate_task` |

La última necesita Hermes instalado (Python 3.14) y se omite sin él:

```sh
HERMES_BIN=/ruta/a/hermes pytest tests/test_hermes.py
```

## Supuestos

- Tres casas bastan para sugerir una costumbre; adoptarla sigue siendo decisión de una persona.
- Un dispositivo a menos de 0,60 m de donde se propuso cuenta como bien ubicado.

## Limitaciones

- La mejora se mide en las mismas casas de donde salió la sugerencia. La evaluación independiente es la de los reservados, en la fase 7.
- Con el modelo real se ha visto un pedido: leyó bien la casa y contestó, sin cambiar nada. Falta ver un cambio hecho por él.
- La imagen oficial ya corre en Railway con `HERMES_SKIP_CONFIG_MIGRATION=1`: sin eso reescribe la configuración al arrancar. Las pruebas usan el mismo código, instalado desde su repositorio.
- Hermes acepta además el nombre reservado `video_read`, que no se ofrece al modelo. Solo lee videos de la misma conversación y aquí no hay ninguno.
