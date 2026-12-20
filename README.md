# Proyecto en Pacto

Plantilla mínima: Pacto (`pacto.py`) y su servidor MCP (`pacto_mcp.py`), sin dependencias (Python 3.8+).

## Empezar

    npx degit marioacalderon16-dev/pacto-plantilla mi-proyecto
    cd mi-proyecto
    python3 pacto.py . -i

Prueba en el modo interactivo:

    crear producto pan(nombre="Pan", precio=2)
    reponer(pan, 10)
    vender(pan, 15)        # se rechaza: no hay stock suficiente
    por qué se rechazó

## Carpetas

- `principal.pacto`: une las carpetas y dice dónde se guardan los datos (`memoria`).
- `modelos/`: los tipos (qué es cada cosa).
- `reglas/`: los acuerdos (lo que siempre debe ser cierto).
- `acciones/`: los sucesos (las operaciones permitidas).

## MCP

`.mcp.json` registra `pacto_mcp.py` en Claude Code: la IA revisa el programa y prueba órdenes
sobre una copia de los datos mientras programa.

## Otros comandos

    python3 pacto.py --version
    python3 pacto.py . --servidor      # API en http://127.0.0.1:8000
    python3 pacto.py . --reglamento    # las reglas en español

## Actualizar Pacto

Cada proyecto lleva su copia de `pacto.py` y `pacto_mcp.py`. Para actualizar, copia los nuevos encima.
