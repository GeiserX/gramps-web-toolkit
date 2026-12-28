---
title: "Anotar la fricción del toolkit: gwt-feedback"
description: "Un comando para que cada agente apunte lo que le pasó en el momento en que le pasó, y un volcado a la página del backlog que no repite entradas."
---

# Anotar la fricción: gwt-feedback

Quien usa el toolkit se topa con la fricción en el momento: un comando que no dice lo que necesita, una
bandera que falta, un mensaje que confunde. Ese momento es el único en el que el detalle está entero, y es
justo cuando nadie escribe nada, porque escribir cuesta más que seguir. `gwt-feedback` baja ese coste a una
línea: se anota lo que se esperaba y lo que pasó, y el volcado al [backlog](backlog.md) se hace luego, de una
vez, sin duplicar lo que ya está en la página.

```bash
gwt-feedback add \
  --command "gwt-fetch ad37-units demo-ark --out /tmp/x" \
  --expected "la lista de vistas de la unidad" \
  --got "403 con el cuerpo vacío, sin decir qué falta" \
  --kind hueco --cost S
```

La nota se guarda en el almacén de ese agente y el comando devuelve su id. Si la misma nota se vuelve a
escribir con las mismas palabras (los espacios y las mayúsculas no cuentan), no se repite: dice `ya estaba` y
no toca el fichero.

## Los tres campos

| Campo | Qué es |
| --- | --- |
| `--command` | El comando que falló o faltó, con sus argumentos, tal como se tecleó. |
| `--expected` | Lo que se esperaba que hiciera. |
| `--got` | Lo que pasó de verdad, con el dato que lo prueba (código, texto, recuento). |

`--kind` distingue `fallo`, `hueco` y `mejora`; `--cost` estima el arreglo en `S`, `M` o `L`; `--case` guarda el
caso que la motiva si lo hay. Sin `--command`, `--expected` y `--got` no hay nota: el comando sale con error en
vez de guardar media fricción.

## Dónde vive

Un fichero JSONL por agente, `<almacén>/<agente>.jsonl`, con permisos `0600` y el directorio `0700`. El almacén
es `--store`, o `GWT_FEEDBACK_DIR`, o `$XDG_STATE_HOME/gwt-feedback`, o `~/.local/state/gwt-feedback`. El agente
sale de `--agent`, o de `GWT_AGENT` (la misma variable que usan las lanes del [bucle](agent-loop.md)), o de
`local`. Dos agentes nunca escriben en el mismo fichero, así que dos lanes a la vez no se pisan, y el nombre del
agente se sanea antes de convertirlo en nombre de fichero.

```bash
gwt-feedback list            # la más vieja primero
gwt-feedback list --json     # para leerlo desde otro programa
gwt-feedback list --agent lane-2 --limit 20
```

Una línea ilegible del almacén no borra las buenas: `list` las cuenta por la salida de error y sigue.

## Lo que ya está en la página: `skip`

El marcador evita repetir lo que el propio `dump` escribió, pero no reconoce lo que se compiló a mano antes de que
el comando existiera. Para eso está `skip`: se le pasa el id de la nota y el motivo, y esa nota no vuelve a
escribirse en la página, ni en esta pasada ni en las siguientes.

```bash
gwt-feedback skip 6d57965e7e63 --porque "ya es la entrada 30 del backlog"
gwt-feedback dump --page docs/backlog.md    # 0 nuevas, 3 ya estaban, 18 saltadas
```

El motivo se guarda con el id y el agente en `saltadas.jsonl`, dentro del almacén, para que quien vuelva a la nota
sepa por qué no está en la página. Saltar un id que todavía no ha llegado no es un error: la nota que llegue con
ese id tampoco irá a la página, y el comando lo dice al hacerlo. Una línea ilegible de `saltadas.jsonl` para el
volcado igual que una del almacén: mejor no tocar la página que escribirla a medias.

## Volcarlo al backlog

```bash
gwt-feedback dump --page docs/backlog.md --dry-run   # enseña lo que escribiría
gwt-feedback dump --page docs/backlog.md             # lo escribe
```

Cada nota se escribe como una entrada más de la página, con la misma forma que las demás (`Qué pasa`,
`Cómo comprobarlo`, `Coste`, `Origen`), numerada a continuación de la última que la página tenga, y las que se
saltaron con `skip` no se escriben. Para no
duplicar, cada entrada lleva debajo un marcador `<!-- feedback:<id> -->`: el id es la huella del contenido, así
que una nota que ya está en la página no se vuelve a escribir, ni en la siguiente pasada ni porque la haya
volcado otro agente antes. Dos agentes que anotan la misma fricción con las mismas palabras producen una sola
entrada, con los dos como origen.

`dump` no toca la página si el almacén tiene alguna línea ilegible: prefiere pararse a escribir un backlog a
medias. Con `--dry-run` no escribe nada y enseña por la salida estándar lo que añadiría.

## Lo que no hace

No llama a la red, no reordena ni reescribe las entradas que ya están en la página, y no decide qué es
importante: recoge lo que el agente vio y lo deja donde se lee. El orden de trabajo sigue saliendo de quien
lleva la lista.
