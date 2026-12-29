# Plan del piloto

Entra un DWG/DXF arquitectónico de una vivienda unifamiliar y sale un **borrador** eléctrico para que un ingeniero lo
revise. Nunca es un plano final. Las razones de cada decisión están en [decisiones.md](decisiones.md) y las dudas
abiertas en [preguntas-ingenieros.md](preguntas-ingenieros.md).

## 1. Arquitectura

```
 Ingeniero ──HTTPS──> web ──────┐
                                ├──> Postgres   (proyectos, revisiones, aprobaciones, cola, auditoría)
                      worker ───┤
                        │       └──> Bucket privado (originales y generados)
                        │ pide una propuesta
                        v
                      hermes ──> mcp ──> Postgres (rol limitado)
```

| Servicio | Hace | No puede |
|---|---|---|
| `web` | Interfaz, usuarios, aprobaciones, subida y descarga | Calcular ni dibujar |
| `worker` | Ejecuta las etapas en orden, calcula, valida y dibuja | Aprobar |
| `mcp` | Da al agente datos sin identificar y recibe propuestas | Leer archivos, usuarios o aprobaciones |
| `hermes` | Propone dispositivos y circuitos | Acceder a la base, el bucket, la terminal o la CLI |

Solo `web` tiene dominio público. El núcleo es una librería de Python sin dependencia de Hermes, Railway ni la web.

### Estructura del repositorio

```
esquema/                 contrato JSON del proyecto y de las reglas
src/electricos/          (desde la fase 1)
  ingest/ normalize/ extract/ library/ propose/ calc/ rules/ render/
  learn/                 comparación de correcciones y cambios propuestos
  flujo/                 estados, aprobaciones, cola y auditoría
  mcp_server/ api/ cli/
web/                     interfaz
config/mapeos/           YAML de capas y bloques, uno por oficina
config/reglas/           una regla por archivo
deploy/                  Dockerfiles y configuración de Hermes
tests/                   casos de ingenieros y plantas sintéticas
prototipos/              código previo al plan, no es producción
data/                    fuera de Git
```

Las carpetas se crean cuando tengan contenido.

## 2. Flujo

| # | Etapa | Quién | Sale |
|---|---|---|---|
| 1 | Leer planta | código | Recintos, aberturas y muebles con confianza |
| 2 | **Aprobar** recintos, escala y unidades | persona | Aprobación |
| 3 | Completar requisitos | persona | Servicio, equipos y condiciones |
| 4 | Buscar similares | código | Proyectos de referencia |
| 5 | Proponer dispositivos y circuitos | agente | Propuesta validada contra el esquema |
| 6 | **Aprobar** ubicaciones | persona | Aprobación |
| 7 | Calcular | código | Resultados |
| 8 | Validar | código | `cumple`, `no_cumple` o `revisar` por regla |
| 9 | Generar plano y reporte | código | DXF/DWG y reporte |
| 10 | **Revisión** final | persona | Correcciones y motivos |

- Al subir un archivo todo avanza solo y se detiene en 2, 3, 6 y 10. La 3 se salta si el formulario ya está completo.
- Cada cambio crea una **revisión** nueva e inmutable. La aprobación guarda usuario, fecha y hash de lo aprobado.
- Cambiar una etapa invalida las aprobaciones posteriores.
- `no_cumple` vuelve a la 5 o la 7, con 3 intentos por defecto. Después espera a una persona.
- Volver a la 5 exige aprobar otra vez las ubicaciones si alguna cambió.
- `revisar` no bloquea el borrador: sale marcado en el plano y en el reporte.

## 3. Aprendizaje controlado

1. El ingeniero corrige el borrador en la web o en AutoCAD y sube el resultado.
2. El sistema lo compara y registra dispositivos aceptados, movidos, agregados y eliminados.
3. El ingeniero marca el motivo: error, preferencia o caso especial. Solo los dos primeros sirven para aprender.
4. Si una corrección se repite en varios proyectos, se propone un cambio de patrón, mapeo o criterio de ubicación.
5. Se compara antes y después con los proyectos de patrones. Los reservados no participan.
6. Una persona lo aprueba y se activa como versión nueva. Se puede volver a la anterior.

Nunca cambian por esta vía: reglas, cálculos, permisos, código ni skills del agente.

