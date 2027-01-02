# Decisiones técnicas

Aprobadas con la fase 0 el 2026-12-29, salvo las de la fase 1, que esperan aprobación.

| # | Decisión | Razón |
|---|---|---|
| 1 | **Railway** con `web`, `worker`, `mcp`, `hermes`, Postgres y bucket privado | Decidido por el dueño. Separar servicios separa permisos |
| 2 | **Postgres en lugar de SQLite** | Varios servicios comparten datos; en Railway cada servicio monta un solo volumen propio |
| 3 | Cola de trabajos en Postgres, sin Redis | Volumen bajo y un componente menos |
| 4 | Archivos en bucket, identificados por SHA-256 | Los originales no se sobrescriben |
| 5 | **Las aprobaciones no están en el JSON** | Si estuvieran, quien escribe el JSON podría aprobar. Van en la base, ligadas al hash de la revisión |
| 6 | **Aprobar por la web con sesión personal**; reemplaza a la CLI | Nombre y fecha en una CLI los puede escribir el agente. Se pedirá la clave otra vez al aprobar |
| 7 | Un rol de base de datos por servicio | `mcp` y `worker` no tienen permiso para insertar aprobaciones |
| 8 | Dos permisos: aprobar proyectos y aprobar reglas | Una regla afecta a todos los proyectos |
| 9 | Todo dato lleva valor, estado y origen; sin valor es `revisar` | El esquema impide confirmar un dato vacío |
| 10 | Todo resultado aprobado cita sus reglas | El esquema rechaza un resultado aprobado sin reglas |
| 11 | JSON en metros con la transformación al archivo guardada por nivel | Admite varios niveles y láminas por archivo sin perder la ubicación original |
| 12 | Desde la fase 1 el esquema se genera desde los modelos de pydantic | Una sola definición; una prueba detecta diferencias |
| 13 | Cada bloque eléctrico lleva su id en XDATA | Permite reconocerlo en el archivo corregido. AutoCAD duplica el id al copiar: el segundo se trata como agregado |
| 14 | El plano se genera sobre una copia, agregando capas | Pedido original. La referencia externa queda como alternativa |
| 15 | Interfaz en React y TypeScript; API en FastAPI | El editor necesita arrastrar elementos; la API comparte el núcleo en Python |
| 16 | El fondo del visor es un SVG hecho en el servidor | El navegador no interpreta DXF y siempre se ve lo mismo |
| 17 | El orden lo lleva el `worker`; Hermes solo interviene en la etapa 5 | Principio 7 |
| 18 | Aprendizaje por propuestas versionadas y aprobadas | Mejora sin que el agente se modifique solo |
| 19 | Piloto solo monofásico 120/240 V, tres hilos | Solar, cargadores, generadores y trifásico se listan como `revisar` |

## Fase 1

