---
title: "Backlog: fallos, huecos y mejoras del toolkit"
description: "Las cosas que hoy fallan o faltan en gramps-web-toolkit, cada una con el caso que la motiva y como comprobarla. Es una lista de trabajo, no una promesa de fechas."
---

# Backlog

Ciento setenta y dos entradas sobre fallos, huecos y mejoras del toolkit, compilados el 27, el 28, el 29 y el 31 de diciembre de 2026 a partir de lo que
reportaron el coordinador, el escritor de Gramps y los lectores esa tarde. Incluye la tanda de Villazul. Cada uno lleva el caso que lo motiva, como comprobarlo y
un coste estimado (S, M, L). No es una promesa de fechas: es la lista de la que sale el trabajo, en el orden
que decida quien lo lleva.

Origen de cada bloque: las tandas del coordinador y del escritor de Gramps (17), veinte de una revision propia del
codigo y de lo que salio mal esa tarde, y las de los lectores de Marvera (10), FamilySearch (11), Almarzo (10)
y Lumbre/Quirell (7) y Villazul (5, sin la que ya estaba en la lista). Las de Claude son las de la revision
propia, marcadas aqui como tales.

El bloque eslavo (entradas 120 a 127) sale de la pregunta de si el toolkit vale para genealogia eslava. Lo que ya
funciona hoy va dicho en cada entrada, para no volver a comprobarlo.

La ultima tanda es la ronda de friccion de la noche de los cinco lectores (entradas 107 a 119), ya deduplicada
contra lo anterior: lo que repetia una entrada vieja se dice en la entrada nueva como pariente y no suma otra.

La ultima tanda, entradas 141 a 145, son las fricciones de lectura de la noche del 29 al 30 de diciembre, tambien
deduplicadas: el indice de matrimonios que da asiento y no folio, el indice encuadernado fuera de orden, el OCR por
imagen como criba y no prueba, la lectura que no vuelve al recorte, y el tramo real de un libro que no es el del
catalogo. Las entradas 146 a 150 son las del visor de FamilySearch de esa misma noche: el
parametro `&i=` que no salta, el Image Index que acumula filas, el full-text que no sirve de barrido, la rejilla que
no da arks y el corte de 115 s. Las 151 a 153 son las de AD41 por IIIF: la doble pagina con el pliegue en medio
del texto, las hojas sueltas pegadas que parecen actas, y la numeracion de vistas que no sigue las fechas. Las 154 a 157 salen de la primera pasada real de `gwt-leads` sobre el arbol (849 puntas abribles): la serie
elegida por parroquia y no por anos, la generacion vacia en las colaterales, la columna `url` sin enlaces y la cita
del acta propia que no viaja a la ficha.

La ultima tanda, entradas 158 a 170, es la ronda de friccion de la noche del 30 al 31 de diciembre, con
cuatro carriles leyendo a la vez (FamilySearch, Benezmar, AD41 y Rougnac) y ya deduplicada contra lo anterior: lo
que repite una entrada vieja se dice en la entrada nueva como pariente y no suma otra. La 170 no es del toolkit,
es de la CLI del agente que usan los carriles, y se anota aqui para no perderla. La 171 es del escritor de Gramps
y salio la manana del 31, al quedarse 42 eventos sin dueno que no hay forma de adoptar (ya resuelto con
`adopt_event`). La 172 es del mismo escritor y de la misma manana: una nota sin Gramps ID no se puede borrar
despues.

