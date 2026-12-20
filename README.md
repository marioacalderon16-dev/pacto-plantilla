# Proyecto en Pacto

Plantilla para empezar un proyecto en **Pacto**, un lenguaje de programación en español.

En Pacto no escribes los pasos de cada operación. Declaras **qué debe ser siempre cierto** y
Pacto lo vigila: ninguna orden puede dejar los datos en un estado inválido. Si una orden rompe
una regla, se deshace entera y Pacto explica por qué.

Pacto es un prototipo: funciona, pero no es un producto terminado.

## Qué necesitas

- Python 3.8 o más nuevo (`python3 --version`). Nada más: Pacto es un solo archivo, sin dependencias.
- Node.js solo para descargar la plantilla con `npx degit`. También puedes descargarla como ZIP
  desde GitHub (botón "Code" → "Download ZIP").

## Empezar

    npx degit marioacalderon16-dev/pacto-plantilla mi-proyecto
    cd mi-proyecto
    python3 pacto.py . -i

El `.` es la carpeta del proyecto: Pacto empieza por `principal.pacto`. La opción `-i` abre el
modo interactivo, donde escribes órdenes. Escribe `ayuda` para ver todas, y `salir` para terminar.

## Las tres piezas

Todo programa en Pacto se arma con tres piezas. La plantilla trae un ejemplo pequeño: una
tienda con productos.

**1. Tipos: qué cosas existen** (`modelos/producto.pacto`)

    tipo producto:
        nombre
        precio = 0
        stock = 0

Un dato sin valor (`nombre`) es obligatorio al crear un producto. Los demás empiezan en su valor.

**2. Acuerdos: lo que siempre debe ser cierto** (`reglas/productos.pacto`)

    acuerdo productos:
        siempre producto.nombre es único
        si no: "ya hay un producto con ese nombre"

        siempre cada producto.stock >= 0
        si no: "no hay stock suficiente"

Cada regla se escribe una sola vez y vale para todo: para cada suceso, cada cambio a mano y
cada orden que llegue por la web.

**3. Sucesos: las operaciones permitidas** (`acciones/productos.pacto`)

    suceso vender(p: producto, n: numero):
        p.stock -= n

    suceso reponer(p: producto, n: numero):
        p.stock += n

Fíjate en que `vender` no revisa si hay stock. No hace falta: si la venta deja el stock en
negativo, rompe el acuerdo y Pacto la deshace.

## Pruébalo

En el modo interactivo (`python3 pacto.py . -i`):

    crear producto pan(nombre="Pan", precio=2)
    reponer(pan, 10)
    vender(pan, 15)

Pacto rechaza la venta, dice qué regla rompe y propone algo que sí se puede:

    ✘ vender(pan, 15) — rechazado
        Rompe el acuerdo "productos" en pan (reglas/productos.pacto, línea 5):
        no hay stock suficiente.
        Se puede así: vender(pan, 10)   (con 10 en vez de 15)

Sigue preguntando:

    por qué se rechazó          # la regla con los valores de ese momento
    vender(pan, 4)              # esta sí se acepta
    por qué pan.stock           # de dónde salió el valor actual
    qué pasa si vender(pan, 20) # simula sin cambiar nada

Los datos se guardan solos en `datos.datos` (una base SQLite). Si la borras, empiezas de cero.

## Carpetas

| Archivo o carpeta | Qué va ahí |
|---|---|
| `principal.pacto` | El punto de partida: une las carpetas y dice dónde se guardan los datos (`memoria`). |
| `modelos/` | Los tipos: qué es cada cosa. |
| `reglas/` | Los acuerdos: lo que siempre debe ser cierto. |
| `acciones/` | Los sucesos: las operaciones permitidas. |
| `pacto.py` | El intérprete de Pacto. |
| `pacto_mcp.py` | El servidor para que una IA pruebe tu programa (ver abajo). |
| `documentacion.md` | La guía completa de Pacto. |

El orden de los archivos no importa: Pacto los lee todos y forman un solo programa.

## Programar con una IA

`.mcp.json` conecta `pacto_mcp.py` con Claude Code (y con otros editores que usan MCP). Así, mientras
la IA escribe tu programa, puede preguntarle a Pacto si carga, qué pasaría con una orden y por qué se
rechaza. Lo hace sobre una copia de los datos: nunca toca los reales.

## Otros comandos

    python3 pacto.py --version          # qué versión de Pacto tiene este proyecto
    python3 pacto.py .                  # ejecuta las órdenes de principal.pacto y termina
    python3 pacto.py . --reglamento     # escribe las reglas en español, para quien no programa
    python3 pacto.py . --servidor       # API web en http://127.0.0.1:8000

Con `--servidor`, una página web (o una app) puede leer los datos y dar órdenes. Las reglas
se cumplen igual que en la terminal.

## Aprender más

La guía completa está en [`documentacion.md`](documentacion.md). Empieza por las primeras
secciones (el modelo mental y tu primer programa). Después tiene una sección por cada función: estados,
permisos, usuarios con clave, tiempo, avisos, PostgreSQL y más, con ejemplos que corren.

## Actualizar Pacto

Cada proyecto lleva su propia copia de `pacto.py` y `pacto_mcp.py`, y así sabes con qué versión
funciona (`python3 pacto.py --version`). Para actualizarlo, copia los archivos nuevos de esta
plantilla encima de los tuyos.