| # | Decisión | Razón |
|---|---|---|
| 20 | Cada archivo se analiza en un proceso aparte, con límites y sin credenciales | Un archivo dañado o malicioso no afecta al resto |
| 21 | Los proyectos reservados no se analizan; el uso no se puede cambiar | Mirar su diagnóstico ya influiría en los ajustes |
| 22 | SQL directo con migraciones numeradas, sin ORM | Pocas tablas y consultas a la vista |
| 23 | La auditoría rechaza cambios y borrados desde la base | Un registro editable no sirve como prueba |
| 24 | Los reportes muestran el nombre de una referencia externa, no su carpeta | La carpeta puede llevar el nombre del cliente |
| 25 | Los roles de base de datos separados (7 y 8) se crean en la fase 2 | Llegan junto con las aprobaciones que protegen |
| 26 | El worker genera el dibujo por capas con ezdxf y la web lo pinta en un lienzo | Ver el plano sin AutoCAD y sin enviarlo a otro servicio |
| 27 | La interfaz usa un fondo oscuro para el plano, como el espacio modelo | Los colores de las capas se ven como en AutoCAD |
| 28 | Cada proyecto es de un equipo; lo ajeno responde igual que lo inexistente | Varios equipos comparten el sistema sin verse entre sí |
| 29 | Las cuentas nacen de enlaces de un solo uso que vencen en 7 días | Sin registro público y sin terminal |
| 30 | Nadie repone la clave de otra persona desde la web | Podría aprobar en su nombre a partir de la fase 2 |
| 31 | La aprobación de recintos guarda la huella de la revisión y la de lo aprobado en la etapa | Las etapas siguientes crean revisiones sin obligar a aprobar los recintos otra vez |
| 32 | Por ahora aprueba quien administra el equipo | El permiso separado llega con la aprobación de reglas, en la fase 4 |
| 33 | El `worker` entra a la base con su propio rol, sin acceso a cuentas ni aprobaciones | Abre archivos de terceros |
| 34 | Sin escala conocida no se reconoce nada: se pide una medida | Un valor supuesto daría áreas falsas |
| 35 | Repetir el diagnóstico conserva las correcciones; reconocer de nuevo las reemplaza y avisa | Nadie pierde trabajo sin saberlo |
| 36 | El mapeo de capas y bloques vive en `extract/base.yaml` y se puede reemplazar | Va dentro de la imagen; cada oficina puede tener el suyo |
| 37 | Un proyecto nuevo no admite plano eléctrico | Es lo que se va a producir; confundía |
| 38 | Los datos eléctricos se construyen antes que la biblioteca de patrones | Los patrones necesitan los pares reales; los datos no |
| 39 | Los datos eléctricos no tienen valores por defecto ni piden aprobación | Un valor supuesto pasaría por confirmado. Lo vacío queda en `revisar` |
| 40 | Al leer de nuevo un plano, sus equipos quedan sin ubicación | Los ids se repiten y un equipo podría quedar en otro cuarto |
| 41 | La norma es NFPA 70, edición 2020 | Oficializada en La Gaceta 126 del 10 de julio de 2024. Ver [norma.md](norma.md) |
| 42 | Lo vacío se calcula con valores habituales visibles, marcados como supuestos | Da un primer cuadro sin preguntar nada. Cambia el 39: el dato sigue vacío y el resultado nunca es firme |
| 43 | El cuadro inicial lleva siempre los circuitos mínimos del reglamento | Son obligatorios aunque el dueño no haya elegido equipos |
| 44 | El cuadro preliminar se calcula en `web` al abrirlo y no se guarda | Es inmediato y con los mismos datos da lo mismo. Desde la fase 5 se guarda en la revisión |
| 45 | Los valores de la norma viven en las reglas, no en el código | Se aprueban y cambian de edición sin tocar el motor |
| 46 | La propuesta sale de código determinista, no de un modelo de lenguaje | Con los mismos recintos da lo mismo y se puede probar. El agente corregirá por el mismo JSON en la fase 6 |
| 47 | Cada guardado rehace circuitos, longitudes, resultados y validaciones | Nunca hay un plano que contradiga su tabla |
| 48 | Los circuitos conservan su número cuando cambian los equipos | El ingeniero y el plano impreso hablan del mismo circuito |
| 49 | La instalación se aprueba aparte; cambiar un dato eléctrico la invalida, pero no la de recintos | Se aprueba lo que se dibuja |
| 50 | Al aprobar se guarda la diferencia con la última propuesta | Es la medida de acierto y la materia para aprender |
| 51 | El medidor no se propone | El plano arquitectónico no dice dónde está la calle |
| 52 | La arquitectura se copia en el archivo eléctrico, sin tocar sus entidades | Un solo archivo para entregar. Se puede cambiar a referencia externa |
| 53 | Las costumbres de oficina son reglas aparte, con norma "Criterio de diseño" | No se confunden con la norma y se cambian sin tocar el código |
| 54 | Se distingue casa de apartamento; los detectores de humo solo se proponen en apartamentos | Varias exigencias del proyecto real se deben a que son apartamentos |
| 55 | La acometida puede llevar otro material y aislamiento que los circuitos | Es común usar aluminio solo en la acometida |
| 56 | Las láminas son ventanas al mismo modelo, con capas ocultas | Nada se dibuja dos veces, así que no pueden contradecirse |
| 57 | Al aprobar los recintos la instalación se propone sola; con correcciones de por medio nunca se rehace completa | Un clic menos sin perder trabajo de nadie |
| 58 | Se aprende en `criterios`, con versiones por equipo de trabajo; una persona adopta cada cambio | Es visible, se mide y se deshace. Un modelo que cambia solo no |
| 59 | Nunca se aprende a quitar tomacorrientes ni a cambiar reglas o cálculos | Una costumbre repetida no la vuelve segura |
| 60 | Hermes entrega operaciones, no un proyecto; el `worker` las aplica | El código comprueba cada una y el resultado es una revisión sin aprobar |
| 61 | El MCP corre aparte, con un rol que solo lee revisiones y anota la propuesta | Aunque engañen al modelo, no puede aprobar |
| 62 | Hermes no tiene disco permanente y su configuración se repone en cada arranque | No acumula memoria ni conserva cambios propios |
| 63 | La clave se recupera con un enlace al correo confirmado de la cuenta, de un solo uso y una hora | Cada quien repone solo la suya; mantiene la decisión 30 |
| 64 | Para poner o cambiar el correo se pide la clave | Quien controla el correo puede cambiar la clave y aprobar |
| 65 | Si el usuario ya es un correo, la recuperación se envía ahí aunque no lo haya confirmado | La persona lo eligió como suyo; sin esto no recibía nada |
| 66 | «Crear cuenta» manda una solicitud que decide la persona propietaria | Un registro abierto dejaría entrar a cualquiera a un sistema con planos confidenciales |
| 67 | Los pedidos de un proyecto son una conversación: el modelo recibe los últimos 8 y qué pasó con cada uno | Una respuesta corta a su pregunta tiene que entenderse. La guarda nuestra base, no Hermes |
| 68 | El asistente supone lo razonable y lo dice, en lugar de preguntar | Todo cambio llega sin aprobar y se deshace con un clic |
| 69 | Si el plano no dibuja el televisor, va en la pared frente al sofá o a la cama | Antes iba en la pared más larga, que podía ser la del sofá |
| 70 | Los planos ya hechos se suben a una base de conocimiento por equipo, sin crear un proyecto por casa | Crear un proyecto por plano era trabajo sin provecho. Por dentro es un proyecto oculto, con los mismos permisos |
| 71 | Basta el plano eléctrico: los cuartos se reconocen en el mismo archivo | Suele traer la casa dibujada debajo. El arquitectónico aparte no agregaba nada |
| 72 | El programa propone sobre los cuartos del plano subido y compara. Así un plano ajeno enseña igual que una casa corregida aquí | Una sola manera de aprender, ya probada |
| 73 | Un símbolo se reconoce por el nombre del bloque o por la simbología. Si no, se le pregunta a una persona, una vez por equipo | Cada oficina tiene sus bloques. No se adivina |
| 74 | Lo que un plano no dibuja no cuenta como costumbre de no ponerlo | Puede estar en otra lámina |
| 75 | De los proyectos solo enseñan los entregados. Entregar cierra el proyecto; reabrir lo saca de la base | Una casa aprobada todavía puede cambiar en la obra |
| 76 | La escala no se confirma aparte: al aprobar los cuartos se muestra cuánto mide la casa y la clave confirma ambas cosas | Antes había que confirmar dos veces, y «1 unidad = 0,001 m» no dice nada a quien revisa |
| 77 | En pantalla se dice «cuarto», «medida» y «nueva casa»; en el código siguen `recinto`, `escala` y `proyecto` | Son las palabras de quien usa el programa |
| 78 | Un proyecto nuevo se crea soltando el plano. «Reservado» queda dentro de «Opciones» | Es lo que se hace casi siempre; reservar es para la evaluación |
| 79 | En teléfono el menú va abajo con nombres, y se oculta sobre los planos | Los íconos solos no se entendían y el plano necesita el espacio |
| 80 | El logo es una casa cuyas ventanas y puerta forman un tomacorriente. Está en `web/src/logo.svg` | Se reconoce hasta en 16 px |
| 81 | El nombre de cada planta sale del título escrito junto a ella, y las plantas se ordenan de abajo hacia arriba. Sin títulos se avisa y la persona las nombra | El tablero, el medidor y las salidas de afuera van en la más baja. Antes se ordenaban por cantidad de líneas y el tablero podía quedar arriba |
| 82 | Cada planta tiene sus circuitos de luces, uno por cada 60 m² (unas 15 salidas), y también los suyos de tomacorrientes y de baños | Es la costumbre de la oficina, según el dueño del proyecto: en una planta grande las luces no van en un solo circuito. Los 60 m² son un supuesto y están en una regla. Todos juntos llevan la misma carga que antes |
| 83 | Una planta alta de 60 m² o más lleva su propio tablero, alimentado desde el principal con 60 A como mínimo | Es costumbre de la oficina, según el dueño: el tablero principal queda más corto y los cables no viajan tanto. Los dos números son supuestos y están en una regla |
| 84 | Cada circuito sale del tablero de la planta donde tiene más salidas; no se elige a mano | Al mover, agregar o quitar un tablero, todo lo demás se acomoda solo |
| 85 | Una instalación ya guardada conserva sus circuitos de luces y baños cuando cambia un criterio. Los nuevos salen al proponer de nuevo | Si no, aparecerían circuitos vacíos que impiden aprobar |
| 86 | Si en la mayoría de las casas corregidas quitan el segundo tablero, el programa sugiere dejar uno solo | Así la costumbre real de la oficina corrige el supuesto |
| 87 | Cuántas luces lleva un circuito se aprende como las demás costumbres: 3 casas, 6 de cada 10 y una persona la adopta. Se redondea por planta | Reemplaza el supuesto de 60 m² sin tocar el mínimo de circuitos que pide el cálculo |
| 88 | En un plano ya hecho, los circuitos de luces salen del cuadro del tablero o de los rótulos junto a las luces. Si se contradicen, o si menos de la mitad de las luces tiene rótulo y no hay cuadro, no se cuenta nada | Es mejor no aprender que aprender un número mal leído |
| 89 | En la instalación se cambia cuántos circuitos de luces tiene cada planta con − y +, y se reparten por cuartos vecinos | Sin eso no había forma de corregirlo, ni de aprender de las casas entregadas |
| 90 | Cada respuesta dice qué versión de la página corresponde. Una pestaña abierta desde antes avisa y se recarga al cambiar de página | Una pestaña vieja intentó guardar en un formato que ya no existía y el cambio se perdió |
| 91 | La memoria de cálculo es un Word que se arma al descargarlo, solo con la instalación aprobada | El ingeniero la completa y la firma. Nunca queda una vieja guardada |
| 92 | Si las reglas de hoy dan otro número que el aprobado, la memoria no sale | Mostraría operaciones que no llegan a los valores del plano |
| 93 | El cortocircuito se calcula entre fases, con la resistencia en frío y sin la reactancia del cable | Da el valor más alto posible con esos datos |
| 94 | La selectividad queda siempre en `REVISAR`; solo se compara el tamaño de las protecciones | Depende de las curvas de la marca que se instale |
| 95 | La ubicación se guarda aparte del JSON del proyecto y el asistente no puede leerla | El modelo no recibe direcciones |
| 96 | Las calles se calcan sobre una captura que nunca sale del navegador. El programa no consulta mapas | Los planos son confidenciales y pedir un mapa revelaría dónde está la casa |
| 97 | Las coordenadas se pasan a CRTM05 sin el corrimiento entre WGS84 y el marco nacional | La diferencia es de centímetros y el punto se marca a mano |
| 98 | La lámina de ubicación va de última y es opcional | El reglamento solo la pide si los otros planos no traen esa información (art. 14) |
| 99 | Los datos del cajetín se guardan con la ubicación, no en el JSON del proyecto. El nombre de la obra se copia ahí | El asistente no debe ver nombres ni cédulas, y el worker sigue sin permiso para leer los datos del proyecto |
| 100 | El cajetín de un proyecto nuevo trae el profesional que el equipo guardó de último | Casi siempre es el mismo; se ve en el formulario antes de guardarlo |
| 101 | El tubo de la acometida es el menor donde caben sus conductores, con la misma regla de los circuitos | La compañía eléctrica puede pedir uno mayor: el plano lo dice |
| 102 | Una memoria de una revisión sin tubo guardado lo muestra en `REVISAR`, sin pedir otra aprobación | Un dato que antes no se calculaba no contradice lo aprobado |
| 103 | El tamaño del tablero, el supresor y los cables de telecomunicaciones son criterios de diseño con regla propia | No salen de la norma; el equipo los puede cambiar sin tocar el programa |
| 104 | Las láminas se numeran seguidas aunque cada planta venga en su archivo | El juego impreso es uno solo |
| 105 | La potencia de las luminarias sale en la simbología, pero no cambia la carga de los circuitos | La carga de luces se calcula por área, que es lo que pide la norma |
| 106 | La zanja va siempre, con el aviso de que aplica si la acometida va enterrada. Su tubo es PVC | El programa no sabe por dónde llega la acometida |
| 107 | Los apartamentos se deducen por las puertas; la persona solo corrige | Menos preguntas. Una casa con dos cocinas comunicadas sigue siendo una casa |
| 108 | Cada apartamento se resuelve como una vivienda aparte y los iguales se copian | Se usa lo ya probado en casas y los apartamentos típicos quedan idénticos |
| 109 | El panel de medidores es el tablero `PM`, y los demás se alimentan de él | El cálculo del conjunto y las longitudes usan las mismas reglas de siempre |
| 110 | La demanda conjunta usa 220.42, 220.53, 220.54 y 220.55, no el método opcional 220.84 | El opcional exige condiciones que muchos edificios de aquí no cumplen, como aire acondicionado o calefacción |
| 111 | Cada medidor lleva como mínimo una protección de 100 A | Es lo que trae el proyecto real que se tomó de ejemplo |
| 112 | Los tableros iguales salen en un solo cuadro, con la mayor longitud | Así lo hacen los planos reales, y es el caso más desfavorable |
| 113 | No se puede guardar un dispositivo de un apartamento en el circuito de otro: bloquea la aprobación | Es lo que pide 210.25 |
| 114 | El DWG se convierte a DXF con LibreDWG en WebAssembly, como programa aparte | Las oficinas trabajan en DWG. Es GPL-3.0: por eso corre en su propio proceso y no se mezcla con el código del programa |
| 115 | De un plano que no se lee completo se aprende lo que sí se entendió, y la página dice qué faltó | Descartarlo entero desperdicia planos buenos |
| 116 | Al subir la versión del lector, los planos ya subidos se vuelven a leer solos | Nadie tiene que volver a subirlos |
| 117 | Los muebles dibujados con líneas sueltas se reconocen por su forma y tamaño, y dan nombre a los cuartos «por revisar» | Muchos planos no traen nombres ni bloques; si lo de adentro se contradice, el cuarto queda sin nombre |
| 118 | Si la unidad declarada no cuadra, la escala sale de los muebles antes que de las puertas | Las esquinas redondeadas del marco de una lámina parecen puertas |
| 119 | Las rayas de conductores llevan el símbolo de tierra, también en las flechas al tablero | Así las dibuja la oficina |
| 120 | El plano generado sigue los patrones de los planos de la oficina: símbolos, letras de los apagadores, tubería hasta ellos y `TA/ 1` en la flecha | El usuario lo pidió; quien lo recibe ya sabe leerlo |
| 121 | Las rayas cuentan retornos y viajeros, y el tramo que no cabe en el tubo del circuito dice el suyo | Son conductores que de verdad van en el tubo |
| 122 | Un circuito llega al tablero por una sola salida | Así lo dibuja la oficina; las longitudes y la caída salen de esa ruta |
| 123 | Al leer un plano, la caja que encierra «TA/ 5» no es el tablero | Quedaba más cerca del nombre que el tablero de verdad |
| 124 | Los tableros de una casa se escriben TA, TB… en todo lo que se ve; por dentro siguen siendo T1, T2… | Así los llama la oficina. El id no cambia porque TA es el del apartamento A y hay revisiones guardadas |
| 125 | Sin puertas que confirmen la unidad del archivo, se prueban todas con el tamaño de los muebles | AutoCAD deja «pulgadas» puesto aunque se dibuje en metros |
| 126 | Un tramo que sigue un muro es muro aunque tenga muebles pegados, y un «paso» muy ancho sin otra punta enfrente no separa cuartos | Un fregadero abría la cocina y dos mesas de noche partían el dormitorio |
| 127 | Eliminar un proyecto lo oculta y se puede recuperar; uno entregado hay que reabrirlo antes | Las revisiones y la auditoría no admiten borrados, y un error no debe costar un proyecto |
| 128 | Cambiar un plano o reiniciar quita sus cuartos y la instalación, y conserva el cajetín, la ubicación y los datos eléctricos | Los cuartos salen del plano; lo demás es de la casa. La instalación es de toda la casa, así que se propone otra vez |
| 129 | Las luces y los tomacorrientes van en dos plantas separadas dentro del modelo, la segunda sobre una copia de la arquitectura (cambia la 56) | Encimados no se leen al abrir el archivo, y la oficina los dibuja uno al lado del otro. Los dos salen de la misma revisión, así que no se contradicen |
| 130 | No se usa el interruptor de 35 A: después del de 30 va el de 40 | No se consigue en Costa Rica, según la oficina |
| 131 | Lo que los planos de ejemplo ya definen se usa como valor, no como `REVISAR`: acometida a 40 m, principal 2P en caja NEMA 3R junto al medidor, 250 W por baño, calentador con 50 A | La oficina pidió menos pendientes. Lo supuesto se rotula como supuesto en el plano |
| 132 | Aires y motores llevan la mayor protección hasta 1,75 veces su corriente, mínimo 20 A | Así sale el 2P-20 de un minisplit de 12 000 BTU en sus planos. Una nota dice que manda la placa |
| 133 | Sin dato de la compañía se suponen 10 000 A de cortocircuito, dicho así en el plano y en la memoria | La memoria sale completa, y es lo que soportan los interruptores de vivienda más comunes |
| 134 | Lo que falta en el cajetín queda en blanco | Se llena a mano, como el profesional |
| 135 | Si no hay un cuarto que sea solo la cocina, vale el ambiente donde está su mueble | En las casas pequeñas la cocina está abierta a la sala |
| 136 | En el baño, el tomacorriente y una luz van en el lavamanos y nunca en la ducha. Si el plano no deja ver el lavamanos, van junto a la puerta y se avisa | Lo pidió la oficina |
| 137 | El lavamanos y la ducha se reconocen por su forma solo si hay un inodoro cerca | Sueltos se confunden con sillas y tapas de registro |
| 138 | Una casa lleva tres circuitos de cocina, dos generales, uno de exteriores, otro de baños si hay más de dos en una planta, y la secadora de 5000 W en 2P-30 A | Es el patrón de los planos de ejemplo. A un diseño ya guardado no se le agregan |
| 139 | Previstas para horno, dos aires y, si hay cochera, cargador: con cable, tubo y protección, sin carga. El equipo que se declara toma el lugar de su prevista | Así las dibuja la oficina. Al conectar el equipo se recalcula |
| 140 | Los exteriores no suman a la demanda | Su carga ya está en los 33 VA/m² |
| 141 | La acometida es de aluminio XHHW-2 si nadie dice otra cosa. Del interruptor del pedestal al tablero van cuatro hilos, con tierra de equipos | Es lo de los ejemplos. El neutro se une con la tierra solo en el pedestal |
| 142 | La demanda al 50 % sale solo para comparar | El cálculo del código da más. Usarla para escoger el principal lo dejaría corto. Lo decide un ingeniero |
| 143 | El pedestal se dibuja al pie de la planta si nadie ubicó el medidor | El programa no sabe dónde está la calle |
| 144 | Los circuitos de 240 V de una vivienda llevan GFCI, y el calentador de 50 A una tierra del 8 | Criterio de la oficina, más exigente que el mínimo |
| 145 | A cada apagador baja un neutro de previsión. Los que quedan juntos se vuelven uno doble o triple, y las letras dicen las teclas | Patrón de los ejemplos |
| 146 | Spots en la sala, colgante sobre la mesa, spot en la ducha, proyector en el alero de atrás y extractor en los baños sin pared a la calle. Alarma e intercomunicador solo se colocan a mano | En los ejemplos esos dos están en la simbología, pero no en la planta |
| 147 | Una lámina más con los detalles de obra y los puntos obligatorios, escritos de nuevo | No caben en la de detalles a una escala legible |
| 148 | En una planta abierta, los tomacorrientes de la encimera llevan GFCI aunque el cuarto se llame sala | Antes solo se marcaban si el cuarto era una cocina |
| 149 | De una casa dibujada varias veces en un archivo se diseña una sola copia, la que mejor se leyó. Se avisa, y con un botón se usan todas | Los planos traen la misma casa amueblada, acotada y modulada, y salía como si fuera una casa enorme |
| 150 | Son la misma si coincide el 90 % de sus cuartos. Entre 60 y 90 % solo se avisa | En los planos reales las copias dan 0,93 o más; otra versión de la casa, 0,72; dos pisos distintos, 0,28 |
| 151 | No son copias si sus títulos dicen plantas distintas, si están a menos de 3 m, o si hay gradas y nada dice cuál piso es | Pueden ser dos pisos iguales o casas vecinas |
| 152 | Cada pantalla tiene una sola acción principal. Lo ocasional y lo que borra va en «Más opciones», y lo opcional, plegado | Los usuarios veían la interfaz recargada, con muchos avisos y opciones sin orden |
| 153 | Los avisos de «Cuartos» e «Instalación» salen en una sola lista, «Por revisar»: primero en rojo lo que impide aprobar, una línea por aviso y lo repetido una vez | Antes estaban repartidos en tres lugares del panel |
| 154 | Los circuitos se agrupan por lo que alimentan, y la base de conocimiento se divide en «Por decidir», «Planos» y «Lo aprendido». En la lista de proyectos sale un solo aviso a la vez | Una lista de veinte renglones tapaba lo demás |
| 155 | Un espacio de hasta 3 m², sin nombre ni muebles, abierto a un solo ambiente y con dos puertas o más, es parte de ese ambiente, y lleva su propia luz | Es el vestíbulo por donde se entra a los dormitorios y al baño. Como cuarto sin nombre impedía aprobar. Uno más grande o más largo es un pasillo y lo nombra una persona |
| 156 | Una puerta se cierra hasta el muro que tenga a menos de 20 cm | El tramo entre la puerta y la esquina es muy corto para reconocerse como muro, y por ahí un cuarto se unía con el vecino |
| 157 | El asistente da una segunda mirada a los cuartos dentro de la lectura y corrige sin preguntar. Dice qué nombrar, unir o quitar; las formas y las medidas salen del código | Pedir permiso para cada corrección cambia un trabajo por otro. Una persona ya aprueba los cuartos después |
| 158 | Solo mira las plantas donde el programa no quedó seguro | Se envía y se paga solo lo que hace falta |
| 159 | El asistente ve las líneas del plano cerca de los cuartos y un número en cada uno, sin textos, nombres ni archivo | Los planos son confidenciales. Con el número basta para señalar |
| 160 | No toca lo escrito en el plano, no quita un cuarto con puertas o muebles y no aplica lo que él mismo marca como adivinanza. Si falla, quedan los cuartos del programa | Corrige sin que nadie lo vea: un error suyo no puede borrar lo que ya se sabía |
| 161 | El asistente repasa cada instalación recién propuesta y la corrige antes de mostrarla. Va por la cola de los pedidos, marcada como interna y fuera de la conversación | Las reglas no prevén todo lo que un electricista ve en el plano. Así quien aprueba recibe el trabajo corregido, y no otra lista de cosas por decidir |
| 162 | El repaso no se aplica si deja un aviso o un incumplimiento que la propuesta no tenía, si pasa de 5 minutos y medio o si una persona ya cambió algo | No puede dejar la instalación peor ni pisar el trabajo de nadie |
| 163 | Lo repasado cuenta como parte de la propuesta | Lo que se aprende son las correcciones de las personas, no las del asistente |
| 164 | El asistente mira cada plano de ejemplo al leerlo: nombra los cuartos sin nombre, reconoce los símbolos que faltan y anota costumbres de ubicación. Lo que ya vio no se pregunta | De un cuarto sin nombre no se aprende nada, y en los planos reales eran hasta 7 de cada 10. Lo que dice una persona sigue mandando |
| 165 | Las costumbres anotadas solo llegan al repaso de la instalación; no cambian los criterios del programa | Son frases, no medidas: sirven para decidir mirando el plano, y el repaso ya descarta lo que empeora |