Tres entradas que estaban en la lista ya estan cerradas o en curso y no figuran: `missing-acts` ya dice cuantos
enlaces excluye y por que, un enlace oculto por privacidad ya no se llama "padres ambiguos" (#838), y el abanico
ya no pinta "vivo" a difuntos del XVII-XVIII (en revision).

## 1. La ayuda de `missing-acts` no dice que `--root` es un handle ni que `--max-generation` tope en 12

**Que pasa.** `gwt report missing-acts --help` no lo dice; se descubre cuando la raiz pasada como `gramps_id` falla o da cero. La guia (`docs/report.md`) ya lo explica desde #838, pero quien lee `--help` no la ve.

**Como comprobarlo.** `gwt report missing-acts DUMP --help` y comparar con la guia.

**Coste.** S

**Cerrada** (#869): `--help` dice que `--root` es un id de Gramps o un handle y el rango de `--max-generation`.

## 2. El tope de 12 generaciones deja fuera las generaciones 13 a 15

**Que pasa.** El abanico se entrega con 15 anillos y hay puntas vivas en las generaciones 13 y 14; `missing-acts` y los demas informes se paran en 12, asi que esas personas no aparecen en ninguna lista de actas que faltan.

**Como comprobarlo.** Un arbol con antepasados en la generacion 13: `missing-acts` con `--max-generation 12` los omite y con 15 responde `max-generation must be between 0 and 12`.

**Coste.** M

**Cerrada** (#869): el tope de los informes de antepasados sube a 15; el defecto sigue en 12.

## 3. `dup-acts` agrupa solo por fecha: dos parroquias distintas caen en la misma fila

**Que pasa.** Zorvalo DEMO-5MI57/R2 y Villazul DEMO-4E259/2 comparten un 1750 y salen como duplicado. Un falso positivo hace revisar dos veces lo que no es lo mismo.

**Como comprobarlo.** `gwt-books dup-acts` con esas dos filas: misma fila, parroquias distintas.

**Coste.** S

**Cerrada** (#872): `dup-acts` agrupa por la parroquia del catálogo, así que una fecha en dos parroquias ya no es una copia.

## 4. Falta el cotejo "ya esta leida": persona, tipo de acta y parroquia contra las citas del arbol

**Que pasa.** Hoy se hace a mano sobre 848 filas (74 ya leidas, 28 posibles). Es la pregunta que decide si se abre el libro o no.

**Como comprobarlo.** No hay comando: se responde con `gwt report missing-acts` y una busqueda manual en el volcado.

**Coste.** M

**Cerrada** (#869): `gwt report read-check DUMP --rows FILAS.tsv`.

## 5. `book-queue --ready` da fila por libro e imagen, no ficha por persona

**Que pasa.** Sirve para planificar folios, no para repartir trabajo: falta persona, acta, parroquia, anos y coleccion en una linea por persona.

**Como comprobarlo.** `gwt-book-queue --ready` con la salida de `missing-acts`.

**Coste.** S

**Cerrada** (#927): `gwt-book-queue --ready --por-persona` da una linea por persona.

## 6. El rango declarado de un libro no queda marcado como fiable o no fiable

**Que pasa.** Cuando un hito contradice la hoja del catalogo, hoy se avisa por stderr; el libro no queda marcado, asi que el siguiente lector se fia otra vez del rango.

**Como comprobarlo.** Un libro con lecturas fuera del rango declarado: `catalogue.tsv` lo anota, la fila del libro no cambia.

**Coste.** S

**Cerrada** (#874): la fila del folio dice `fiable` (`si` o `no`), no solo el aviso por stderr.

## 7. `--log` es global, va antes del subcomando, y la ayuda del subcomando no lo dice

**Que pasa.** Quien escribe `gwt-books next --log ...` recibe un error que no explica donde va el flag.

**Como comprobarlo.** `gwt-books next --log x` frente a `gwt-books --log x next`.

**Coste.** S

**Cerrada** (#871): `--log` vale antes o despues del subcomando en `gwt-books` y `gwt-film`, y cada ayuda lo dice.

## 8. Falta una tabla de puntas con estados que cruce abanico y volcado

**Que pasa.** Hoy las cifras del abanico y las del escritor discreparon (495 frente a 508) porque nadie cruzaba casilla, persona y si tiene padres. El cruce de nombres entre la tabla de estados y las casillas, hecho a mano esta noche, cazo dos filas con el Sosa mal puesto (734-735, y 512-515 que era 514-515): dos fallos reales en una noche.

**Como comprobarlo.** Comparar el TSV del abanico con el volcado a mano.

**Coste.** M

**Cerrada** (rama `fix/fan-lote-2`): `gwt-fan --tips` cruza las puntas del abanico con el volcado y con `--states`.

## 9. El abanico y el volcado no llevan marca de version cotejable

**Que pasa.** El abanico deberia llevar la fecha del volcado con el que se genero y avisar cuando no coinciden; si no, se comparan dos arboles distintos sin saberlo.

**Como comprobarlo.** Generar el abanico y mirar la cabecera: no hay fecha del volcado.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): el abanico y sus tablas llevan la fecha y la marca del volcado, y `--against` avisa cuando no coinciden.

## 10. La captura de un SVG se recorta con ventana fija

**Que pasa.** El abanico de 15 anillos que se entrego cortado no era el SVG: era la captura con ventana fija (3967x5155 recortado a 3700x3900).

**Como comprobarlo.** Rasterizar un SVG con `viewBox` mayor que la ventana usada.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): `gwt-fan --png` rechaza un PNG recortado o reducido respecto del SVG.

## 11. Falta un volcado compartido con edad

**Que pasa.** Cada lector paga su propio volcado (58 peticiones, 44 s) y dos lectores pueden estar mirando arboles de horas distintas.

**Como comprobarlo.** Dos herramientas seguidas: cada una pide su volcado.

**Coste.** M

**Cerrada** (#878): `gwt-check dump --max-age` comparte un volcado completo y dice su edad.

## 12. Falta la cobertura y el ruido de una busqueda por palabras

**Que pasa.** Un negativo no dice cuantas imagenes se miraron, y buscar un apellido devuelve el del cura. Con `cobertura` (cuantas imagenes del grupo aparecen en la respuesta guardada) y `ruido` (palabras en casi todas) un negativo pasa a tener alcance.

**Como comprobarlo.** Una respuesta de `gwt-fulltext` guardada: no hay comando que diga cuantas imagenes del grupo faltan.

**Coste.** S

**Cerrada** (#878): `gwt-fulltext cobertura` da las imagenes cubiertas y las palabras de ruido.

## 13. Falta un mapa versionado de que indices existen por parroquia y periodo

**Que pasa.** Se busca un indice que no existe, o se barre cuando habia indice. El mapa deberia vivir en el repo, por parroquia y periodo.

**Como comprobarlo.** No hay fichero ni comando que lo diga.

**Coste.** M

**Cerrada** (#938): por ahora el mapa se queda fuera del repo (`gwt-books indices --map` o `$GWT_INDICES`), con formato documentado y validado. Es un valor por defecto conservador y reversible, no una decisión de Marco: si quiere el mapa de parroquias reales en el repo, se cambia.

## 14. Falta el localizador de los indices de matrimonio por letra del nombre de pila

**Que pasa.** Los indices de matrimonios son libros aparte ordenados por nombre de pila del novio y dan folio directo: saber en que bloque de imagenes cae la letra convierte un barrido de 244 imagenes en abrir una.

**Como comprobarlo.** Hoy se resuelve mirando el libro a mano.

**Coste.** M

**Cerrada** (#878): `gwt-books letter` registra donde empieza cada letra y devuelve el bloque.

## 15. Falta avisar cuando la fecha de apertura y la del cuerpo del acta no son la misma

**Que pasa.** El indice puede decir un mes y el acta otro (Marvera 1735: indice diciembre, acta noviembre). Se guardo bien porque el escritor razono; con prisa se guarda mal.

**Como comprobarlo.** Una tarjeta con las dos fechas: nada lo comprueba.

**Coste.** S

**Cerrada** (#878): la tarjeta admite `opening_date` y `gwt-acts` avisa si difiere de `date_iso`.

## 16. La foliacion de tinta no es regular y nada lo comprueba cuando el lector la mide

**Que pasa.** Unos 4 folios por imagen al principio y unos 2,8 despues; con el folio equivocado se da por no hallado (folio 139 de 1708-1724).

**Como comprobarlo.** Abrir por folio de indice sin medir la foliacion.

**Coste.** M

**Cerrada** (#878): `gwt-film` mide folios por imagen, avisa y extrapola con ese ritmo.

## 17. Falta el aviso "esta vista la leyo otro esta semana"

**Que pasa.** El log ya se fusiona y el relevo lleva la ultima vista; falta el aviso en el momento de abrir, con carril y fecha.

**Como comprobarlo.** Abrir una vista que otro lector leyo: nada avisa.

**Coste.** S

**Cerrada** (#878): `gwt-ledger seen` avisa con carril y fecha antes de abrir la vista.

## 18. Falta el relevo de una pagina por libro

**Que pasa.** El relevo se cuenta por mensaje y se pierde: falta una pagina por libro con ultima vista, tramos que faltan, huecos declarados, contradicciones de fecha y que se buscaba.

**Como comprobarlo.** No hay comando que lo imprima.

**Coste.** M

**Cerrada** (#878): `gwt-books relevo` imprime la pagina del libro.

## 19. Con Python 3.10 las herramientas fallan sin decir como ejecutarlas

**Que pasa.** Un agente entero se quedo sin toolkit: el paquete pide 3.11 y en 3.10 la salida es un `ModuleNotFoundError` de `tomllib` sin pista.

**Como comprobarlo.** `python3.10 report/gwt-report --help`.

**Coste.** M

**Cerrada** (#871): en 3.10 el mensaje dice que hace falta 3.11 y como ejecutar.

## 20. La ruta `iiif` de `gwt-fetch` falla entera en las unidades E-depot 259 de AD41

**Que pasa.** Esas unidades no tienen `info.json` (404) y la ruta se para con un 404 sin contexto. Deberia decir que ese servidor no tiene endpoint IIIF de imagen, o ir por la imagen directa con el Referer del visor.

**Como comprobarlo.** `gwt-fetch iiif` sobre una unidad 259 de AD41.

**Coste.** S

**Cerrada** (#927): un `info.json` que da 404 ya dice que ese servidor no tiene endpoint IIIF y por donde ir.

## 21. `gwt-fan` pierde el modificador y la calidad de la fecha

**Que pasa.** "hacia 1685/1740" sale como "1685-1740" y estado consta; "antes de 21/10/1721" sale como "1721". Convierte estimaciones y techos en fechas documentadas, que es justo lo que el arbol no puede decir.

**Como comprobarlo.** Un evento con fecha `About` o `Before`: `gwt-fan --table` y mirar la columna de anos y el estado.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): los años llevan su modificador y su calidad, y el estado es `estimado`.

## 22. `gwt-fan --table` no respeta `--private`

**Que pasa.** La tabla deja en blanco nombres que el SVG si muestra: `table()` usa `unlocked()` y no `LOOK['private']`. Veinte filas afectadas en el abanico entregado.

**Como comprobarlo.** `gwt-fan --private --table x.tsv` y comparar la tabla con el SVG.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): `--table` sigue `--private`.

## 23. `gwt-fan --states` avisa linea a linea y no da resumen

**Que pasa.** Con un TSV de estados, el aviso de cada punta que no se pinta sale suelto por stderr; falta un resumen final: pintadas N, no pintadas M, motivo y Sosa de cada una.

**Como comprobarlo.** `gwt-fan --states` con un Sosa que no es punta.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): `--states` termina con un resumen: pintadas, no pintadas y el motivo de cada Sosa.

## 24. `gwt-fan --table` mete "repetido=N" en la columna del estado

**Que pasa.** El estado (consta, vivo, sin defuncion) se pierde cuando la persona es un repetido, porque las dos cosas van en la misma columna.

**Como comprobarlo.** `gwt-fan --table` con un antepasado repetido: la columna de estado dice `repetido=N`.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): el repetido va en su propia columna y el estado se conserva.

## 25. No hay volcado parcial: cada comprobacion exige el dump entero

**Que pasa.** El volcado son 29,7 MB y llena `/workspace`; hace falta algo como `gwt-check dump --only IDS` o `--since` para trabajar con una parte.

**Como comprobarlo.** `gwt-check dump` y medir el fichero.

**Coste.** M

**Cerrada** (rama `fix/fan-lote-2`): `gwt-check dump --only`/`--since` escribe un volcado parcial.

## 26. Faltan acciones en bloque sobre etiquetas

**Que pasa.** El arbol llego a 1.331 etiquetas, casi todas marcas de tanda: falta una herramienta de etiquetas con `merge` y `delete --from FILE --trace OUT`, para fusionar o borrar en bloque dejando traza.

**Como comprobarlo.** No hay comando de etiquetas en bloque.

**Coste.** M

**Cerrada** (#871): `gwt-check tags merge|delete --from FILE --trace OUT` escribe la lista para `gwt-apply` (nueva op `delete_tag`, sin probar contra un servidor real).

## 27. Auditoria de fechas: faltan las dos acciones sobre eventos sin cita

**Que pasa.** Hoy se hizo con scripts propios sobre 40+134 eventos: listar los eventos con fecha y sin cita, y marcarlos en bloque como estimados con nota de origen (una auditoria y un marcado en bloque (`audit` y `mark-estimated`)).

**Como comprobarlo.** No hay comando que liste ni que marque en bloque.

**Coste.** M

**Cerrada** (#871): `gwt-check uncited DUMP [--mark-estimated OUT --note TEXTO]`.

## 28. Anadir una referencia IIIF con region a una cita existente exige un script

**Que pasa.** Con la cita y la fuente ya creadas, meter la referencia IIIF con su region obliga a tocar el texto a mano; falta una accion que lo haga sin tocar el resto.

**Como comprobarlo.** Una cita existente: no hay accion que le anada la referencia.

**Coste.** S

**Cerrada** (#880): ya lo hacia `set_attribute` sobre la cita (no toca pagina ni fuente); documentado en `apply.md`, con test.

## 29. El toolkit no les llega instalado a los lectores, ni se les dice que existe

**Que pasa.** Un lector rehizo `gwt-film` y `gwt-fulltext` a mano con teselas e ImageMagick porque no estaba en el PATH ni era importable. El fallo no es de codigo: es de reparto.

**Como comprobarlo.** En la sesion de un lector: `gwt-film --help` no existe.

**Coste.** M

**Cerrada** (#938): pagina de instalacion para lectores; `gwt-brief` dice si hay version nueva (`--fetch` pregunta al remoto). El arranque de cada sesion queda como esta: no se toca nada fuera de este repo.

## 30. `gwt-fulltext url` deberia negarse a imprimir direcciones con `q.groupName`

**Que pasa.** Es la forma que no filtra: "Cazuela" 38, "Bermejo Cazuela" 471, sin grupo 113.634. La forma buena es `c.collectionId=on` con `f.collectionId=`.

**Como comprobarlo.** Una busqueda con `q.groupName` frente a la misma con los `collectionId`.

**Coste.** S

**Cerrada** (#875): `gwt-fulltext url` exige `--collection` y nunca escribe `q.groupName`.

## 31. `gwt-fulltext` no controla el ritmo y un 429 se lee como "no hay resultados"

**Que pasa.** A las seis llamadas seguidas el servicio contesta "Something Went Wrong"; la doc pide unos 25 s entre llamadas y el ayudante ni duerme ni avisa.

**Como comprobarlo.** Seis llamadas seguidas con el ayudante actual.

**Coste.** S

**Cerrada** (#875): `sweep-js` espera 25 s entre paginas y consultas y para con aviso ante 429 o una respuesta que no es JSON. Las direcciones de `url` se abren a mano: su ritmo lo pone quien las abre (documentado).

## 32. Falta documentar el limite de zoom del visor de FamilySearch

**Que pasa.** En deepzoom el nivel 12 es el mas profundo y el 14 da teselas rotas; hay que documentarlo en `familysearch-viewer.md` y guardarlo como limite de legibilidad.

**Como comprobarlo.** Pedir el nivel 14 de una tesela.

**Coste.** S

**Cerrada** (#875): limite documentado en `familysearch-viewer.md`.

## 33. `gwt-act-packet` no tiene campo explicito de "no legible" o "parcial" por nombre

**Que pasa.** Hoy el apellido queda en prosa y una conjetura OCR puede confundirse con una lectura.

**Como comprobarlo.** Una tarjeta con un nombre ilegible: no hay campo donde decirlo.

**Coste.** S

**Cerrada** (#869): columnas opcionales `given_state` y `surname_state`.

## 34. Falta un chequeo de homonimos de solo lectura antes de reportar

**Que pasa.** Listar los homonimos del arbol con sus anclas antes de dar por identificada a una persona.

**Como comprobarlo.** Un nombre repetido en el arbol: nada lo lista antes del parte.

**Coste.** S

**Cerrada** (#869): `gwt-consulta --homonimos`.

## 35. `gwt-ledger` existe para repartir libros y nadie se lo paso

**Que pasa.** Cada lector llevo su registro a mano. Falta que el reparto empiece por el ledger y que el parte lo actualice.

**Como comprobarlo.** Repartir dos lectores: cada uno lleva su fichero.

**Coste.** S

**Cerrada** (#878): `gwt-ledger reparto` reparte desde el ledger y da el `mark` de cada parte.

## 36. La restriccion de un film se descubre al abrirlo

**Que pasa.** Un film cerrado (004443851) se descubre al pedirlo; una fila de `gwt-access` lo diria antes de abrir.

**Como comprobarlo.** Abrir un film restringido sin consultar `gwt-access`.

**Coste.** S

**Cerrada** (#875): `gwt-fsrestrict --film N` antes de abrir. Solo sabe lo que alguien haya apuntado.

## 37. Un negativo necesita su cautela impresa

**Que pasa.** La doc avisa de que una pagina con mal escaneo no esta en el indice; el resultado vacio deberia repetir siempre esa cautela, no solo la guia.

**Como comprobarlo.** Un negativo del buscador: la salida no lleva la cautela.

**Coste.** S

**Cerrada** (#869): `gwt-fulltext scan`, `phrase`, `transcript` e `ingest` imprimen la cautela en cada resultado vacio.

## 38. Los recortes de evidencia se montan a mano

**Que pasa.** `gwt-act-packet --root evidence/` los resuelve, pero no estaba a mano de quien los necesitaba: falta que el lector lo sepa (ver el primer punto, reparto).

**Como comprobarlo.** Montar un paquete con recortes: se hace a mano.

**Coste.** S

**Cerrada** (#880): `gwt-act-packet` citado en la guia rapida de agentes.

## 39. `gwt-fan` no estampa la fecha del volcado cuando el JSON no la trae

**Que pasa.** El abanico de una noche dice "Volcado: sin fecha"; deberia usar la fecha del fichero o exigir `--dumped-at`, para que dos abanicos se puedan cotejar.

**Como comprobarlo.** Un dump sin `dumped_at`: el abanico no lleva fecha.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): sin fecha en el volcado se usa la del fichero, o `--dumped-at`.

## 40. Falta una herramienta de mosaico por region

**Que pasa.** Cuatro intentos fallidos en una tarde por montar a mano el mosaico de una region: falta una orden de mosaico que, dada un `<ark>` y una `--region x,y,w,h`, lea `image.xml` y calcule el nivel y las columnas sola, escribiendo un PNG.

**Como comprobarlo.** Pedir una region de un tomo: se compone a mano.

**Coste.** M

**Cerrada** (#875): `gwt-fetch mosaic` calcula nivel y teselas y monta el PNG con teselas guardadas. La herramienta no descarga teselas de FamilySearch; la descarga desde un `<ark>` la decide Marco.

## 41. El nivel de zoom nativo no se deduce de `image.xml`

**Que pasa.** El nivel 12 era el nativo y el 13 no existe; hoy se adivina. Deberia salir del propio `image.xml`, que ya lo dice.

**Como comprobarlo.** Comparar el nivel que se usa a mano con el que declara `image.xml`.

**Coste.** S

**Cerrada** (#875): `gwt-fetch mosaic` deduce el nivel nativo de `image.xml`.

## 42. El ark de la vista no es el de la portada del tomo y no hay forma documentada de obtenerlo

**Que pasa.** Se montaron teselas con el ark equivocado y salio la pagina equivocada. Falta un ayudante que devuelva el ark de la vista en pantalla y avise cuando no coincide con el de la URL.

**Como comprobarlo.** Abrir una vista y comparar el ark de la URL con el de la imagen.

**Coste.** M

**Abierta**: falta saber como expone el visor de FamilySearch el ark de la vista en pantalla; hace falta una sesion en el visor.

## 43. `docs/familysearch-viewer.md` dice que las teselas piden `Bearer` y hoy cargan sin token

**Que pasa.** La nota esta desfasada o es de otro host: hay que verificarla y corregirla, porque manda a montar cabeceras que no hacen falta.

**Como comprobarlo.** Cargar 24 teselas sin token.

**Coste.** S

**Cerrada** (#875): la doc recoge ambas observaciones y ya no manda montar la cabecera de antemano. No verificado aqui contra el sitio.

## 44. Falta el recorte entregable cuando el acta no cabe en pantalla

**Que pasa.** Se unieron dos capturas y se busco el desfase por diferencia de pixeles a mano: falta una orden de recorte que una dos capturas (`--shots a b --offset N`, o deteccion automatica) y ponga el ark en el nombre del fichero.

**Como comprobarlo.** Un acta a caballo de dos capturas: se une a mano.

**Coste.** M

**Cerrada** (#875): `gwt-fetch stitch a b --ark ARK [--offset N]`.

## 45. `gwt-viewmap` mapea vista a ano, pero faltan vista a folio y folio a vista

**Que pasa.** Hubo que medir el mapa de foliacion del tomo a mano.

**Como comprobarlo.** Pedir el folio de una vista: no hay comando.

**Coste.** M

**Cerrada** (#873): `gwt-viewmap folio-alta`, `folio` y `vista`.

## 46. Nada liga un indice con el tomo que describe

**Que pasa.** El indice Matrimonios 1708-1724 (DGS 168885501) describe en realidad el tomo 1703-1726 (DGS 161675801); por eso se declaro un negativo en el tomo equivocado. Falta una linea "indice X describe tomo Y" en la hoja del libro.

**Como comprobarlo.** Abrir el indice y el tomo: nada los relaciona.

**Coste.** S

**Cerrada** (#927): la columna `describes` de la hoja de libros liga el indice con su tomo; `--ready` y `relevo` lo dicen.

## 47. La hoja del libro no tiene campo para los tramos que la coleccion no tiene

**Que pasa.** Santa Maria de Gracia no tiene matrimonios 1726-1735 ni indices de bautismos 1709-1830, y no hay donde apuntarlo.

**Como comprobarlo.** Mirar la hoja de un libro con tramos ausentes.

**Coste.** S

**Cerrada** (#881): la hoja del catálogo admite la columna `gaps` con los tramos que la colección no tiene, y el relevo los nombra.

## 48. No esta escrita la ruta de entrada al visor que funciona cuando la otra falla

**Que pasa.** `/ark:/61903/3:1:<grupo>?i=N` y leer los `a[href*="image/index"]` de la pagina de grupo funcionan cuando la ruta normal no; hay que documentarlo como metodo.

**Como comprobarlo.** Entrar por la ruta normal en un tomo que la rechaza.

**Coste.** S

**Cerrada** (#877): documentado en `familysearch-viewer.md`. No verificado aqui contra el sitio.

## 49. El "Image Index" automatico se cuela como dato si uno se fia

**Que pasa.** Transcribio "Franco" donde el acta dice Sarrias, y 1827 donde dice 1837. La doc tiene que decirlo explicitamente.

**Como comprobarlo.** Comparar el indice automatico con el acta.

**Coste.** S

**Cerrada** (#877): dicho explicitamente en `familysearch-viewer.md`.

## 50. No hay donde apuntar un entregable prometido con su estado

**Que pasa.** Un recorte prometido estuvo pendiente desde las 18:21 sin sitio donde constara.

**Como comprobarlo.** Prometer un recorte: se apunta en un mensaje y se pierde.

**Coste.** S

**Cerrada** (#927): un entregable prometido es una tarea `followup` con `--source deliverable` en `gwt-queue` (documentado).

## 51. Falta un modulo AD41 equivalente a `gwt-ad37`

**Que pasa.** Construccion de la URL IIIF, las dos cajas de la doble pagina y la resolucion maxima de cada cote se montaron a mano para DEMO-209/3 y DEMO-209/4.

**Como comprobarlo.** Pedir las dos cajas de una doble pagina de AD41: no hay comando.

**Coste.** M

**Cerrada** (#871): `gwt-ad41 halves` da las dos cajas; `url` y `view` ya daban la direccion y la resolucion de cada vista.

## 52. Falta convertir una caja de pantalla en region IIIF

**Que pasa.** Se calibro el factor vertical a ojo y las cuatro primeras cosechas salieron descolocadas.

**Como comprobarlo.** Medir una caja en pantalla y pedirla al servidor.

**Coste.** M

**Cerrada** (#928): `gwt-ad41 caja` convierte la caja de pantalla en la region `x,y,w,h`, con una escala por eje y aviso si no coinciden.

## 53. El registro de libros no guarda la direccion de las vistas por cote

**Que pasa.** DEMO-209/3 y DEMO-209/4 van descendentes y DEMO-209/2 ascendente, y eso no se guarda en ningun sitio.

**Como comprobarlo.** Mirar el registro de un libro leido en dos cotes.

**Coste.** S

**Cerrada** (#878): `gwt-books direction` guarda el sentido por libro y la navegacion lo sigue.

## 54. No se detectan vistas duplicadas ni vistas que no existen

**Que pasa.** v0099 y v0100 son la misma imagen; v0159 da 404. `dup-acts` cubre actas, no vistas.

**Como comprobarlo.** Un libro con vistas repetidas: nada avisa.

**Coste.** S

**Cerrada** (#927): `images-save` anota las vistas que dan 404 y `images-check` ya señalaba las copias.

## 55. Falta un tope de densidad de pixeles antes de aceptar un nombre o una edad

**Que pasa.** El error "Jeanne/Renee Aubert" salio de leer a resolucion de pagina.

**Como comprobarlo.** Leer un nombre a resolucion de pagina y compararlo con el original.

**Coste.** S

**Cerrada** (#938): umbral con `--min-line-px` o `$GWT_MIN_LINE_PX`, con aviso si hay `line_px` sin umbral. Apagado por defecto: ninguna otra herramienta tiene un valor que copiar, y es un valor por defecto reversible, no una decisión de Marco.

## 56. Las listas anuales del cura no se tratan como fuente de pistas

**Que pasa.** Solo ahi se vio el hogar Zorvalo x Almarzo. Deberian indexarse aparte, marcadas como pista y nunca como prueba.

**Como comprobarlo.** Una lista anual: se lee a ojo y no queda registrada como pista.

**Coste.** M

**Cerrada** (#871): `gwt-clues add --kind annual-list`, siempre pista, nunca hecho.

## 57. No se registra la resolucion maxima que sirve cada visor

**Que pasa.** DEMO-209/1 solo sirve unos 600 px; pedir 1500 devuelve "This url return nothing". Ojo: el servicio sí sirve nativo por región (`x,y,w,h/full/0`), así que la conclusión de "no pasa de X px" hay que comprobarla con una petición de región bien formada antes de darla por buena.

**Como comprobarlo.** Pedir 1500 px a una unidad que no los tiene.

**Coste.** S

**Cerrada** (#877): `gwt-access set --max-px N`, y la doc pide probar una region antes de anotar el limite.

## 58. `gwt-act-packet` pide un TSV con formato distinto al del barrido del lector

**Que pasa.** Falta un conversor del barrido al TSV del paquete.

**Como comprobarlo.** Pasar un barrido a `gwt-act-packet`: se reescribe a mano.

**Coste.** S

**Abierta** (#869): el repo no define ninguna salida de "barrido del lector" con persona, fecha, imagen, recorte y dos lecturas. Pendiente: hace falta el TSV real que usan los lectores (cabecera y filas, con los datos cambiados) para escribir el conversor; un formato inventado daria una compatibilidad falsa.

## 59. Falta un estado de vista "ilegible por tinta"

**Que pasa.** Hoy se lleva en texto libre y se pierde: no es lo mismo que "leida y negativa".

**Como comprobarlo.** Una vista ilegible: el estado no existe.

**Coste.** S

**Cerrada** (#873): resultado `ilegible-tinta` (`unreadable-ink`) en `gwt-coverage`.

## 60. No hay ruta de descarga masiva con la sesion del visor

**Que pasa.** La descarga directa da 403 y el toolkit no tiene fetch con sesion: se resolvio con `execute-js` en la pestana y base64 por imagen, unas 50 lineas por unidad. Una orden de descarga por rango de vistas (`--ark --from --to --out DIR`) lo sustituiria.

**Como comprobarlo.** Descargar una unidad entera: se hace con un script aparte.

**Coste.** M

**Cerrada por ahora** (#939): los visores prohiben la descarga masiva y el toolkit respeta sus terminos, asi que no se implementa una orden que descargue un rango desde un `<ark>`. Es un valor por defecto conservador y reversible, no una decision de Marco: si quiere esa orden, se retoma. Para una vista suelta: verla y guardarla en el visor, una cada vez y con pausa, en la medida en que sus terminos lo permitan. `gwt-film images-js` lee de una en una con pausa, pero hasta 40 por tanda: antes de usarlo en un sitio, comprobar que sus terminos lo permiten.

## 61. No hay recorte a resolucion nativa

**Que pasa.** Se hizo con un script de canvas a medida: falta una orden de recorte por vista (`--ark --n --region fx,fy,fw,fh --scale`).

**Como comprobarlo.** Recortar una vista a nativa: script a mano.

**Coste.** M

**Cerrada** (#877): `gwt-film images-js --region` (en la pestana) y `gwt-ad41 image --recorte`.

## 62. No hay inventario de unidades por parroquia

**Que pasa.** Cote, fecha, numero de medias y ark se sacan parseando el HTML de la busqueda: falta una orden por parroquia y cote (`--parish X --cote 6NUM6/281`) que de el mapa ano a ark.

**Como comprobarlo.** Pedir las unidades de una parroquia: se parsea a mano.

**Coste.** M

**Cerrada** (#867): `gwt-fetch touraine units --parish X --cote C` (probado sin red, con tablas inventadas).

## 63. No se detectan huecos ni series duplicadas

**Que pasa.** Nazelles 6NUM6/163 no tiene 1759, 1762 ni 1763; Rochecorbon 6NUM6/203 tiene dos series paralelas que cubren los mismos anos. Sin aviso, un ano inexistente se puede dar por leido.

**Como comprobarlo.** Un ano que la coleccion no tiene: nada lo dice.

**Coste.** M

**Cerrada** (#878): `gwt-books missing` avisa de los anos declarados ausentes; `relevo` muestra las fechas que retroceden (series paralelas).

## 64. `gwt-fetch` contra AD37 devuelve 403 sin decir que es un bloqueo deliberado

**Que pasa.** Deberia detectarlo, decirlo y no reintentar, para que nadie caiga en falsear el User-Agent.

**Como comprobarlo.** Pedir una imagen de AD37 con `gwt-fetch`.

**Coste.** S

**Cerrada** (#867): un 403 de archives.touraine.fr dice que es un bloqueo deliberado, para y no reintenta.

## 65. `gwt-ad37 list` y `halves` solo sirven con lo que carga la sesion normal y no esta documentado que arks entran

**Que pasa.** Falta decir que arks se pueden leer asi y cuales no.

**Como comprobarlo.** Un ark que no carga en la sesion normal.

**Coste.** S

**Abierta**: que arks cargan con la sesion normal solo se puede averiguar en el visor con sesion.

## 66. El trabajo en segundo plano devuelve las imagenes en base64 dentro de una cadena JSON

**Que pasa.** Vienen en `content` con `.structured` vacio: un decodificador normal lee cero imagenes sin dar error. Si el toolkit lo envuelve, que exponga las imagenes ya decodificadas.

**Como comprobarlo.** Leer la respuesta del trabajo en segundo plano.

**Coste.** S

**Cerrada** (#877): `gwt-film images-save` desenvuelve la respuesta del trabajo en segundo plano.

## 67. El estado HIPOTESIS no tiene color en la leyenda de `gwt-fan`

**Que pasa.** Una punta cuya filiacion consta solo en el indice o en el OCR, sin lectura de la tinta, cae en "hueco: no consta", que dice lo contrario de lo que se sabe. Puntas vivas hoy: 1972 y 1973 (Gines Balibrera y Francisca Alcaraz). La regla que se pidio: HIPOTESIS es consta en indice u OCR sin lectura del original, con color propio en el anillo y en la leyenda.

**Como comprobarlo.** Un TSV de estados con una punta marcada HIPOTESIS: la leyenda no tiene esa entrada y la casilla se pinta como hueco.

**Coste.** S

**Cerrada** (rama `fix/fan-lote-2`): ya estaba resuelta en `main`: `HIPOTESIS` tiene color propio en la casilla, en el anillo y en la leyenda.

## 68. Falta construir la URL de imagen de AD41 desde cote y vue

**Que pasa.** La carpeta lleva la unidad a **tres** digitos (`..._259_006`) y el sufijo de vue a **cuatro** (`_0010`); `_259_06` con sufijo de tres digitos da 404.

**Como comprobarlo.** Montar a mano una URL de DEMO-259/6 vista 10 con dos digitos en la unidad.

**Coste.** S

**Cerrada** (#867): `gwt-ad41 url --comuna X --cote DEMO-900/6 --vue 10`.

## 69. Falta sondear cuantas vues tiene una unidad sin ir una a una hasta el 404

**Que pasa.** Hoy se cuenta a mano (DEMO-259/6 = 16, DEMO-259/7 = 25): falta un sondeo que diga el total sin pedir vista por vista.

**Como comprobarlo.** Contar las vistas de una unidad: se pide una a una hasta el 404.

**Coste.** S

**Cerrada** (#867): `gwt-fetch iiif --image-base ... --count`.

## 70. Falta un `pages` que parta cada vue en mitades izquierda y derecha

**Que pasa.** A 1900 px y contraste 1.5; `gwt-fetch crop --frac` sirve pero es una orden por recorte.

**Como comprobarlo.** Partir una unidad entera en mitades: una orden por recorte.

**Coste.** M

**Cerrada** (#873): `gwt-fetch crop IMG... --halves --max 1900 --contrast 1.5`.

## 71. Falta registrar la orientacion por vue

**Que pasa.** Hay hojas sueltas y unidades enteras encuadernadas al reves (DEMO-259/6 v0014L y v0016; DEMO-259/5, DEMO-259/16 y DEMO-259/18 enteras). Sin eso, una pagina al reves se clasifica como blanca.

**Como comprobarlo.** Una vista al reves: se clasifica como blanca.

**Coste.** S

**Cerrada** (#873): `gwt-viewmap giro` registra la orientacion por vista o unidad; `gwt-fetch crop --rotate 180` la lee. Nada la detecta sola.

## 72. La ayuda de `gwt-fetch` no recoge el caso AD41 tal cual se comprobo

**Que pasa.** Con el `User-Agent` descriptivo del toolkit y el `Referer` del visor la respuesta es 200; con el `User-Agent` de curl, 403; un navegador tambien entra, pero no se usa. Hay que dejarlo escrito en la ayuda, porque hoy se sigue parando por miedo al 403.

**Como comprobarlo.** `gwt-fetch --help` y la guia: no dicen que con el UA del toolkit y el Referer basta.

**Coste.** S

**Cerrada** (#867): el caso consta en `gwt-fetch --help`, en `gwt-fetch iiif --help` y en `docs/fetch.md`.

## 73. Saber en qué imagen empieza un libro dentro de un film

<!-- feedback:4aa660c17be4 -->

**Qué pasa.** Para saber dónde empieza el libro *Matrimonios 1865-1880* del film 004444147 hubo que buscar el corte a ojo en el visor: el desplegable de waypoints no se abre con un clic programático y no publica rangos de imagen.

**Cómo comprobarlo.** Abrir el film 004444147 en el visor e intentar leer el tramo del libro sin mirar las imágenes una a una.

**Coste.** M

**Origen.** Nota de lector, 2026-12-28 (hueco). Relacionada con la 45: aquella pide vista a folio, esta pide el tramo del libro.

**Cerrada** (#873): `gwt-viewmap corte` dice que imagen abrir, por mitades, hasta dar con la primera del libro. Sigue habiendo que mirar esas imagenes.

## 74. `missing-acts` devuelve cero sin decir que ha excluido todo por privacidad

<!-- feedback:75a9238ec3a0 -->

**Qué pasa.** Con un árbol privado devuelve 0 ancestros y 0 actas sin avisar de que ha excluido todo por privacidad: un cero que significa "no he mirado nada" se lee igual que "no falta nada".

**Cómo comprobarlo.** `gwt-report missing-acts` sobre un árbol cuyos ancestros están marcados privados: la salida es un cero limpio.

**Coste.** M

**Origen.** Nota de genealogia-hora-nocturna, 2026-12-28 (hueco).

**Cerrada** (#869): `ancestors_not_listed`, `note` y aviso por stderr.

## 75. `git pull --ff-only` aborta en un clon recién hecho: todos los ficheros salen como modificados

<!-- feedback:adaa2521127e -->

**Qué pasa.** `git pull --ff-only` aborta siempre en un clon recién hecho, porque el clon sale con todos los ficheros marcados como modificados; hay que borrar y volver a clonar cada vez para actualizar a `main`.

**Cómo comprobarlo.** Clonar el repositorio en una caja limpia y ejecutar `git pull --ff-only` sin tocar nada.

**Coste.** M

**Origen.** Nota de genealogia-hora-nocturna, 2026-12-28 (fallo).

**Abierta** (#880): quitada una plantilla de PR duplicada que solo diferia en mayusculas (deja un fichero modificado en discos que no distinguen mayusculas). No reproducido que salgan TODOS los ficheros: un clon limpio en Linux sale sin cambios con `core.autocrlf` true, false e input. Hace falta `git config --list` y `git diff --summary` de la caja que falla.

**Cerrada** (#880): la comprobación de copia atrasada ya no depende de que `git pull --ff-only` funcione; el clon limpio se actualiza.

## 76. `gwt-feedback` no reconoce lo que la página ya tiene si se escribió a mano

**Qué pasa.** El marcador `<!-- feedback:<id> -->` evita repetir lo que el propio `dump` escribió, pero la lista de 72 se compiló a mano y no lleva marcadores: al volcar las dos primeras tandas de los lectores hubo que cotejar 18 notas a ojo contra los títulos para no duplicar. Falta una forma de dejar apuntado en el almacén que una nota ya está en la página.

**Cómo comprobarlo.** `gwt-feedback dump --page docs/backlog.md` con una nota cuyo contenido ya esté en la página pero sin marcador: la vuelve a escribir.

**Coste.** S

**Cerrada** (#883): `dump` reconoce una entrada escrita a mano por su comando y su relato, y no la repite; el marcador sigue mandando cuando la entrada se editó.

## 77. Revisar toda conclusión apoyada en "ilegible a la resolución máxima"

**Que pasa.** El servicio de imagen de AD41 sí sirve nativo por región (`.../<x>,<y>,<w>,<h>/full/0/default.jpg`, verificado en DEMO-209/003); los 404 de una tanda eran peticiones mal formadas, no un servidor que no da más. Cualquier acta que se dio por ilegible "a la resolución máxima" puede estar sin leer por una dirección mal construida: las dos actas enmendadas de DEMO-259/5, v0120 y v0124 son las primeras que hay que repetir con una petición de región bien formada.

**Cómo comprobarlo.** Pedir la región del acta con `gwt-ad41 image URL --vista N --recorte X,Y,ANCHO,ALTO` y leerla al 1:1; si sigue sin leerse, queda el motivo real escrito.

**Coste.** M

**Abierta** (#869): es releer actas en el archivo, no codigo; `gwt-ad41 image --recorte` ya pide la region bien formada.

## 78. `gwt-check` no dice de qué fecha es el volcado ni se niega a comprobar con uno viejo

**Qué pasa.** Una comprobación hecha con el volcado de las 22:44 daba las dos casillas nuevas como "sin casilla" y la leyenda se quedaba en 19 sin que nadie supiera por qué: el volcado era anterior a la última escritura de Gramps, así que estaba mirando un árbol que ya no existía. Una comprobación con datos viejos no es una comprobación, y el silencio es lo peor que puede hacer: parece un resultado.

**Cómo comprobarlo.** Escribir en Gramps, volcar, volver a escribir, y comprobar con el volcado viejo: no avisa de nada y da por buenos los estados.

**Qué haría falta.** Que la salida diga la fecha y la hora del volcado que está usando, y que se niegue a dar por buenos los estados cuando el volcado sea anterior a la última escritura de Gramps, diciendo cuál es esa escritura y cómo volcar otra vez.

**Coste.** S

**Cerrada** (#869): `check` imprime la fecha del volcado; con `--fresh` se niega a comprobar uno anterior a la ultima escritura (sin `--fresh` sigue offline).

## 79. `gwt-ad41` exige el ARK del manifiesto, y esas unidades no tienen manifiesto

**Qué pasa.** `gwt-ad41` pide el enlace `/manifest` de la unidad. Para Villazul DEMO-259/3 (bautismos 1621-1650) y DEMO-259/4 (matrimonios desde 1642) ese manifiesto **no existe**: las dos formas que se probaron contestan 404, y lo que sí responde es la Image API (`info.json` da 200 con 2688x1978 y 2607x1726). Perseguir el ARK de presentación es un callejón sin salida; la ruta IIIF directa por región funciona mientras tanto.

**Qué haría falta.** Que `gwt-ad41` acepte la dirección `info.json` de la unidad como entrada, que es de donde salen las medidas, y que sepa contar las vistas **por sondeo**: pedir vistas sucesivas hasta el 404 (en DEMO-259/3, v0139 da 404, así que son 138 vistas), reconociendo ese 404 como la imagen de error de 256x256 y sin guardarla nunca como página. Es la pareja que necesita el lector: `info.json` para las medidas y sondeo para el final del libro.

**Cómo comprobarlo.** `gwt-ad41 manifest` con el enlace de cada uno de los dos libros: hoy no hay enlace que pasar. Después, la sonda tiene que dar 138 vistas para DEMO-259/3 y cuadrar con lo que el lector ve en el visor.

**Coste.** M

**Cerrada** (#877): `gwt-ad41 info` y `count` con la direccion `info.json`. No probado contra el archivo.

## 80. Falta una sonda de unidades: `gwt-fetch iiif` descarga pero no dice si una unidad existe

**Qué pasa.** El mapa de las cuarenta unidades de un fondo (treinta digitalizadas, y de la 027 a la 036 contestando 404) se hizo a mano contra el `info.json` IIIF, con control negativo inventado (probar la 099 y la 999 para comprobar que la sonda distingue). `gwt-fetch iiif` descarga lo que le dan, pero no responde a la pregunta «¿existe esta unidad?».

**Qué haría falta.** Una sonda (`--probe`, por ejemplo) que recorra un rango de números de unidad y devuelva el código de cada uno, con el control negativo incluido en la propia salida, para que el inventario deje de hacerse a mano.

**Coste.** M

**Cerrada** (#867): `gwt-fetch iiif --image-base ... --probe 1-40`, con controles negativos.

## 81. Falta una herramienta de vista con la receta por unidad

**Qué pasa.** La cadena de lectura de una vista (percentiles, dividir y normalizar, recortar y ampliar) vive en scripts sueltos y el lector rehace los mismos parámetros para cada unidad. Lo que se aprendió en una unidad no queda en ningún sitio que la siguiente pueda leer.

**Qué haría falta.** Un comando de vista (sin prefijo `gwt-` hasta que exista) que guarde y aplique la receta de una unidad: con qué parámetros se lee su papel, su tinta y su escala, y que la repita sin volver a deducirla.

**Coste.** M

**Cerrada** (#873): `gwt-fetch crop --save-recipe` y `--recipe`, una receta por unidad.

## 82. Los píxeles por centímetro de una unidad no se saben hasta sufrirla

**Qué pasa.** En DEMO-259/5 cada página viene a 0,58x: los nombres se localizan pero no se certifican, y el año del bloque v0130-v0133 quedó sin certificar en parte por eso. La resolución real de la unidad debería saberse antes de empezar a leer, no después de una noche.

**Qué haría falta.** Que la unidad traiga, junto a sus medidas, los píxeles por centímetro de papel y el factor respecto al original, para decidir de entrada si una unidad se puede certificar o solo localizar.

**Coste.** S

**Cerrada** (#877): `gwt-ad41 info --ancho-cm` da pixeles por cm; el ancho del papel lo pone quien lee y no hay umbral automatico.

## 83. El aumento efectivo de un recorte no lo dice ninguna herramienta

**Qué pasa.** El «800 %» de la regla 94 no se alcanza ampliando: la imagen se topa en unos 1300 px de ancho, así que el aumento efectivo es 1300/ancho del recorte y el lector lo calcula a mano.

**Qué haría falta.** Que la herramienta devuelva ese número con cada recorte, o que se niegue a dar un recorte que no llega al aumento que la regla pide. Así la regla 94 se comprueba sola.

**Coste.** S

**Cerrada** (#873): cada recorte dice su aumento (1300/ancho) y `--min-zoom` se niega; el minimo no va activo por defecto.

## 84. No hay forma de preguntar qué imagen del ark es la vue N

**Qué pasa.** El visor y la API no comparten numeración: la vue que enseña el visor no es la que devuelve la API para el mismo ark, y de ahí vienen las dudas de /008 y /009. Verificar una cote obliga a abrir la imagen y leer la fecha del acta.

**Qué haría falta.** Una traducción documentada y comprobada entre la vue del visor y la imagen del ark, con el caso que la fija, para no depender de abrir cada imagen.

**Coste.** M

**Cerrada** (#867): `gwt-ad37 vue --ark A --vue N` (AD37: la vue N es el indice N-1 de la API).

## 85. El recorte depende de que el lease siga vivo en una pestaña del archivo

**Qué pasa.** `curl` a `/images/<uuid>.jpg` contesta 403: el recorte solo funciona con `fetch` dentro de la pestaña, así que todo depende de que el lease siga vivo en una pestaña de archives.touraine.fr, y el script lleva la pestaña 1 fija: funciona por suerte cuando el resultado abre pestaña nueva.

**Qué haría falta.** Que el carril del navegador elija la pestaña por su origen y no por su número, y que diga claro cuándo el lease ha muerto en vez de fallar como si fuera un 404.

**Coste.** S

**Cerrada** (#880): `gwt-ad37 crop-js` se niega en una pestana de otro origen y dice cuando la sesion ha muerto. El script de carril que usaba la pestana 1 no esta en este repo.

## 86. El tope del recorte (unos 5800 px de ancho efectivo) no está documentado

**Qué pasa.** `fw x ancho x sc` por debajo de unos 5800 px: por encima, el recorte falla. Se descubrió por fallo y no está escrito en ninguna parte, así que cada lector lo vuelve a descubrir.

**Qué haría falta.** Documentar el límite y hacer que la herramienta lo compruebe antes de pedir, diciendo cuál es el máximo que sí cabe.

**Coste.** S

**Cerrada** (#880): tope de 5800 px documentado y comprobado por `gwt-ad37 crop-js`, que dice la escala maxima.

## 87. El inventario de una serie puede bajar con 0 bytes y nadie lo nota

**Qué pasa.** El PDF del inventario E-depot 203, que daría el mapa de años sin barrer, bajó con 0 bytes. Sin él, el mapa de cobertura se hace a pie de imagen.

**Qué haría falta.** Que toda descarga compruebe el tamaño y el tipo antes de darla por buena, y que un fichero vacío sea un error visible en vez de un fichero que existe.

**Coste.** S

**Cerrada** (#867): una descarga vacia, o una pagina web en vez de PDF o imagen, es un error y no deja fichero.

## 88. No hay localizador de palabras sobre la imagen

**Qué pasa.** No hay OCR sobre el JPEG: todo lo lee la vista del lector. Un localizador de palabras sobre la imagen cambiaría la noche entera.

**Qué haría falta.** Un localizador que, sobre un recorte, diga en qué coordenadas aparece un nombre o un año, para ir al detalle en vez de barrer la página entera a ojo.

**Coste.** L

**Abierta, hecha a medias** (#867): `gwt-fetch locate` da coordenadas en impresos y letra clara con Tesseract. En manuscrito falla casi siempre: falta que Marco elija motor y modelo HTR.

**Sigue abierta** (#880): sin cambios; el motor y el modelo HTR los elige Marco.

**Pendiente** (#939): se deja por ahora. Hace falta OCR sobre la imagen de manuscritos y eso no esta en el toolkit; no se implementa a medias.

## 89. Una búsqueda de catálogo por apellido y serie no se guarda ni entra en la cola de folios

**Qué pasa.** La búsqueda del catálogo del AD41 por apellido devuelve cotes con parroquia y año, y esa lista es cola de lectura ya hecha: una búsqueda de `Zorvalo` dio 111 noticias, ninguna en la serie 3E. Hoy se lanza a mano en el visor y su resultado se copia de vista a vista: no queda guardado, no se puede repetir para ver qué salió nuevo, y no llega a `gwt-book-queue`.

**Qué haría falta.** Guardar una búsqueda por apellido objetivo y por serie (por ejemplo Zorvalo, Quirell, Almarzo, Villazul y Lumbre en E-dépôt 209 y 259), con la fecha del sondeo, y pasar cada resultado con cote, año y vista —cuando la haya— a la cola de folios listos. Repetirla dice qué cotes aparecieron desde la última vez.

**Coste.** M

**Abierta**: hace falta un ejemplo (inventado, con la forma real) de la respuesta de la busqueda del catalogo de AD41 para leerla.

## 90. Nadie pide la cara a 1:1 antes de declararla ilegible

**Qué pasa.** Tres veces hoy se cerró una cara como ilegible con la ventana de realce y sin pedirla a 1:1 por IIIF, y el servicio sí sirve la región a tamaño nativo. Un negativo así no es del papel: es de la receta o de la resolución servida.

**Qué haría falta.** Que la comprobación sea obligatoria antes de aceptar un «ilegible»: pedir la cara a 1:1 por IIIF (`gwt-fetch iiif --image-base ... --native`, o `gwt-ad41 image --recorte`), y si sigue sin leerse, declararlo anotando la resolución servida, no la que se pidió. `gwt-brief` lo recuerda al lector antes de que abra la página.

**Coste.** S

**Cerrada** (#927): `gwt-coverage` no acepta `ilegible-tinta` sin `--served-px`, y `gwt-brief` recuerda pedir la cara a 1:1.

## 91. El script de `sweep-js` sigue filtrando por `q.groupName`, que no filtra

**Qué pasa.** `gwt-fulltext sweep-js` imprime un script que arma cada dirección con `q.groupName` y el número de film. El propio módulo dice unas líneas más arriba que `q.groupName` no filtra y que por eso no se escribe nunca: la búsqueda devuelve aciertos de toda la colección y el barrido se lee como si fueran del film.

**Qué haría falta.** Que el script use el par que sí filtra (`c.collectionId=on` con `f.collectionId`), o que se niegue a imprimirlo sin `--collection`, y que una prueba mire el texto del script y no solo las llamadas de Python.

**Coste.** S

**Cerrada** (#927): `sweep-js` exige `--collection` y filtra con `c.collectionId`/`f.collectionId`.

## 92. The AD41 registers publish a IIIF manifest per item and nothing reads it

**What happens.** A register item exposes a IIIF manifest at `.../ark:/57457/<id>/manifest`, with a full-size image URL for every view, and it is readable over plain HTTP without going through the viewer. Nothing in the toolkit asks for it: the reader still opens the viewer and walks view by view, and a check that needs one face at native size has to guess the address.

**What it would take.** Read the manifest for an item and use it as the source of the view list and of the full-size image addresses, with the same invented fixture data the rest of the tests use. Two cautions belong in the code and in the docs: a volume can bind loose yearly booklets out of chronological order, so a year is located by its booklet cover and never by proportion of the volume; and the manifest fetch must rate-limit and stop on 403 or 429 instead of retrying.

**Cerrada** (#928): `gwt-ad41 views` lee el manifiesto una vez y da cada vista con su imagen a tamaño completo; el aviso de los cuadernillos fuera de orden esta en `docs/film.md`.

## 93. The IIIF server can return the same bytes for two different views at one requested size

**What happens.** Two different views of an AD41 item came back as identical files when both were asked for at 2400 px, and different when asked for at 2300 px. The size asked for decides what the server does with the image, so two identical downloads are not proof that the reader is looking at the same leaf. `gwt-film images-save` computes the sha256 of every image and treats a page that arrives as a copy of another as not read (exit code 3, a warning and `F.hashes.tsv`), so this can silently drop a view that is really there.

**What it would take.** Before a view is called a duplicate, ask the server for it at another size and compare that answer too; only when both sizes match is it the same image. The size used for the second request, and the reason, belong in the warning and in the hash file, so the reader can see why a page was left out. Invented fixtures for the tests.

**Cost.** S

**Cerrada** (#927): dos vistas con los mismos bytes se piden a otro ancho antes de dar una por copia.

## 94. `--books` no casa la parroquia escrita despues de otro nivel

**Que pasa.** La hoja trae el nombre de la parroquia y solo se comparaba el primer nivel de la cadena de lugares: en un arbol real no casaba ninguna ficha.

**Como comprobarlo.** Una ficha `Iglesia Demo, Demo-sur-Test, Departamento` contra una hoja con `Demo-sur-Test`.

**Coste.** S

**Cerrada** (#941).

## 95. Un rango de anos no numerico aborta la hoja de libros entera

**Que pasa.** Una fila `1793-An 10` termina con exit 2.

**Como comprobarlo.** Pasar esa hoja a `gwt-leads --books`.

**Coste.** S

**Cerrada** (#941).

## 96. Una comilla en una celda hace desaparecer filas de los registros compartidos

**Que pasa.** En `gwt-coverage` y `gwt-clues` una celda que empieza por `"` se traga las filas siguientes: `seen` dice que nadie las miro y `add` puede fallar con traceback.

**Como comprobarlo.** `add --place '"Demo'`, dos `add` mas y `seen`.

**Coste.** S

**Cerrada** (#941).

## 97. `gwt-coverage seen --book DEMO-1` responde tambien por DEMO-10

**Que pasa.** El libro se compara como subcadena y un lector da por vistas paginas de otro libro.

**Como comprobarlo.** Una fila de `DEMO-10` y `seen --book DEMO-1`.

**Coste.** S

**Cerrada** (#941).

## 98. `gwt-acts check` pierde fichas con una comilla y la primera columna con BOM

**Que pasa.** La comilla se traga las fichas siguientes sin aviso; con BOM la primera columna no se reconoce.

**Como comprobarlo.** Tres fichas y una nota que empieza por `"`.

**Coste.** S

**Cerrada** (#941).

## 99. Una comilla oculta filas en las hojas de `gwt-film` y `gwt-viewmap`

**Que pasa.** La tabla de tomos devuelve vacio para una imagen que si esta.

**Como comprobarlo.** `gwt-film` con un `tomo` que empieza por `"`.

**Coste.** S

**Cerrada** (#941).

## 100. Las hojas de `gwt-noise`, `dispensas`, `vocab`, `doubts` y `sponsors` pierden filas por comillas o BOM

**Que pasa.** Misma causa; en `gwt-sponsors` desaparecen todas las filas con exit 0. `sponsors` y `grandparents` admiten campos entre comillas, asi que ahi una comilla sin cerrar es un error.

**Como comprobarlo.** Una celda que empieza por `"`; un fichero guardado con BOM.

**Coste.** S

**Cerrada** (#941).

## 101. `gwt-sponsors` ignora sin decirlo una columna mal escrita

**Que pasa.** Con `godmothr` las madrinas desaparecen y el resultado parece completo.

**Como comprobarlo.** Dos actas con esa cabecera.

**Coste.** S

**Cerrada** (#941).

## 102. `gwt-siblings --candidates` con la cabecera mal escrita no lee a nadie y no lo dice

**Que pasa.** Sin columna `person` la lista queda vacia y la cola sale sin esos hermanos.

**Como comprobarlo.** Un fichero con la columna `persona`.

**Coste.** S

**Cerrada** (#946).

## 103. `gwt-coverage add` acepta una fila sin libro ni imagen

**Que pasa.** Queda un `vacio` que no dice de que.

**Como comprobarlo.** `gwt-coverage add --file x.tsv --result vacio`.

**Coste.** S

**Cerrada** (#946).

## 104. El resto de lectores de TSV sigue interpretando comillas

**Que pasa.** `independent`, `negative`, `siblings`, `daily`, `ruta`, `batch`, `access`, `georef` y `atlas` usan el mismo lector; falta comprobar cada uno con una celda que empiece por `"`.

**Como comprobarlo.** La misma prueba, herramienta por herramienta.

**Coste.** M

**Abierta**.

## 105. `--books` da por no acotada una ventana de un solo ano

**Que pasa.** Una ficha con un solo extremo de ventana salia `book_fit=none` aunque un libro cubriera ese ano.

**Como comprobarlo.** `window_of_text('1742')`.

**Coste.** S

**Cerrada** (#941).

## 106. Un rollo repite fotogramas y nadie lo dice: dos vues pueden ser la misma pagina

**Que pasa.** En el film 5MI225/R3, la vue 284 y la 285 son casi la misma imagen (diferencia media de 10 sobre 255) y la 286 es esa misma pagina desplazada: tres vues, una pagina. Una vue no es una pagina. Quien lee el rollo cuenta tres paginas donde hay una, y quien pasa lista a la cola de folios abre dos veces el mismo fotograma.

**Que haria falta.** Deteccion de paginas duplicadas en un rollo por similitud de imagen: una huella por vue (un hash perceptual o la diferencia media contra la anterior y contra la siguiente) y un aviso con el grupo de vues que son la misma pagina, para que el lector lea una y las demas queden como repetidas. Con las vues ya descargadas, sin pedir nada al archivo; y con un umbral que se pueda declarar, porque un rollo mal fotografiado tambien se parece a si mismo.

**Como comprobarlo.** Con dos o tres imagenes inventadas: una pagina, la misma pagina un poco movida, y una pagina distinta, que tiene que salir como distinta.

**Coste.** M

**Abierta**.

## 107. El `info.json` de Touraine contesta 404 en HTML y el servidor solo sirve `/full/max/`

**Que pasa.** En el IIIF de Touraine, `info.json` no devuelve metadatos sino una pagina HTML de 404, asi que no se pueden pedir regiones nativas (`x,y,w,h`): lo unico que funciona es `/full/max/`. Cada lector baja el folio entero y recorta en local, y lo que se pierde por el camino es resolucion. Lo reportaron los lectores; el toolkit no lo ha reproducido.

**Que haria falta.** Que la ruta IIIF sondee `info.json` y, cuando conteste HTML o 404, lo diga con esas palabras ("este servidor no publica endpoint IIIF de imagen") y caiga a `/full/max/` sin intentar regiones.

**Como comprobarlo.** Una unidad de Touraine: pedir `info.json` (sale HTML), pedir una region nativa (falla) y `/full/max/` (sale). Con la respuesta guardada como caso de test.

**Coste.** S

**Abierta**.

## 108. La misma vue devuelve contenido distinto segun el tamano pedido

**Que pasa.** El canvas 232, pedido a 700 px, mostro una portada; pedido a 1150 px, mostro actos. La portada era el canvas 233. Un hallazgo hecho a baja resolucion no fija la vue: el servidor puede estar devolviendo otra cosa que lo pedido. Pariente de la 93 (mismos bytes para dos vues distintas).

**Que haria falta.** Que toda descarga guarde la vue, el tamano pedido y el tamano real que llego, y que la comparacion entre dos vues se haga siempre al mismo tamano declarado. Un aviso cuando el real no coincide con el pedido.

**Como comprobarlo.** Dos peticiones de la misma vue a dos tamanos y la diferencia media entre ellas; si son paginas distintas, el aviso tiene que salir.

**Coste.** M

**Abierta**.

## 109. `full/1150` devuelve 1124 de ancho: el recorte no puede asumir el ancho pedido

**Que pasa.** Se piden 1150 px y llegan 1124: el servidor tiene su propio tope y no lo dice. La aritmetica que convierte una fraccion del folio en pixeles usa el ancho pedido, asi que el recorte se desplaza y se queda corto sin avisar. Pariente de la 86 (tope de unos 5800 px sin documentar).

**Que haria falta.** Leer el ancho real de la imagen que llega y calcular sobre el; guardar pedido y real junto al fichero.

**Como comprobarlo.** Una peticion `full/1150` en una unidad de Touraine y el ancho del JPEG que llega (1124); repetir el mismo recorte calculado con 1150 y con 1124 y ver el desplazamiento.

**Coste.** S

**Abierta**.

## 110. Un 404 llega como JPEG de 256x256 y no se distingue de una vue que existe

**Que pasa.** A una vue inexistente el servidor contesta con un JPEG de 256x256 sin cabeceras utiles, y a veces con lo mismo cuando rechaza o limita. El lector no puede separar "esta vue no existe" de "me han cortado", y una tanda de 404 puede ser lo uno o lo otro. Pariente de la 54 y de la 77.

**Que haria falta.** Que la descarga mire el cuerpo antes de darlo por imagen (tamano, dimensiones, tipo) y que un 256x256 sin metadatos se trate como respuesta del servidor y no como vue, con un mensaje que nombre las dos causas posibles.

**Como comprobarlo.** Pedir una vue inexistente y una existente de la misma unidad y comparar bytes y dimensiones.

**Coste.** S

**Abierta**.

## 111. El manifest no dice nada por canvas: ni folio, ni ano, ni tipo de acto, ni portada

**Que pasa.** El manifest de un rollo trae las imagenes y nada mas. No hay por canvas folio, ano, tipo de acto, marca de portada, si la vue es doble o sencilla, ni tarjeta de paginas intermedias en blanco. Los barridos van a ciegas y las tarjetas solo se descubren abriendolas. Pariente de la 73 y de la 92.

**Que haria falta.** Una ficha por vue que el lector escriba una vez y reuse: folio, ano, tipo, portada si o no, doble o sencilla, blanco si o no. Aunque el archivo no la de, que la guarde el toolkit y que el barrido diga cuantas vues quedan sin ficha.

**Como comprobarlo.** Un manifest real y una ficha inventada de tres vues: el barrido tiene que decir cuantas vues quedan sin ficha.

**Coste.** M

**Abierta**.

## 112. El manifest es 0-indexado y una ficha del reparto traia mal la imagen y la fecha

**Que pasa.** La imagen n del manifest es `items[n-1]`, y equivocarse un lugar no da error: da otra vue, con su 404 silencioso o su pagina equivocada. En las fichas del reparto, una traia la imagen 83 con fecha 17-VII-1684 cuando el acta era la 84 del 10-VIII-1684. Pariente de la 84.

**Que haria falta.** Que la conversion vue-imagen viva en un solo sitio, con test de los dos extremos (la primera y la ultima), y que la ficha del reparto se compruebe contra la imagen que cita antes de darla por buena.

**Como comprobarlo.** La primera y la ultima vue de un manifest conocido; y una ficha inventada con la imagen desplazada un lugar, que tiene que salir como no coincidente.

**Coste.** S

**Abierta**.

## 113. Una vue de una sola cara rompe el recorte por mitades y nada la marca

**Que pasa.** El recorte estandar parte la vue en dos mitades (0.52 / 0.48). En un rollo con vues de una sola cara, la mitad derecha es el margen o la vue siguiente, y el lector se pasa la noche leyendo aire. Nada en el manifest ni en el nombre del fichero dice cual es doble y cual sencilla. Pariente de la 70.

**Que haria falta.** Deteccion barata de una sola cara (el margen en blanco de una mitad) con aviso, y que el recorte por mitades se pueda desactivar por unidad.

**Como comprobarlo.** Dos imagenes inventadas, una doble y una sencilla, y ver que la segunda sale marcada.

**Coste.** M

**Abierta**.

## 114. Una hoja "en blanco" no es fiable: hay actas escritas en los bordes

**Que pasa.** Saltarse las hojas casi vacias por densidad de tinta deja actas fuera: hay actas escritas en los bordes de hojas casi vacias, y la hoja siguiente no las repite. Una hoja que parece blanca puede llevar la partida.

**Que haria falta.** Que "en blanco" no sea una conclusion del barrido sino una marca que alguien pone despues de mirar, y que la cola de folios no cierre una hoja por densidad de tinta.

**Como comprobarlo.** Una hoja inventada con una linea en el borde: la deteccion por densidad tiene que darla por blanca y la revision tiene que poder desmentirlo.

**Coste.** S

**Abierta**.

## 115. `tools read` renderiza el recorte a 1400-2000 px: una region grande no se lee a nativo

**Que pasa.** La lectura de una imagen se renderiza a unos 1400-2000 px de ancho, asi que una region de mas de ~0,18 del folio se ve por debajo de su resolucion: una linea de un acta costo ocho trozos. Pariente de la 55 y de la 61.

**Que haria falta.** Poder pedir la lectura a tamano nativo o por region, y que la herramienta diga a que densidad esta leyendo.

**Como comprobarlo.** Una imagen de 2000 px de ancho con texto conocido: leerla entera y leerla por region, y comparar lo que se puede certificar.

**Coste.** M

**Abierta**.

## 116. Falta preprocesado antes de leer: zoom, contraste, y recorte por pixeles

**Que pasa.** Cada lector se monta su PNG con autocontraste a mano. El recorte por fracciones se pide a ciegas: se acierta por prueba y error, y una fraccion mal puesta se lleva el margen o la linea. Por pixeles se apunta a lo que se ve. Pariente de la 40, la 52 y la 61.

**Que haria falta.** Un recorte que acepte pixeles ademas de fracciones, y un preprocesado declarable (zoom, autocontraste) aplicado antes de leer, con los mismos numeros en la cita.

**Como comprobarlo.** El mismo recorte pedido por fraccion y por pixeles sobre una imagen inventada; y la misma region con y sin autocontraste.

**Coste.** M

**Abierta**.

## 117. Una imagen por llamada de lectura: una caja de 104 vues son 208 lecturas

**Que pasa.** Cada lectura abre una imagen. Una caja de 104 vues, con sus dos mitades, son unas 208 llamadas, y a diez vistas por tanda eso son muchas tandas para una sola caja.

**Que haria falta.** Lectura por lotes: una lista de vues o de regiones en una llamada, con el resultado por item y sin abortar el lote entero cuando una falla.

**Como comprobarlo.** Tres imagenes inventadas en una llamada, una de ellas inexistente: dos resultados y un error nombrado.

**Coste.** M

**Abierta**.

## 118. La lista de huecos no incluye unidades enteras

**Que pasa.** La lista de huecos dice que ano falta dentro de una unidad, pero no que falte la unidad: en Prunay no aparecen las cotes E-depot 184/5 a 184/8, ni I1478 e I1479. Un ano que esta en una unidad que nadie ha listado se da por no existir. Pariente de la 62 y de la 63.

**Que haria falta.** Que el mapa de unidades por parroquia y cote se compare con el catalogo del archivo, y que una cote del catalogo que no este en el mapa salga como unidad sin listar.

**Como comprobarlo.** Un catalogo inventado con cuatro cotes y un mapa con dos: las dos que faltan tienen que salir.

**Coste.** S

**Abierta**.

## 119. Las comprobaciones necesitan un volcado JSON, y quien tiene el arbol como respaldo `.gramps` no llega a el

**Que pasa.** `gwt-check` lee un volcado JSON, comprimido o no (el lector mira los dos primeros bytes), y rechaza un respaldo `.gramps` con un mensaje correcto: un respaldo puede ser el arbol anterior de `--since`, no el que se comprueba. El problema es el camino hasta el volcado: se hace contra el arbol vivo, y `dump --input` exige un volcado completo en disco. Un lector que solo tiene el arbol como respaldo `.gramps`, o solo un trozo, no tiene por donde llegar al fichero que las comprobaciones piden, y el mensaje le dice que no vale pero no cual seria el camino. Pariente de la 11 y de la 78.

**Que haria falta.** Un camino desde un respaldo `.gramps`, o desde un volcado parcial mas su contexto, hasta un volcado JSON completo; y que el mensaje que hoy dice que un `.gramps` no sirve diga tambien como sacar el volcado.

**Como comprobarlo.** Un `.gramps` inventado con dos personas: `gwt check check` tiene que decir que no sirve y cual es el camino. Y el mismo volcado en `.gz` y en plano, que ya comprueban igual hoy.

**Coste.** S

**Abierta**.

## Friccion de la noche que no es del toolkit

Cuatro cosas que costaron la noche y que no se arreglan en este repositorio. Se apuntan aqui para que no se pierdan
y para que nadie las busque en el codigo del toolkit.

- **El limite de 120 s por llamada de shell.** Caben unas diez vistas por tanda. No se arregla con mas tiempo, se arregla con la 117 (lectura por lotes).
- **`/tmp` no sobrevive entre tandas.** Se perdieron las claves de deduplicacion, los feeds y lo pendiente. Lo que haya que conservar va a un directorio de proyecto.
- **El vigilante de Telegram machaca la linea base.** Su `scan.py` escribe "unverified" sobre el ultimo valor bueno. Es del vigilante, no del toolkit.
- **El RSS de YouTube (cuatro canales) contesta 503 con un UA honesto**, y la pagina del canal no da URL ni fecha exacta. Queda como fuente no fiable, no como fallo a arreglar.

## 120. Un GEDCOM con codificacion cirilica antigua se lee como cp1252 y los nombres salen en mojibake

**Que pasa.** El lector de GEDCOM mapea `ANSI` a cp1252 e `IBMPC` a cp437, y no conoce cp1251, koi8-r, cp866 ni ISO-8859-5. Un GEDCOM ruso exportado con `CHAR ANSI` en cp1251 se lee sin un solo aviso: el nombre inventado `Иван /Иванов/` sale como `Èâàí /Èâàíîâ/`, `ged.repairs` queda vacio y el arbol importa con datos plausibles y falsos. El mismo fichero en UTF-8 mal declarado si se rescata y se reporta, asi que el hueco es solo el de las codificaciones cirilicas.

**Que haria falta.** Anadir cp1251, koi8-r, cp866 e ISO-8859-5 a la tabla; cuando la declarada sea cp1252 o cp437 y la linea traiga bytes altos, probar las candidatas y puntuar por letras cirilicas; y reportar siempre la eleccion como reparacion con el codec, nunca cambiarla en silencio. Una opcion `--charset` para cuando el fichero miente.

**Como comprobarlo.** El mismo GEDCOM inventado en cp1251, koi8-r y UTF-8: los tres tienen que dar `Иван /Иванов/`, y un fichero cp1252 con una `é` tiene que seguir leyendose como cp1252.

**Coste.** M

**Cerrada (#955).**

## 121. `gwt-check` cuenta las fechas julianas y no las usa: un arbol del Imperio ruso se queda sin comprobaciones

**Que pasa.** `check/gwt_check/dates.py` dice que un calendario que no sea gregoriano o republicano frances da None: se cuenta, no se adivina. Con un arbol fechado a la vieja usanza (hasta 1918 en Rusia) eso significa que esas fechas no entran en ninguna comprobacion de contradiccion, y el recuento no dice que el arbol se ha quedado medio sin comprobar.

**Que haria falta.** Convertir juliano a gregoriano con el desfase del siglo y decir en el informe cuantas fechas se han leido asi y en que calendario estaban.

**Como comprobarlo.** Un volcado inventado con `@#DJULIAN@ 11 FEB 1700` y su equivalente gregoriano: la comprobacion tiene que usar las dos y no contar ninguna como ilegible.

**Coste.** M

**Abierta**.

## 122. Falta convertir entre juliano y gregoriano, y falta la regla de la fecha doble

**Que pasa.** `gwt-calendario --juliana` calcula la Pascua juliana y `gwt-dates` convierte lo republicano, pero no hay una orden que pase un dia juliano a gregoriano ni al reves. El desfase no es constante (10 dias en 1700, 11 en 1800, 12 en 1900, 13 desde 1918) y una fecha doble ("11/22 febrero 1700") se puede guardar mal sin que nada lo note.

**Que haria falta.** `gwt-dates j2g` y `g2j` con el desfase calculado, y una regla escrita de que se guarda: el dia tal como lo escribio el escriba, con el calendario declarado, y la conversion en una nota. Nunca dos fechas para el mismo acto sin decirlo.

**Como comprobarlo.** Cuatro fechas inventadas, una por siglo (1700, 1800, 1900 y 1918), ida y vuelta; y una fecha doble que tiene que salir marcada.

**Coste.** M

**Abierta**.

## 123. Los tipos de acta en ruso no se reconocen

**Que pasa.** Las listas de tipos de acta son `birth` / `nacimiento` / `naissance` y compañia. Un arbol ruso con `рождение`, `брак` o `смерть` no cae en ningun grupo conocido, asi que los informes que buscan bautismos o matrimonios lo ven vacio y no avisan.

**Que haria falta.** Las listas por idioma en un solo sitio, con las palabras rusas, ucranianas y polacas; y que un tipo desconocido se cuente y se diga, en vez de desaparecer.

**Como comprobarlo.** Un volcado inventado con tres tipos en ruso: los tres tienen que caer en su grupo, y un cuarto tipo inventado tiene que salir como desconocido.

**Coste.** S

**Abierta**.

## 124. Los meses y las fechas escritas en ruso no se leen

**Que pasa.** `gwt-dates` lee meses franceses y las abreviaturas `7bre`-`10bre`; un acta que dice `11 февраля 1700` no se parsea. En un archivo eslavo eso deja la fecha en texto libre y fuera de toda comparacion.

**Que haria falta.** Los meses en ruso, polaco y ucraniano en el mismo parser, con el calendario declarado cuando el acta lo diga.

**Como comprobarlo.** `gwt-dates parse "11 февраля 1700"` y la misma fecha en polaco; y una fecha en ruso imposible (32 de febrero) que tiene que fallar con exit 2.

**Coste.** S

**Abierta**.

## 125. Иванов, Иванова y Ивановы son la misma familia y el toolkit las trata como tres

**Que pasa.** Los informes que comparan apellidos lo hacen como cadenas: la hija `Иванова`, el padre `Иванов` y la casa `Ивановы` no se reconocen como la misma familia, asi que `gwt-siblings`, `gwt-novelty` y `gwt-leads` pierden el parecido justo donde el arbol eslavo lo tiene.

**Que haria falta.** Una comparacion que quite la terminacion de genero y numero (`-ов/-ова/-овы`, `-ский/-ская`, `-ин/-ина`) y avise del parecido diciendo la terminacion. Nunca fusionar sola: proponer y que decida quien lee.

**Como comprobarlo.** Tres apellidos inventados con las tres terminaciones, que tienen que salir como parecido, y dos apellidos distintos que no.

**Coste.** M

**Abierta**.

## 126. Falta transliteracion para citar un acta a un lector en latin

**Que pasa.** Una cita de un acta rusa se queda en cirilico, y quien la busca en un catalogo en latin no la encuentra. Hoy se translitera a mano, con el sistema que se acuerde cada uno, y dos lectores escriben el mismo apellido de dos formas.

**Que haria falta.** Transliteracion declarada (ISO 9 y BGN/PCGN) en una orden, con el sistema escrito en la propia cita para que se sepa cual se uso.

**Como comprobarlo.** Un apellido inventado con `ё`, `й`, `ж` y `щ`: dos salidas distintas y las dos estables.

**Coste.** S

**Abierta**.

## 127. Falta una ruta de archivo eslavo en `fetch/`

**Que pasa.** `gwt-fetch` tiene rutas para archivos españoles y franceses; para un libro metrico ruso, ucraniano o polaco se baja a mano, sin el trato que ya esta resuelto aqui: UA honesto, una peticion por vue con pausa, y parada nombrada ante un muro anti-robot.

**Que haria falta.** Una ruta por archivo, elegida con quien lo use, con el mismo contrato de siempre: nada de resolver muros, y un exit que nombre el muro cuando lo haya.

**Como comprobarlo.** Una unidad inventada servida en local con las tres respuestas (200, 404 y muro) y el exit esperado en cada una.

**Coste.** L

**Abierta**.

## 128. El IIIF de AD41 contesta 403 al UA por defecto de curl y 200 a un UA de navegador

**Que pasa.** Pedir una vue con el User-Agent por defecto de curl devuelve 403 con el motivo "administrative rules"; la misma peticion con UA de navegador devuelve 200. Lo reportaron los lectores; el toolkit no lo ha reproducido. El toolkit no imita navegadores: manda su propio UA honesto (`gwt-fetch`), asi que lo primero que hay que saber es si ese UA pasa o recibe el mismo 403, y decirlo con el motivo que da el servidor en vez de con un 404 generico.

**Que haria falta.** Que la descarga mande siempre el UA honesto del toolkit y que, ante un 403, repita el motivo del servidor y nombre la salida legitima (abrir la pagina en el navegador del lector y guardar la imagen), sin disfrazarse nunca de navegador.

**Como comprobarlo.** La misma vue con UA por defecto y con UA de navegador (403 y 200, segun los lectores) y con el UA del toolkit, que es lo que falta medir; y un servidor local inventado que conteste 403 con motivo, para ver que el mensaje lo repite.

**Coste.** S

**Abierta**.

## 129. El lienzo real es mucho mayor que lo que devuelve `full/1150`: certificar con region nativa 1:1

**Que pasa.** En el film 5MI225/R3 el lienzo real es de 3448x3176, muy por encima de los 1150 pedidos: `full/1150` no es la imagen, es una miniatura. Ampliar por parametro no devuelve detalle, solo pixeles interpolados, asi que una lectura hecha asi no certifica nada. Pariente de la 108, la 109 y la 110.

**Que haria falta.** Que la regla quede escrita y que la herramienta la haga facil: pedir la region nativa 1:1 (`x,y,w,h/full/0`), decir el tamano real del lienzo antes de recortar, y ampliar solo en local y con el factor escrito en la cita. Nunca subir el parametro de tamano y llamarlo resolucion.

**Como comprobarlo.** Una imagen inventada de 3448x3176: pedir `full/1150`, comprobar que llega a 1150 y que una linea de texto no se lee; pedir esa misma linea por region nativa y comprobar que si.

**Coste.** S

**Abierta**.

## 130. Un PNG de 1 KB es un limite de peticiones, no una vue que falta

**Que pasa.** Cuando el servidor frena las peticiones contesta con una imagen diminuta, del orden de un kilobyte y de pocos pixeles, con la misma pinta que una imagen buena. Hoy eso entra en el registro como vue descargada o como vue inexistente, y un barrido entero puede quedar marcado como negativo por un limite temporal. Pariente de la 110 y de la 128.

**Que haria falta.** Que toda descarga mire el tamano y las dimensiones antes de dar la imagen por buena: por debajo de un umbral declarado es un senuelo, se descarta, se reintenta con una pausa de 10 a 15 segundos y, si sigue saliendo, la parada se nombra como limite, no como hueco. Nada de reintentar en bucle.

**Como comprobarlo.** Un servidor local inventado que conteste tres veces con un PNG de 1 KB y luego con la imagen buena: la descarga tiene que reintentar espaciada y acabar con la imagen buena; y otro que solo conteste el senuelo, que tiene que salir con el limite nombrado y no como vue inexistente.

**Coste.** S

**Abierta**.

## 131. A pagina reducida solo se lee la palabra del tipo de acto: regla de resolucion para lectores

**Que pasa.** A una pagina servida reducida se puede certificar la palabra que abre el acta ("Mariage", "Sepulture") y poco mas: los apellidos del margen, que es donde suele estar el dato, no se certifican. Hoy cada lector decide por su cuenta cuando una lectura a pagina entera vale, y de ahi salen conclusiones apoyadas en una resolucion que no las sostiene. Pariente de la 77, la 115 y la 129.

**Que haria falta.** Una pagina de lectura con la regla y una lista de comprobacion corta: a pagina entera se certifica el tipo de acto y nada mas; un apellido del margen, una edad o una fecha se leen a region nativa 1:1; si la hoja esta lavada, la palabra no se certifica y va a la lista de nativo. Que la regla viva en la guia de lectura, no en la cabeza de cada uno.

**Como comprobarlo.** Una imagen inventada de un acta con el apellido solo en el margen: a pagina reducida la comprobacion tiene que dar el tipo de acto y no el apellido, y a region nativa los dos.

**Coste.** S

**Abierta**.

## 132. Barrido de dos bandas: 5-52% y 48-95%, sin cortar el pie de pagina

**Que pasa.** Una banda unica de la vue corta los pies de pagina, y en los pies hay actas enteras y firmas. Con dos bandas solapadas se cubre la hoja sin cortar nada, pero cuesta el doble de lecturas, asi que hace falta una regla escrita de cuando vale la pena y una lista de hojas lavadas que se mandan a lectura nativa. Pariente de la 70 y de la 113.

**Que haria falta.** El metodo escrito: dos bandas (5-52% y 48-95%) por vue, la regla de que una hoja que no se descarta con claridad a esa resolucion no cuenta como leida y va a la lista de nativo, y la aritmetica de lecturas por tramo para poder decidir antes de empezar.

**Como comprobarlo.** Una imagen inventada con un acta en el pie: con una banda el acta no aparece, con dos aparece una sola vez y sin partirse.

**Coste.** M

**Abierta**.

## 133. Los cierres son por cuadernillo, no por ano: los rangos del catalogo son pista, no prueba

**Que pasa.** Un tomo catalogado 1667-1746 puede llevar dentro un cuadernillo de 1708, y otro catalogado 1747-1774 tener actas de 1744. Los cuadernillos van desordenados y los cierres son por cuadernillo. Consecuencia practica: un ano que falta en el catalogo no cierra una punta, y uno que esta tampoco la abre. Pariente de la 62, la 63 y la 118.

**Que haria falta.** La regla escrita y aplicada: cerrar una punta solo por motivo de acceso (libro no digitalizado, restringido, o laguna declarada por el propio archivo), nunca por un ano ausente del catalogo; y usar los rangos del catalogo solo como pista de donde mirar. Cuando se pueda, el mapa de anos se lee en la linea del acta a resolucion nativa, no por proporcion.

**Como comprobarlo.** Un catalogo inventado que declare 1700-1750 para un tomo y una imagen de ese tomo fechada en 1698: la comprobacion no puede cerrar el ano 1698 por el catalogo, y el mapa tiene que salir del acta.

**Coste.** M

**Abierta**.

## 134. El margen izquierdo como indice: tira del 2 al 17% a nativo, cuatro vistas por montaje

**Que pasa.** En un registro con margen legible, el margen izquierdo lleva el tipo de acto, los nombres y a veces el ano: el escriba lo escribio para encontrar el acta sin leerla. Hoy se abre el acta entera para saber si interesa, y eso multiplica las lecturas de un barrido. Pariente de la 131 y de la 132.

**Que haria falta.** El metodo escrito: tira del 2 al 17% del ancho a resolucion nativa, cuatro vistas por montaje, y solo se abre el acta cuando el margen coincide. Con dos condiciones: vale solo para registros con margen legible, y un margen sin coincidencia no es un negativo, porque puede faltar el margen o estar lavado; si no se lee, la hoja va a la lista de nativo.

**Como comprobarlo.** Una imagen inventada con el margen escrito: el montaje de cuatro tiras tiene que dar tipo de acto y nombre. La misma imagen con el margen en blanco no puede devolver un negativo, sino "sin margen legible".

**Coste.** S

**Abierta**.

## 135. La rubrica al pie de cada acta es la firma del cura, no un apellido de la familia

**Que pasa.** En un libro de Rougnac, al pie de casi cada acta aparece la rubrica "Demaucel", y se tomo por un apellido de la familia: es la firma del cura. Una rubrica repetida en todas las hojas no distingue a nadie; si aparece en actas de familias distintas, es del que escribe. Pariente de la 133 (los cuadernillos desordenados) y de la 114 (las hojas en blanco que no son fiables).

**Que haria falta.** La regla escrita en la guia de lectura: una palabra que se repite al pie de actas de familias distintas es la firma del escriba, no filiacion, y no entra en el acta como apellido; y el ano se lee en el acta, nunca se estima por proporcion sobre el numero de vistas.

**Como comprobarlo.** Dos actas inventadas de familias distintas con la misma rubrica al pie: la comprobacion no puede devolver esa palabra como apellido de ninguna de las dos, y el ano de cada una tiene que salir del texto del acta.

**Coste.** S

**Abierta**.

## 136. La cola de folios solo acepta un libro cuya parroquia y pais coinciden con la persona

**Que pasa.** Una cola de folios listos para abrir que se llene con lo que devuelve un catalogo mete libros de otra comuna o de otro pais bajo una persona concreta. Caso visto: diez puntas de una parroquia aparecieron con libros de una comuna de otro pais asignados, porque el cotejo se hizo por apellido y no por parroquia. Leer ese libro no puede dar el acta de nadie de esa parroquia, y el lector gasta el navegador en una via muerta.

**Que haria falta.** En la cola, cada folio lleva persona, acta, parroquia, tramo de anos y coleccion, y el alta rechaza el folio cuando (a) la parroquia de la persona no esta resuelta, o (b) la comuna o el pais del libro no coinciden con la parroquia. El rechazo no es silencioso: se cuenta y se devuelve el motivo, para que el planificador vea cuantas vias se han caido y por que. Un folio sin parroquia resuelta se queda en cuarentena, no se descarta. Sin datos de la familia en repositorios publicos: la prueba se hace con casos inventados.

**Como comprobarlo.** Un folio inventado de una persona de la parroquia inventada A, con un libro de la comuna inventada B: el alta lo rechaza por comuna y pais. El mismo folio con la parroquia vacia: cuarentena, con su motivo. El mismo folio con la parroquia A y un libro de esa misma parroquia: entra, y es el primero en salir por prioridad.

**Coste.** M

**Abierta**: el guardian de lugar entra en `gwt-book-queue --exigir-lugar` (un libro sin lugar queda en cuarentena y no se usa, y el de otra comuna se rechaza, los dos contados en stderr); queda el pais en la hoja de libros y la cuarentena visible en la propia cola.

## 137. El mismo asiento en dos portales ya es un original en el libro; falta que la cola lo sepa

**Que pasa.** `ledger/gwt_round_reconcile.py` ya lo resuelve: cada manifestacion lleva ruta, portal, repositorio y vista, cada revision se decide como `same-leaf-reviewed`, `other-exemplar-reviewed`, `distinct-reviewed` o `possible-duplicate`, y el resumen cuenta originales distintos (`distinct_originals_in_read_window`), manifestaciones verificadas por acta y vista fisica, y duplicados posibles sin resolver. Lo que falta es que la cola de folios lo use: `gwt-book-queue` no consulta esa decision, asi que un folio que el libro ya tiene por hoja leida se puede repartir otra vez y dos lectores abren la misma hoja contandola como dos hallazgos.

**Que haria falta.** Que la cola lea las decisiones de `ledger/gwt_round_reconcile.py` antes de entregar un folio: si el acta y la vista fisica ya estan como `same-leaf-reviewed` u `other-exemplar-reviewed`, el folio no sale; si estan como `possible-duplicate`, sale marcado como tal para que el lector lo cierre, no como hallazgo nuevo. La decision sigue siendo de la revision: la cola no inventa identidad.

**Como comprobarlo.** Un libro de resultados inventado con un acta admitida como `same-leaf-reviewed` y un folio que apunta a esa misma vista: la cola no lo entrega. El mismo folio con `possible-duplicate`: lo entrega marcado. Sin decision: lo entrega como hoy.

**Coste.** S

**Abierta**.

## 138. El relevo ya lleva ultima vista y como retomar; falta que no se pueda reabrir sin el

**Que pasa.** `gwt-book-queue --ready` ya da `ultima_vista` (de la ultima fila del registro `gwt-books`), `retomar` (de las notas del libro) y, cuando una lectura se paro, vuelve a poner esa vista como la siguiente a abrir en vez de saltar a la siguiente (`pending_folios` con `resume`). Lo que falta es la puerta: nada impide reabrir una via sin relevo, y entonces el siguiente lector empieza por la primera vista y repite lo ya leido.

**Que haria falta.** Que una via sin ultima vista no se reabra desde el principio: o lleva relevo, o queda bloqueada con el motivo ("falta la ultima vista leida"). Y que el relevo se escriba al parar, no al terminar.

**Como comprobarlo.** Una via inventada con tres vistas leidas y relevo en la segunda: el siguiente lector recibe la tercera, no la primera. La misma via sin relevo: se queda bloqueada con el motivo escrito, y no se le entrega la primera vista.

**Coste.** S

**Abierta**: la puerta entra en `gwt-book-queue --exigir-relevo` (un libro con vistas leidas y sin nota de donde retomar se queda fuera y se cuenta en stderr, con su motivo); queda que el relevo se escriba solo al parar, sin depender de que alguien se acuerde.

## 139. Un bloqueo que se repite tres veces se convierte en mejora, no en reintento

**Que pasa.** Los mismos bloqueos vuelven cada dia: un libro que el catalogo da por digitalizado y no lo esta, una serie que el archivo cerro, una imagen que solo carga a resolucion nativa, un portal que pide cuenta para el indice. Se reintentan uno a uno y cada lector descubre lo mismo.

**Que haria falta.** Contar los bloqueos por causa en la cola y, a la tercera vez de la misma causa, abrir una entrada de mejora con la evidencia de las tres (archivo, libro, vista y motivo), y dejar la via marcada como cerrada por esa causa hasta que la mejora este hecha. La cuenta es por causa, no por persona.

**Como comprobarlo.** Tres fallos inventados con la misma causa en la misma coleccion: a la tercera se abre la mejora una sola vez y la via queda cerrada por causa, sin cuarta llamada.

**Coste.** S

**Abierta**.

## 140. La sesion de FamilySearch es un asiento mas, y `gwt-read` no llama a `challenge()`

**Que pasa.** Hoy cinco lectores compartian una sola sesion de FamilySearch. `gwt-lease` ya reparte asientos (`SEATS = 5`) y sabe pausar (`pause`, con sus codigos: 0 concedido, 3 pausado, 4 sin asiento ni turno), pero no distingue una sesion de navegador de una peticion suelta: nada impide que dos carriles usen la misma sesion a la vez, y una busqueda asignada se cuenta como lector ocupado aunque no tenga navegador. Por otro lado, `gwt-gate` ya sabe nombrar un muro (`challenge(body, url)`, que devuelve `perfdrive`, `imperva`, `cloudflare`, `anubis`, `hcaptcha` o `recaptcha`, o nada) y `gwt-access` ya separa los estados del indice (`not-checked`, `blocked`, `zero`, `hits`) de los del original (`not-opened`, `located`, `blocked`, `opened`, `read`); lo que falta es que `gwt-read` llame a `challenge()`: hoy trata el bloqueo por el codigo de respuesta (429 y 403 van al codigo 3, y el 503 al 8), pero una pagina de reto servida con 200 no la reconoce nadie y se puede leer como si fuera la vista pedida.

**Que haria falta.** (a) Que la sesion de FamilySearch se reserve como un asiento mas de `gwt-lease`, con dueno y caducidad, y que una busqueda que la necesita no cuente como lector ocupado hasta tenerla. (b) Que `gwt-read` llame a `gate.challenge()` sobre el cuerpo recibido y, si lo reconoce, pare esa via como bloqueada por muro, nombrando el proveedor, sin resolverlo ni rodearlo; el estado ya tiene donde ir (`blocked` en `gwt-access`) y "sin cobertura" sigue siendo otra cosa (ver 31, 64 y 128).

**Como comprobarlo.** Dos tareas inventadas que piden la misma sesion: la segunda espera su asiento y no se cuenta como lector ocupado. Y una pagina de reto inventada servida con 200: `gwt-read` la nombra como muro, con su proveedor, y no la da por leida; la misma pagina con 403 y con 429 tiene que seguir saliendo por el codigo 3, como hoy.

**Coste.** M

**Abierta**.

## 141. El numero que da un indice de matrimonios puede ser numero de asiento, no folio

**Que pasa.** Se tomo por folio el numero que da el indice de matrimonios y se buscaron los margenes de la hoja, que lo que numeran son asientos, en el mismo libro. No esta confirmado que cuenta ese numero: el indice no lo dice, y los indices del mismo fondo no usan todos la misma convencion (unos dan folio, otros asiento).

**Que haria falta.** Que la hoja de indices declare que cuenta cada numero (folio, asiento o imagen) y que la cola de folios no convierta un asiento en folio: si la hoja no lo dice, la cola pide el folio o abre por la imagen del asiento, y lo dice.

**Como comprobarlo.** Una hoja de indices inventada con dos libros, uno que numera por folio y otro por asiento: la cola manda a la imagen correcta en los dos. La misma hoja sin la columna que lo declara: la cola no inventa un folio, lo dice.

**Coste.** S

**Abierta**. Pariente de la 14, que ya resuelve el bloque de imagenes de cada letra.

## 142. Un indice encuadernado fuera de orden se salta asientos en un barrido por letra

**Que pasa.** El indice va por nombre de pila (la 14) y ademas las hojas estan encuadernadas desordenadas: la misma letra puede volver mas adelante. Un barrido por bloque de letra deja asientos fuera sin avisar, y el barrido se da por completo.

**Que haria falta.** Que `gwt-books letter` registre mas de un bloque por letra y que la cola avise cuando un barrido por letra no cubre toda la extension del libro: una letra con dos bloques, o un tramo de imagenes sin letra conocida.

**Como comprobarlo.** Un mapa de letras inventado donde la M aparece dos veces: el barrido devuelve los dos bloques. Con solo uno registrado y la segunda M dentro del tramo barrido, lo dice en vez de darlo por completo.

**Coste.** S

**Abierta**. Pariente de la 14.

## 143. El OCR por imagen criba los padres de un bautismo, y no es prueba

**Que pasa.** El texto OCR de una vista (`ark` + `&view=fullText`) sirve para cribar rapido si un bautismo nombra a la pareja buscada antes de leer la tinta: se uso asi toda la noche. El riesgo es guardar una lectura OCR como prueba de filiacion.

**Que haria falta.** Una orden que, dado un ark y una pareja, diga si el OCR de esa vista nombra a los dos, con las palabras que lo dicen, marcado siempre como pista y nunca como lectura: el estado de la punta sigue siendo `hipotesis` (la 67) hasta que hay tinta leida.

**Como comprobarlo.** Un texto OCR inventado que nombra a la madre y no al padre: la orden dice que solo aparece uno y no la da por buena. El mismo texto con los dos: sale como pista, con la cautela escrita, y el acta sigue sin cita.

**Coste.** M

**Abierta**. Pariente de la 88 (el localizador de palabras sobre la imagen, pendiente por #939) y de la 67 (el estado HIPOTESIS).

## 144. Una lectura que no vuelve al recorte se equivoca en la palabra que decide

**Que pasa.** Dos actas de la noche se leyeron mal por no volver al recorte: "fille" donde el acta dice "femme veufve" (cambia el estado civil y con el la identificacion de la persona) y un 5 de enero donde el acta dice 11. Las dos se habrian visto mirando el recorte nativo antes de guardar.

**Que haria falta.** Que la nota de una lectura no se pueda guardar afirmando un estado civil, una relacion o una fecha sin su recorte: `gwt-books add` avisa cuando la nota dice esas cosas y no hay recorte anotado para esa vista, y `gwt-check` lo cuenta en la revision.

**Como comprobarlo.** Una nota inventada que dice "viuda" sin recorte: avisa. La misma con recorte anotado: pasa. Una nota que solo dice "bautismo de un nino": no avisa, porque no afirma nada que decida.

**Coste.** S

**Abierta**.

## 145. El tramo real de un libro no es el que suponiamos, y hay vistas fuera de orden

**Que pasa.** En AD41 007/4 el libro empieza en 1693, no en 1696, que era nuestra suposicion: no consta que el catalogo dijera 1696. Hay ademas vistas fuera de orden dentro del tomo. Un barrido que se fia del tramo supuesto empieza tarde o busca en el ano equivocado, y el desorden hace que dos lectores crean haber avanzado cuando no.

**Que haria falta.** Que lo supuesto se guarde como supuesto y que la portada leida mande sobre la suposicion: cuando la portada dice otro ano de inicio, la hoja del libro se corrige con la cita de la portada y se avisa; y que el registro de vistas pueda marcar una vista fuera de orden sin romper el relevo (la 138).

**Como comprobarlo.** Una hoja inventada con un tramo supuesto de 1696-1700 y una portada leida que dice 1693: la hoja se corrige a 1693 con la cita de la portada y avisa. Un registro con las vistas 40, 41, 38: el relevo sigue diciendo cual fue la ultima leida y cual toca, sin dar el salto por bueno.

**Coste.** S

**Abierta**. Pariente de la 6 y de la 133.

## 146. El parametro `&i=` del ark no salta de imagen; solo el campo "Enter Image number"

**Que pasa.** Cambiar `&i=` en la direccion del visor de FamilySearch no mueve la imagen: la vista se queda donde estaba o vuelve a la primera. Una tanda que se cree encaminada lee otra vez la misma hoja, y como la captura sale bien nadie lo nota. El unico salto que funciona es escribir el numero en el campo "Enter Image number" y confirmar.

**Que haria falta.** Que la orden de tanda navegue por el campo del visor y no por el parametro, y que compruebe la imagen que el visor muestra antes de capturar: si el numero que da el visor no es el pedido, para esa via y lo dice, en vez de capturar lo que haya.

**Como comprobarlo.** Un visor inventado con tres vues: pedir la 3 por parametro y comprobar que sigue en la 1 (lo de hoy); pedirla por el campo y comprobar que la 3 es la que se captura; con un visor que no cambia, la orden para y lo dice.

**Coste.** S

**Abierta**. Pariente de la 73 (saber en que imagen empieza un libro dentro de un film).

## 147. El panel Image Index acumula las filas de las imagenes anteriores

**Que pasa.** El panel Image Index no se vacia al cambiar de imagen: sigue mostrando las filas de las vistas anteriores, y una criba por apellido ahi da un falso positivo que pertenece a otra hoja. La 49 ya avisa de que el indice automatico se cuela como dato; lo que faltaba por anotar es que se cuela con filas de otra imagen.

**Que haria falta.** Que cada fila del panel se apunte con el numero de imagen al que pertenece y que una pista sacada del panel no valga sin ese numero: si el panel no lo da, se descarta la fila en vez de guardarla.

**Como comprobarlo.** Un panel inventado que muestra tres filas de la imagen anterior y una de la actual: la criba solo devuelve la de la actual y cuenta las demas como descartadas. Sin numero de imagen, no devuelve ninguna.

**Coste.** S

**Abierta**. Pariente de la 49.

## 148. La busqueda full-text no sirve como barrido: 12 aciertos en 2.216 imagenes, sin la familia

**Que pasa.** Se probo el full-text como barrido de un film entero: 12 aciertos en 2.216 imagenes y ninguno de la familia buscada. El OCR solo cubre parte de las vistas y su calidad varia, asi que el barrido no dice "no esta": dice "el OCR no lo vio". Leido como barrido, cierra una via que sigue abierta.

**Que haria falta.** Que un barrido por full-text informe su cobertura antes que sus aciertos (imagenes con texto, imagenes sin el, que la 12 ya cuenta) y que un resultado vacio se lea como "sin cobertura", nunca como "no consta". La criba por vista suelta que pide la 143 es otra cosa: ahi el OCR se lee como pista de una hoja que se va a mirar.

**Como comprobarlo.** Un barrido inventado de 100 imagenes con OCR en 30: el informe dice 30 con texto y 70 sin el, y no concluye nada sobre la familia. El mismo barrido con cobertura completa y cero aciertos: sigue diciendo "sin aciertos", no "no consta".

**Coste.** S

**Abierta**. Pariente de la 12, de la 31 (un 429 leido como "no hay resultados") y de la 143.

## 149. View Grid no expone el ark de cada vista

**Que pasa.** La rejilla de miniaturas (View Grid) no da el ark de cada imagen: para guardar una hay que abrirla y copiar la direccion. Una criba hecha por rejilla acaba en capturas sin ark, y sin ark la pista no se puede citar ni volver a abrir.

**Que haria falta.** Que una pista sacada de la rejilla pueda llevar film, imagen y numero de vista en vez del ark, y que `gwt-clues` la acepte en esa forma y sepa reconstruir la direccion despues; una pista sin ark ni film+imagen no entra.

**Como comprobarlo.** Una rejilla inventada de seis miniaturas sin ark: la pista se guarda con film e imagen, y una orden la vuelve a abrir. La misma pista sin film ni imagen: se rechaza con el motivo.

**Coste.** S

**Abierta**. Pariente de la 73.

## 150. El limite de 115 s por llamada obliga a tandas de unas 22 imagenes y no queda donde retomar

**Que pasa.** El limite de 115 segundos por llamada de la herramienta (no del visor) deja una tanda util en unas 22 imagenes. El corte no se distingue de un fallo, y la tanda se rehace desde el principio porque nadie apunto en que imagen se quedo.

**Que haria falta.** Que la orden de tanda lleve su presupuesto de tiempo, pare antes del corte, escriba la ultima imagen leida y retome ahi. La friccion de la noche ya anota el limite de 120 s por llamada con unas diez vistas por tanda: el presupuesto tiene que ser uno, no dos numeros que se contradicen.

**Como comprobarlo.** Una tanda inventada de 40 imagenes con corte a los 115 s: para a las 22, deja escrita la ultima leida y la siguiente empieza por la 23. Sin corte, la tanda termina las 40 y el relevo queda igual.

**Coste.** S

**Abierta**. Pariente de la 117 (lectura por lotes) y de la 138 (el relevo).

## 151. Una vista de doble pagina con el pliegue en medio del texto pierde palabras al recortar por mitades

**Que pasa.** La 113 avisa de la vue de una sola cara, que rompe el recorte por mitades. El caso contrario tambien ocurre: en AD41 007/3 la vista es doble pagina y el pliegue cae en medio del asiento, asi que el recorte por mitades corta palabras justo donde esta el dato. Nada en el manifest dice donde cae el pliegue ni si la vista es doble.

**Que haria falta.** Que la hoja de la via declare el tipo de vista (sencilla, doble con el pliegue al centro, doble con el pliegue desplazado) y que el recorte use tres cajas cuando el pliegue no esta al 50%: izquierda, una banda del pliegue a resolucion nativa y derecha.

**Como comprobarlo.** Una vista inventada de doble pagina con el pliegue al 46%: el recorte por mitades pierde una palabra del pliegue y el de tres cajas no. Sin tipo declarado, la orden pide mirar la vista antes de recortar en vez de recortar a ciegas.

**Coste.** M

**Abierta**. Pariente de la 113 y de la 51.

## 152. Hojas sueltas pegadas que parecen actas: dispensa y foy et hommage

**Que pasa.** Dentro del libro hay hojas sueltas pegadas, una dispensa y un foy et hommage, que a primera vista se leen como partidas: mismo papel, misma letra, fecha del mismo tramo. Contadas como actas, inflan el libro y meten hechos que no son del registro.

**Que haria falta.** Un tipo de hoja para lo que no es partida (dispensa, homenaje, carta suelta) que se marque en la hoja del libro, y que la cola de folios no cuente esa hoja como acta ni la reparta como folio; la hoja se conserva con su tipo y su cita.

**Como comprobarlo.** Un libro inventado con cinco actas y una dispensa pegada: la cola da cinco folios y la dispensa sale aparte con su tipo. Sin marcar, la dispensa sale como folio y la revision lo dice.

**Coste.** S

**Abierta**.

## 153. La numeracion de vistas no sigue el orden cronologico: un negativo se firma por actas leidas, no por tramo de vistas

**Que pasa.** En 007/4 la numeracion de vistas no va con las fechas: la vista v0056, de julio a septiembre de 1696, aparece antes de la v0054 y la v0055 en un libro de 176 vistas. Cerrar un tramo de anos como "no consta" porque las vistas de ese tramo no lo traen es falso, porque el acta puede estar en otra vista del mismo libro.

**Que haria falta.** La regla escrita y aplicada: un negativo se firma solo por actas leidas y fechadas, cada una con su vista, nunca por un tramo de vistas; y el mapa de anos de un libro se hace con las fechas de las actas leidas, no con la numeracion de las imagenes.

**Como comprobarlo.** Un libro inventado cuyas vistas 1 a 50 son de 1700-1705 y las 51 a 60 de 1698: un cierre por tramo de vistas deja fuera 1698 y el cierre por actas leidas lo incluye. Sin actas leidas, no hay negativo que firmar.

**Coste.** S

**Abierta**. Pariente de la 133 y de la 145.

## 154. La serie de `gwt-leads` se elige por parroquia y no por anos: 823 de 849 fichas mandan a un libro que no cubre la ventana

**Que pasa.** Con `--archives`, `gwt-leads` casa cada hueco con la primera fila del catalogo de esa parroquia y copia su serie, sin mirar los anos. Medido sobre el arbol del 29/12: de 849 puntas abribles, 823 llevan una serie cuyos anos no cubren la ventana de la persona (Louis Ranquais, ventana 1633-1643, con `4E/1222 - Naissances, mariages, deces` de 1943-1952). Una serie asi manda a abrir el libro equivocado, que es el error mas caro de la noche.

**Que haria falta.** Que la fila del catalogo se elija por parroquia y por anos (la ventana de la persona dentro del tramo de la serie), que la ficha diga el tramo de la serie en columna propia, y que cuando ninguna serie de esa parroquia cubra la ventana la ficha lo diga (`book_fit=none`) en vez de dar la primera.

**Como comprobarlo.** Un catalogo inventado con dos series de la misma parroquia (1600-1650 y 1900-1950) y una persona de 1633: la ficha da la primera y su tramo. La misma persona con ventana en 1960 y solo la serie antigua: la ficha dice que no hay libro, y no copia la serie.

**Coste.** S

**Abierta**.

## 155. `generacion` sale vacia en 821 de 849 fichas: la mitad de las puntas no son ancestros de la raiz

**Que pasa.** La generacion solo se calcula para los ancestros de `--root`. Las puntas que caen en ramas colaterales salen con la columna vacia: 821 de las 849 fichas abribles del arbol del 29/12. El lector no puede ordenar por cercania a la raiz ni saber que generacion esta tocando.

**Que haria falta.** Que la ficha diga la generacion por el camino mas corto a la raiz cuando la persona no es ancestro (y lo diga, p. ej. `colateral 8`), o que deje claro en la cabecera que la columna solo vale para ancestros. Vacio no es lo mismo que desconocido.

**Como comprobarlo.** Un dump inventado con una punta ancestro y otra colateral: las dos traen generacion, la segunda marcada como colateral. Una persona sin camino a la raiz: la columna dice `sin camino`, no vacio.

**Coste.** S

**Abierta**.

## 156. La columna `url` de la ficha sale vacia en las 849 filas: el catalogo trae la columna y no el enlace

**Que pasa.** La ficha tiene columna `url` y sale vacia en las 849 puntas abribles, porque el catalogo que se le pasa trae `url` vacia en esas filas. El lector ve una columna que promete el enlace y no lo da, y acaba copiando la cota a mano.

**Que haria falta.** O el catalogo trae el enlace, o la ficha no imprime la columna cuando no hay ni un enlace en todo el catalogo y lo dice en stderr, para que nadie cuente con una columna que no existe. Y un catalogo con la columna vacia deberia avisar al cargarlo, no en silencio.

**Como comprobarlo.** Un catalogo inventado con `url` vacia en todas las filas: la ficha no imprime la columna y lo dice. El mismo catalogo con una fila con enlace: la columna sale, y solo esa fila lo lleva.

**Coste.** S

**Abierta**.

## 157. La ficha no lleva la cita que el arbol ya tiene del acta propia de la punta

**Que pasa.** Una punta puede tener ya una cita de su acta (un indice, una pista, un folio con enlace) y la ficha sale sin ella, asi que el lector vuelve a buscar lo que el arbol ya sabia. `gwt-check` ya dice el estado de esa acta (`original_cotejado`, `indice`, `pista`, `no_verificada`, `sin_cita`), pero `gwt-leads` no lo pasa a la ficha.

**Que haria falta.** Una columna `cita` con la cita de la propia acta (fuente, pagina literal o folio, enlace) y su estado, tomadas del dump sin abrir nada; y que la prioridad suba cuando la punta ya tiene cita, porque ahi el acta esta a un clic.

**Como comprobarlo.** Un dump inventado con una punta cuya acta trae cita: la ficha la lleva con su folio y su estado. Sin cita: la columna sale vacia y no se inventa. Dos puntas iguales, una con cita: la que la tiene sale antes.

**Coste.** S

**Abierta**. Pariente de la 12 y de la 148.


## 158. `tools read` entrega la imagen reducida y no deja pedir una region a resolucion nativa

**Que pasa.** Una vista de 3553 px llega reducida a 1300, y por encima de unas 4096 px la lectura se rechaza. Para leer una palabra a resolucion nativa hay que sacarla del fichero con un script aparte: no hay `--region x,y,w,h` ni `--max-dim` en `tools read`, ni un recorte, giro o escala nativos. Los cuatro carriles lo pidieron la misma noche, cada uno con su script.

**Que haria falta.** `--region x,y,w,h` y `--max-dim` en `tools read`, para pedir la parte que decide sin reducir la pagina entera, y que el limite de pixeles se diga con el maximo que si cabe en vez de rechazar sin numero.

**Como comprobarlo.** Una vista inventada de 3553x2400: `tools read` hoy la reduce; con `--region` de 600x300 sobre una palabra, la letra sale a su tamano real y la medida de la imagen devuelta lo confirma.

**Coste.** M

**Abierta**. Pariente de la 61 (recorte a nativa, cerrada por otras vias) y de la 86 (el tope de 5800 px del recorte).

## 159. Con seis imagenes en una llamada no vuelve ninguna, y sin error por imagen

**Que pasa.** El tope es de cinco imagenes por llamada, pero con seis no se devuelve ninguna y tampoco un error por imagen: el carril pierde la llamada entera y no sabe cual sobraba. Un barrido de 88 vues son 18 llamadas con ese tope.

**Que haria falta.** Que por encima del tope vuelvan las cinco primeras y un error que diga cuantas se han quedado fuera, o que la llamada acepte un lote y lo parta sola. Y que el tope este dicho en la ayuda.

**Como comprobarlo.** Seis imagenes inventadas en una llamada: hoy vuelve nada; con el arreglo, cinco imagenes y una linea que nombra la sexta.

**Coste.** S

**Abierta**.

## 160. No hay lector IIIF generico para un archivo departamental frances

**Que pasa.** Para leer una vista de un archivo frances por IIIF hay que ir del ark al manifest, sacar el UUID a mano, pedir el JPEG y abrirlo con PIL, con los errores de UUID por el camino. No hay `gwt-read iiif <ark> --view N --crop x,y,w,h` que haga ese recorrido y diga que ha pedido.

**Que haria falta.** Un lector IIIF generico en `gwt-read`: ark o manifest de entrada, vista, recorte opcional, y la cita con el identificador de la vista. `gwt-fetch iiif` ya lee un manifest; lo que falta es la orden que va del ark a la imagen y a la cita en un paso.

**Como comprobarlo.** Un manifest inventado con tres vues: pedir la 2 con recorte y comprobar que se pide la region del nivel correcto y que la cita nombra la vista 2.

**Coste.** M

**Abierta**. Pariente de la 27 y la 28 (referencia IIIF con region) y de la entrada del `info.json` de Touraine que devuelve 404.

## 161. Un manifest que devuelve HTML se lee como pagina, no como error

**Que pasa.** Algunos servidores contestan a un manifest con una pagina HTML (un 404 con forma de pagina, o un aviso de acceso). `web_fetch` la devuelve como contenido y el lector la trata como manifest: el fallo aparece tres pasos despues, como un UUID que no cuadra o una vista que no existe.

**Que haria falta.** Que quien pide un manifest compruebe que lo que vuelve es JSON con `sequences` o `items`, y si es HTML lo diga en ese paso, nombrando la direccion y el tipo que llego.

**Como comprobarlo.** Un manifest inventado que devuelve `text/html`: la orden para en el primer paso y dice "esto es HTML, no un manifest".

**Coste.** S

**Abierta**.

## 162. Un IIIF `profile` level0 no admite regiones y la orden lo pide igual

**Que pasa.** En level0 las peticiones de region contestan HTTP 400: el servidor solo sirve la imagen completa. El lector no mira el `profile` del manifest, pide la region, se come el 400 y no sabe si el fallo es suyo o del servidor.

**Que haria falta.** Leer el `profile` del manifest y, si es level0, pedir la imagen completa y recortar en local, diciendolo en la salida. Un 400 por region en un level0 no es un fallo del archivo.

**Como comprobarlo.** Dos manifests inventados, uno level0 y otro level2: con el primero la orden baja la imagen entera y recorta en local; con el segundo pide la region.

**Coste.** S

**Abierta**.

## 163. No hay donde guardar la ultima vista leida ni una nota por hoja durante un barrido

**Que pasa.** Cada carril lleva en un markdown propio por donde va, y la cobertura del libro la calcula a mano. `gwt-sweep` ya tiene el modelo (checkpoint, pausa, relevo) pero no acepta una lista de URLs ni una nota por hoja (folio, ano, nombres leidos), asi que el estado del barrido no vive en la herramienta.

**Que haria falta.** Que `gwt-sweep` acepte la lista de vistas a recorrer y una nota por hoja, y que el estado quede en un fichero que otro carril pueda retomar: ultima vista, vues que faltan, y lo leido en cada una.

**Como comprobarlo.** Un barrido inventado de cinco vues: parar en la 3, retomarlo en otro proceso y comprobar que empieza en la 4 y que las notas de las tres primeras siguen ahi.

**Coste.** M

**Abierta**. Pariente de la 18 y la 138 (el relevo por libro y su ultima vista).

## 164. Falta la cache compartida de «volumen y vista» a «folio y ano»

**Que pasa.** Cada lector mide otra vez lo que otro ya midio: en que folio cae una vista, que ano cubre, donde empieza el tramo. Es la misma medida repetida por carril y por noche, y dos carriles pueden dar numeros distintos de la misma hoja.

**Que haria falta.** Una cache local por volumen y vista, con lo medido, quien lo midio y cuando, que los lectores lean antes de medir y que una medida nueva contradiga a la vieja diciendolo.

**Como comprobarlo.** Un volumen inventado medido por dos procesos: el segundo lee la cache y no vuelve a medir; con una medida distinta, la salida dice cual manda.

**Coste.** M

**Abierta**. Pariente de la 141 y la 153 (el numero de asiento y el tramo real del libro).

## 165. `gwt-read leaf --quadrants` no existe: los cuatro recortes con solape los hace cada lector a su manera

**Que pasa.** Leer una hoja en cuatro cuartos con un solape para no perder la linea del corte se hace hoy a mano en cada carril, con solapes distintos: dos lecturas de la misma hoja no son comparables.

**Que haria falta.** Una orden que saque los cuatro cuartos con el mismo solape y a resolucion 1:1, con el solape declarado en la salida para que dos lecturas se puedan cotejar.

**Como comprobarlo.** Una hoja inventada: los cuatro cuartos, el solape dicho en la salida, y la comprobacion de que la union de los cuatro vuelve a ser la hoja.

**Coste.** S

**Abierta**. Pariente de la 151 (la doble pagina con el pliegue en medio).

## 166. Falta el mapa de ark a numero de imagen en el visor de FamilySearch

**Que pasa.** El ark de una vista y el numero de imagen que pide el visor no van juntos en ningun sitio: para saltar a la vista de un ark hay que probar numeros. `film-images <owc>` no existe, asi que el mapa se rehace a mano cada vez.

**Que haria falta.** Una orden que, dado el identificador del film, liste los pares ark y numero de imagen, y que el lector la use para saltar sin adivinar.

**Como comprobarlo.** Un film inventado con tres vues: la orden devuelve los tres pares y el lector salta a la 3 por su ark.

**Coste.** M

**Abierta**. Pariente de la 73, la 146 y la 149.

## 167. `viewer-goto --image N` no mueve el visor

**Que pasa.** El JS sintetico que escribe en el campo del visor no cambia la imagen que se muestra: la vista se queda donde estaba y la captura sale bien, asi que el error no se nota hasta que se lee otra hoja creyendo que es la pedida.

**Que haria falta.** Que la orden compruebe, despues de pedir la imagen, cual esta mostrando el visor, y que si no es la pedida pare y lo diga. Lo mismo que la 146 pide para el parametro `&i=`.

**Como comprobarlo.** Un visor inventado que ignora el cambio: la orden para con "el visor sigue en la 1, pedi la 3".

**Coste.** S

**Abierta**. Pariente de la 146.

## 168. Las teselas deepzoom dan 401 a `fetch` y a `HEAD`, y caen en rafaga

**Que pasa.** Las teselas del visor no se pueden pedir con `fetch` ni comprobar con `HEAD`: contestan 401. Solo un `<img>` cargado con calma las trae, y pedidas en rafaga se caen varias. Un montaje con `fetch` falla sin decir por que.

**Que haria falta.** Que el lector pida teselas por `<img>` y de una en una, con la pausa del gate, y que un 401 por `fetch` se lea como "aqui se pide por imagen" y no como sesion caducada.

**Como comprobarlo.** Un visor inventado que solo sirve teselas a `<img>`: el lector las trae; pedidas por `fetch`, dice lo que pasa y cambia de via.

**Coste.** S

**Abierta**. Pariente de la 34 y la 150.

## 169. Falta `for-each` sobre una plantilla de URL para N consultas de formulario

**Que pasa.** Cuando la busqueda es un formulario con un valor por consulta (un apellido, un ano, un folio), las N consultas se piden de una en una a mano. No hay una orden que tome una plantilla y una lista de valores y devuelva una fila por valor.

**Que haria falta.** `gwt-fetch for-each --url-template '...{valor}...' --values fichero` con una fila por valor y el resultado de cada una, respetando el gate y el tope por tanda.

**Como comprobarlo.** Una plantilla inventada y tres valores: tres filas, una por valor, y el fallo de uno no tumba los otros.

**Coste.** S

**Abierta**.

## 170. La CLI del agente no acepta `--attachments a b c` y avisa despues de escribir el cuerpo (fuera del toolkit)

**Que pasa.** Un carril que manda un mensaje con adjuntos escribio `--attachments uno dos tres`; la CLI lo rechazo, pero el error llego despues de que el cuerpo estuviera escrito, asi que el mensaje se quedo a medio mandar. Con comas funciona; con la bandera repetida, no.

**Que haria falta.** Que la bandera se pueda repetir como en el resto de la CLI, o que el error diga la forma correcta antes de escribir nada.

**Como comprobarlo.** Un mensaje de prueba con dos adjuntos por bandera repetida: o sale, o el error llega antes de escribir el cuerpo.

**Coste.** S

**Abierta**. No es del toolkit: es la CLI del agente. Se anota aqui para que la friccion no se pierda.

## 171. Un evento sin dueno no se puede adoptar: `link_event` rechaza el papel y `add_event` rechaza el Gramps ID

**Que pasa.** El escritor dejo 42 eventos creados y sin persona ni familia. `link_event` se niega a enlazarlos con el papel que los haria suyos: `Primary is the role of the event's own person or family: use add_event`. Y `add_event` no acepta el Gramps ID que ese evento ya tiene: `Gramps ID E0123 is taken by another Event`. Entre las dos reglas los 42 eventos son inamovibles por diseno: no hay operacion que enlace un evento existente a una persona o familia con su papel, y el unico camino es borrarlos y volver a crearlos con el mismo ID.

**Que haria falta.** Una operacion nueva, `adopt_event`, que enlace un evento existente a una persona o familia con su papel y conserve su Gramps ID; o que `link_event` acepte `Primary` y `Family` cuando el evento no tiene dueno. En los dos casos, que la ayuda de las dos operaciones diga cual es el camino, porque hoy el rechazo manda a `add_event`, que es el que no puede.

**Como comprobarlo.** Un evento inventado sin ninguna referencia: hoy `link_event` con `Primary` falla y `add_event` con su Gramps ID tambien. Con el arreglo, la persona queda con el evento y su papel, el evento conserva su Gramps ID, y adoptarlo otra vez en otra persona se rechaza con un conflicto que lo dice.

**Coste.** S

**Abierta**. Bloquea la auditoria diaria de evidencia: los 42 eventos no se pueden colocar sin recrearlos.

## 172. Una nota creada sin Gramps ID no se puede borrar en una lista posterior

**Que pasa.** Una nota que nace en un lote sin Gramps ID no se puede nombrar despues: las referencias de `gwt-apply` son un Gramps ID o `key:<key>`, nunca un handle, y la `key:` solo existe dentro de la lista que creo el objeto. Con `delete` el lote contesta `the tree has no Note <handle>`, porque busca por Gramps ID y no lo encuentra; con `detach` ni llega a buscar, porque el handle se rechaza antes con `is neither key:<key> nor a Gramps ID`. El escritor tuvo que borrarla en el mismo lote, con su `key:`, porque en el siguiente ya no habia forma de decir cual era.

**Que haria falta.** Que `delete` (y `detach`) puedan nombrar el objeto por su handle cuando no tiene Gramps ID, por ejemplo `{"note": "handle:<hex>"}`, y que el informe del lote diga cuando algo que ha creado se queda sin Gramps ID. El handle no sirve para una lista que viaja a otro arbol, asi que la ayuda tiene que decir eso: es para deshacer algo que este mismo arbol creo, no para citar.

**Como comprobarlo.** Una nota inventada con `gramps_id` vacio: hoy `delete` con su handle no la encuentra y el lote dice `the tree has no Note <handle>`, y `detach` la rechaza antes con `is neither key:<key> nor a Gramps ID`; con el arreglo se borra, y una nota que aun tiene dueno sigue siendo un conflicto.

**Coste.** S

**Abierta**. Bloquea deshacer en un lote posterior lo que creo un lote anterior.