## 4. Interfaz

- **Proyectos:** estado, qué espera cada uno y de quién, y métricas.
- **Plano:** la arquitectura de fondo, sin edición, y encima recintos y dispositivos editables.
- **Requisitos:** formulario. Lo vacío queda en `revisar`.
- **Pendientes:** todo lo que está en `revisar` o `no_cumple`, con enlace a su lugar en el plano.
- **Aprobar y descargar**, historial de revisiones y comparación.
- **Reglas y aprendizaje:** solo para quien tenga el permiso.

## 5. Seguridad y confidencialidad

- Planos solo en el Railway del proyecto o en la máquina del ingeniero. Nunca en Git.
- El modelo recibe tipos de recinto, geometría en coordenadas locales y requisitos. No recibe archivos, textos
  libres del plano, nombres, direcciones ni número de plano.
- Los originales se guardan por hash y no se sobrescriben.
- Los textos del plano son datos, nunca instrucciones para el agente.
- Hermes corre solo con las herramientas MCP permitidas por nombre, sin terminal, archivos, web, código, memoria ni
  edición de skills. Una prueba consulta la lista real de herramientas y falla si aparece otra.

## 6. Fases

Cada fase termina con pruebas, resultados reales, supuestos, limitaciones y tu aprobación.

| Fase | Contenido | Se termina cuando |
|---|---|---|
| **0** | Plan, esquema y decisiones | Lo apruebas |
| **1** | Ingesta y diagnóstico. Despliegue base: acceso, subida de archivos y reporte en la web | Cada archivo real produce un reporte y el original conserva su hash |
| **2** | Normalización y extracción, DXF de control, visor y aprobación de recintos | Se mide el acierto contra recintos marcados por una persona |
| **3** | Formulario de datos eléctricos. Biblioteca de patrones con los 10 pares | Lo vacío queda en `revisar`. La búsqueda no puede leer los 5 reservados |
| **4** | Cálculo y reglas | Pasan los casos aprobados; lo demás da `revisar` |
| **5** | Propuesta, editor, plano, tabla y registro de correcciones. Luego el unifilar | Arquitectura intacta; plano, tabla y JSON coinciden |
| **6** | MCP, Hermes, automatización completa y ciclo de aprendizaje | El agente no puede aprobar ni salirse de sus herramientas |
| **7** | Evaluación con los 5 reservados | Reporte de métricas |

En la fase 5 las propuestas llegan por JSON. Eso permite probar todo el sistema antes de conectar al agente.

## 7. Pruebas obligatorias

- **Arquitectura intacta:** se comparan todas las entidades originales antes y después; solo pueden aparecer nuevas en
  capas eléctricas.
- **Coincidencia:** se relee el DXF generado y se compara con el JSON y la tabla.
- **Reglas en borrador:** nunca devuelven `cumple`.
- **Aprobaciones:** ni `mcp` ni `worker` pueden crearlas, tampoco escribiendo directo en la base.
- **Reservados:** la biblioteca y el aprendizaje no pueden leerlos antes de la fase 7.
- **Marca:** todo plano lleva "BORRADOR - REQUIERE REVISIÓN PROFESIONAL".

## 8. Métricas

| Métrica | Cómo se mide |
|---|---|
| Recintos bien detectados | Los que la persona no corrigió, sobre el total |
| Dispositivos aceptados, movidos, agregados y eliminados | Comparación entre borrador y versión corregida |
| Fallas normativas | Las que encuentra el ingeniero y el sistema no marcó |
| Horas | Corrección del borrador contra trabajo manual, registradas por el ingeniero |

Las metas numéricas se fijan con los ingenieros después de la fase 2, con datos reales.

## 9. Riesgos

| Riesgo | Respuesta |
|---|---|
| Planos con bloques explotados o capas sin orden | La fase 1 mide la calidad antes de construir la extracción |
| La licencia de ODA no permite un servidor | Convertidor reemplazable; se trabaja con DXF exportado desde AutoCAD |
| ezdxf no conserva alguna entidad especial | La prueba de arquitectura intacta lo detecta; alternativa: referencia externa |
| Los históricos usan una edición anterior | Enseñan estilo; el cumplimiento lo decide el motor de reglas |
| 15 pares son pocos | Se usan patrones simples y explicables, sin entrenar modelos |