## Verificado en documentación o código oficial

| Tema | Resultado |
|---|---|
| ezdxf 1.4.5 | `recover.readfile` repara DXF dañados; `addons.odafc` llama a ODA y en Linux usa Xvfb; existen `SVGBackend` y `xref.attach`. Comprobé que XDATA se conserva al guardar y releer DXF |
| MCP Python SDK 2.4.1 | El servidor se crea con `MCPServer` (`mcp.server`), con transporte `streamable-http` y `token_verifier` |
| Hermes Agent 1.1.2 | Conecta MCP por `url` y `headers`; `tools.include` limita por nombre. Fija `mcp==2.3.0` |
| Hermes: API | Exige `API_SERVER_KEY` y por defecto **incluye la terminal**: hay que quitarla de forma explícita |
| Hermes: herramientas | Ejecutado: con `platform_toolsets.api_server: [electricos]` y `tools.tool_search.enabled: "off"`, el modelo recibe solo las dos del MCP. Sin lo segundo aparecen `tool_search`, `tool_describe` y `tool_call` |
| Hermes: automejora | Se apaga con `auxiliary.background_review.enabled`, `curator.enabled`, `memory.memory_enabled` y `memory.user_profile_enabled` en `false`, y `creation_nudge_interval` en `0`. El conjunto `skills` incluye `skill_manage`, así que también se quita |
| Railway | Red privada con nombres `railway.internal`; buckets privados compatibles con S3, accesibles por la red pública con credenciales |

## Sin verificar

| Tema | Por qué | Cuándo hace falta |
|---|---|---|
| Valores de la norma contra el libro oficial | No es de acceso abierto | Antes de aprobar reglas |
| Licencia de ODA File Converter para uso en servidor | El sitio está bloqueado en este entorno | Solo si LibreDWG no alcanza |
| Que XDATA sobreviva la edición en AutoCAD y la vuelta desde DWG | Requiere un archivo guardado por AutoCAD | Al recibir el primer plano final en DWG |
| Un cambio hecho por el modelo real | El primer pedido leyó bien la casa y contestó, pero no cambió nada | Con el próximo pedido desde la web |
