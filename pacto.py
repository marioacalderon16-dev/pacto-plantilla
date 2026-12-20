#!/usr/bin/env python3
"""
Pacto: un lenguaje de programación por acuerdos.

Uso:
    python3 pacto.py programa.pacto       ejecuta el programa
    python3 pacto.py programa.pacto -i    lo ejecuta y luego abre el modo interactivo
    python3 pacto.py carpeta              ejecuta un proyecto, empezando por carpeta/principal.pacto
    python3 pacto.py carpeta --servidor   lo atiende como API web (ver "modo servidor")
        opciones: --puerto N (o la variable PORT; 8000), --anfitrion H (127.0.0.1;
        0.0.0.0 para recibir desde afuera), --estaticos carpeta (la página web construida),
        --origen URL[,URL...] (o PACTO_ORIGEN; permite llamadas desde esas páginas,
        ej. http://localhost:4321 o https://localhost,capacitor://localhost)
    python3 pacto.py --version            dice qué versión de Pacto es (la fecha del cambio)
    python3 pacto.py carpeta --esquema    solo carga el programa y da en JSON lo que tiene
        (para el editor: no ejecuta órdenes ni abre la memoria)
    python3 pacto.py carpeta --contra-datos [--datos copia.datos]
        revisa cada regla con una copia de los datos (o PostgreSQL en solo lectura) y da en
        JSON cuántos la cumplen y quiénes la rompen (para las "reglas vivas" del editor)
    python3 pacto.py carpeta --probar "orden" [--como usuario] [--datos copia.datos]
        prueba la orden como "qué pasa si" sobre una copia de los datos (para "▶ probar")
    python3 pacto.py carpeta --reglamento > REGLAMENTO.md
        escribe el reglamento del programa (sin órdenes ni memoria)

Un programa puede dividirse en archivos con  usar "modelos/cliente"  (un archivo)
o  usar "modelos"  (todos los de la carpeta). Todos forman un solo programa.

Órdenes:
    suceso(datos)                       aplica un suceso
    crear tipo nombre(dato=valor, ...)  crea un hecho nuevo de un tipo
    cambiar hecho.dato = valor          cambia un dato (o varios, separados por comas)
    eliminar nombre                     elimina un hecho creado con "crear"
    listar tipo [donde condición]       muestra los hechos de un tipo
    mostrar hecho                       muestra los datos de un hecho
    qué pasa si <orden>                 simula una orden sin cambiar nada
    por qué hecho.dato                  explica de dónde sale un valor
    lograr condición                    busca qué sucesos cumplen una meta
        opciones: "sin suceso1, suceso2" y "en N pasos"
    aplicar plan                        aplica de verdad el último plan encontrado
    aplicar propuesta [N]               hace lo que Pacto propuso al rechazar un suceso
    descubrir [tipo]                    reglas que tus datos cumplen y el programa no declara
    rechazos                            lo que Pacto aprendió de las órdenes rechazadas
    reglamento                          las reglas del programa en español, para quien no programa
"""
import ast
import bisect
import collections
import contextlib
import copy
import datetime as dt
import decimal
import difflib
import errno
import hashlib
import hmac
import io
import itertools
import json
import keyword
import math
import operator
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
import uuid

# La versión de este pacto.py: la fecha del cambio. Cada proyecto tiene su propia copia de
# pacto.py, y así se sabe cuál lleva (python3 pacto.py --version). Se cambia al cambiar pacto.py.
VERSION = "2026.12.17"

# Palabras de Pacto y su equivalente interno
PALABRAS = {
    "si": "if", "sino": "else", "y": "and", "o": "or", "no": "not",
    "verdadero": "True", "falso": "False", "en": "in",
}

# Funciones disponibles dentro de Pacto
def _a_fecha(texto):
    """fecha("2026-11-20") o fecha("2026-11-20T18:30"): una fecha o un momento."""
    if not isinstance(texto, str):
        raise ErrorPacto('se escribe fecha("2026-11-20") o fecha("2026-11-20T18:30")')
    try:
        if "T" in texto or " " in texto.strip():
            return dt.datetime.fromisoformat(texto.strip().replace(" ", "T")).replace(microsecond=0)
        return dt.date.fromisoformat(texto.strip())
    except ValueError:
        raise ErrorPacto(f'"{texto}" no es una fecha: se escribe "2026-11-20" o "2026-11-20T18:30"') from None


def _dia(x):
    """El día de un momento (sin la hora). Con una fecha, la misma fecha."""
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    raise ErrorPacto(f"dia() necesita una fecha, y {formato(x)} no lo es")


def _dias_entre(a, b):
    return (_dia(b) - _dia(a)).days


def _mes(x):
    """El mes de una fecha o un momento, como texto "2026-11": se compara con ==, se ordena
    bien, y no confunde noviembre de 2026 con noviembre de 2027."""
    if isinstance(x, dt.date):  # un momento (datetime) también es una fecha
        return f"{x.year:04d}-{x.month:02d}"
    raise ErrorPacto(f"mes() necesita una fecha, y {formato(x)} no lo es")


def _redondeo_comercial(x, n=None):
    """Redondea como en un negocio: 0.125 -> 0.13 y 2.5 -> 3 (el 5 sube, lejos del cero).
    round() de Python lleva el 5 al par (2.5 -> 2) y, por cómo se guardan los decimales,
    2.675 -> 2.67. Sin n da un entero, como round()."""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or (isinstance(x, float) and not math.isfinite(x)):
        return round(x) if n is None else round(x, n)
    if n is not None and (isinstance(n, bool) or not isinstance(n, int)):
        return round(x, n)
    try:
        r = decimal.Decimal(repr(x)).quantize(decimal.Decimal(1).scaleb(-(n or 0)),
                                              rounding=decimal.ROUND_HALF_UP)
    except decimal.InvalidOperation:  # un número enorme: no tiene decimales que redondear
        return round(x) if n is None else round(x, n)
    return int(r) if n is None or isinstance(x, int) else float(r)


FUNCIONES = {
    "suma": sum, "largo": len, "minimo": min, "maximo": max,
    "redondear": lambda x, n=None: _redondeo_comercial(x, n), "absoluto": abs,
    # Tiempo: hoy y ahora son nombres que pone el reloj (ver Pacto._poner_reloj)
    "fecha": _a_fecha, "dias": lambda n: dt.timedelta(days=n), "dia": _dia, "dias_entre": _dias_entre,
    "mes": _mes,
}

RESERVADAS = set(PALABRAS) | set(FUNCIONES) | {
    "hecho", "tipo", "acuerdo", "suceso", "crear", "cambiar", "eliminar", "listar",
    "mostrar", "lograr", "memoria", "siempre", "cada", "donde", "contar", "sumar", "actor",
    "hoy", "ahora", "cuando",
}

# Nombres que no puede tener un dato: "c1.en" se traduciría a "c1.in", y "c1.class" no es válido
_NO_DATO = set(PALABRAS) | {"cuando", "donde"} | set(keyword.kwlist)


def _datos_juntos(texto, n):
    """ "reserva.socio y reserva.clase" (o "a.x, a.y y a.z") -> ("reserva", ("socio", "clase"))."""
    partes = [p.strip() for p in re.split(r",|\s+y\s+", texto)]
    hallados = [re.fullmatch(r"(\w+)\.(\w+)", p) for p in partes]
    if len(partes) < 2 or not all(hallados):
        raise ErrorPacto(f'línea {n}: se escribe "siempre tipo.dato1 y tipo.dato2 juntos son únicos"')
    tipos = {m.group(1) for m in hallados}
    if len(tipos) > 1:
        raise ErrorPacto(f'línea {n}: los datos que son únicos juntos deben ser del mismo tipo '
                         f'(aquí hay {", ".join(sorted(tipos))})')
    datos = tuple(m.group(2) for m in hallados)
    if len(set(datos)) < len(datos):
        raise ErrorPacto(f'línea {n}: un dato está repetido en "juntos son únicos"')
    return hallados[0].group(1), datos


def _datos_de_cruce(texto, n):
    """ "siempre cita.inicio a cita.fin no se cruzan [por cita.medico [y cita.sala]] [cuando X]"
    -> (("cita", "inicio", "fin", ("medico",)), "X" o None)."""
    forma = ('se escribe "siempre tipo.inicio a tipo.fin no se cruzan por tipo.dato", por ejemplo '
             '"siempre cita.inicio a cita.fin no se cruzan por cita.medico" (el "por" y un "cuando" al final '
             'son opcionales)')
    m = re.fullmatch(r"siempre\s+(\w+)\.(\w+)\s+a\s+(\w+)\.(\w+)\s+no\s+se\s+cruzan"
                     r"(?:\s+por\s+(.+?))?(?:\s+cuando\s+(.+))?", texto.strip())
    if not m:
        raise ErrorPacto(f"línea {n}: {forma}")
    tipo, inicio, otro, fin, grupo, cuando = m.groups()
    grupo_datos = []
    for parte in ([x.strip() for x in re.split(r",|\s+y\s+", grupo)] if grupo else []):
        g = re.fullmatch(r"(\w+)\.(\w+)", parte)
        if not g:
            raise ErrorPacto(f"línea {n}: {forma}")
        if g.group(1) != tipo:
            otro = g.group(1)
        grupo_datos.append(g.group(2))
    if otro != tipo:
        raise ErrorPacto(f'línea {n}: los datos de "no se cruzan" deben ser del mismo tipo (aquí hay {tipo} y {otro})')
    if inicio == fin:
        raise ErrorPacto(f'línea {n}: el inicio y el fin de "no se cruzan" deben ser dos datos distintos')
    if len(set(grupo_datos)) < len(grupo_datos) or {inicio, fin} & set(grupo_datos):
        raise ErrorPacto(f'línea {n}: un dato está repetido en "no se cruzan"')
    return (tipo, inicio, fin, tuple(grupo_datos)), cuando


def _nombre_de_dato(nombre, n):
    if nombre in _NO_DATO:
        raise ErrorPacto(f'línea {n}: "{nombre}" no se puede usar como nombre de un dato, '
                         f'porque es una palabra de Pacto (o de Python). Usa otro, por ejemplo "{nombre}_"')
    return nombre

_TEXTO = r'"(?:[^"\\]|\\.)*"'


class ErrorPacto(Exception):
    pass


class Linea(int):
    """Un número de línea que recuerda de qué archivo viene.
    Si el programa tiene varios archivos se muestra como "4 de modelos/cliente.pacto"."""

    con_archivo = False  # se activa cuando el programa usa "usar"

    def __new__(cls, numero, archivo=None):
        obj = super().__new__(cls, numero)
        obj.archivo = archivo
        return obj

    def __str__(self):
        if Linea.con_archivo and self.archivo:
            return f"{int(self)} de {self.archivo}"
        return str(int(self))


def lugar(linea):
    """ " (reglas/ventas.pacto, línea 4)" en programas de varios archivos; vacío si no."""
    if Linea.con_archivo and getattr(linea, "archivo", None):
        return f" ({linea.archivo}, línea {int(linea)})"
    return ""


def _en(linea):
    return f"línea {linea}: " if linea else ""


# ---------- piezas del reglamento (ver Pacto.reglamento) ----------
def _de(linea):
    """De dónde sale una frase del reglamento: "(reglas/ventas.pacto, línea 4)" o "(línea 4)"."""
    if not linea:
        return ""
    if Linea.con_archivo and getattr(linea, "archivo", None):
        return f"({linea.archivo}, línea {int(linea)})"
    return f"(línea {int(linea)})"


def _fuentes(lineas):
    """Los archivos (o las líneas, si es un solo archivo) de donde salen varias frases."""
    if Linea.con_archivo:
        return ", ".join(dict.fromkeys(getattr(x, "archivo", None) or "?" for x in lineas))
    return "líneas " + ", ".join(str(n) for n in sorted({int(x) for x in lineas}))


def _legible(nombre):
    return nombre.replace("_", " ")


def _titulo(nombre):
    nombre = _legible(nombre)
    return nombre[:1].upper() + nombre[1:]


def _valor(v):
    return f"«{v}»" if isinstance(v, str) else formato(v)


def _o(valores, ya=False, comillas=True):
    """«a», «b» o «c» (ya: los valores ya vienen escritos)."""
    valores = [v if ya or not comillas else _valor(v) for v in valores]
    return valores[0] if len(valores) == 1 else ", ".join(valores[:-1]) + " o " + valores[-1]


def _sin_repetir(frases):
    """ "- frase (de dónde)" por cada frase distinta (la misma frase dos veces se dice una)."""
    vistas = {}
    for texto, linea in frases:
        vistas.setdefault(texto, linea)
    return [f"- {texto} {_de(linea)}" for texto, linea in vistas.items()]


def _poner(dato, valor, expresion):
    """La segunda mitad de una consecuencia: "su estado pasa a «cancelada»"."""
    donde = f"«{_legible(dato)}»" if expresion in ("ahora", "hoy") else f"su {_legible(dato)}"
    if expresion == "ahora":
        return f"se anota la hora en {donde}"
    if expresion == "hoy":
        return f"se anota la fecha en {donde}"
    return f"{donde} pasa a {expresion if expresion is not None else _valor(valor)}"


def _accion_legible(accion):
    clase, *resto = accion
    if clase == "suceso":
        return _legible(resto[0])
    if clase == "entrar":
        return "entrar"
    if clase == "descubrir":
        return "ver lo que Pacto descubre en los datos"
    if clase == "recibir":
        return f"recibir los avisos de {resto[0]}"
    if clase in ("cambiar", "ver") and resto[1]:
        return f"{clase} {_legible(resto[1])} de {resto[0]}"
    return f"{clase} {resto[0]}"


def _sin_parentesis(texto):
    """Quita los paréntesis que envuelven todo el texto: "(a y b)" -> "a y b"."""
    texto = texto.strip()
    while texto.startswith("(") and texto.endswith(")"):
        nivel = 0
        for i, c in enumerate(texto):
            nivel += c == "("
            nivel -= c == ")"
            if nivel == 0 and i < len(texto) - 1:
                return texto
        texto = texto[1:-1].strip()
    return texto


def _texto_de_aviso(texto):
    """ "Stock bajo: " + inventario.producto.nombre  ->  Stock bajo: [producto]. Si no tiene esa
    forma (textos y datos unidos con +), lo deja como se escribió."""
    partes, resto = [], texto
    while (corte := _partir_en(resto, "+")) is not None:
        partes.append(corte[0])
        resto = corte[1]
    partes.append(resto)
    salida = []
    for parte in partes:
        parte = parte.strip()
        if re.fullmatch(r'"[^"]*"', parte):
            salida.append(parte[1:-1])
        elif re.fullmatch(r"\w+(\.\w+)+", parte):
            nombres = parte.split(".")
            salida.append(f"[{_legible(nombres[-2] if nombres[-1] == 'nombre' else nombres[-1])}]")
        else:
            return texto
    return "".join(salida)


def _partes(texto):
    """Separa el texto en trozos de código y cadenas "entre comillas"."""
    return re.split(f"({_TEXTO})", texto)


def quitar_comentario(linea):
    partes = _partes(linea)
    for i in range(0, len(partes), 2):
        if "#" in partes[i]:
            partes[i] = partes[i].split("#", 1)[0]
            return "".join(partes[: i + 1])
    return linea


def traducir(codigo):
    """Convierte las palabras de Pacto a su forma interna (sin tocar los textos)."""
    partes = _partes(codigo)
    for i in range(0, len(partes), 2):
        t = re.sub(r"\bsino\s+si\b", "elif", partes[i])
        t = re.sub(r"\b\w+\b", lambda m: PALABRAS.get(m.group(0), m.group(0)), t)
        partes[i] = t
    return "".join(partes)


def _cierre(texto, inicio):
    """Índice del paréntesis que cierra el que se abrió justo antes de 'inicio'."""
    nivel, i, en_texto = 1, inicio, False
    while i < len(texto):
        ch = texto[i]
        if en_texto:
            if ch == "\\":
                i += 1
            elif ch == '"':
                en_texto = False
        elif ch == '"':
            en_texto = True
        elif ch == "(":
            nivel += 1
        elif ch == ")":
            nivel -= 1
            if nivel == 0:
                return i
        i += 1
    raise ErrorPacto("falta cerrar un paréntesis")


def _sumar_interno(texto):
    """sumar(tipo.dato [donde condición]) -> __sumar("tipo", valor, condición, índice)."""
    partes = re.split(r"\s+donde\s+", texto, maxsplit=1)
    m = re.search(r"\b([^\W\d]\w*)\.", partes[0])  # el primer tipo.dato, a cualquier lado (2 * linea.precio)
    if not m:
        raise ErrorPacto('se escribe "sumar(tipo.dato)" o "sumar(tipo.dato donde condición)"')
    tipo = m.group(1)
    valor = f"lambda {tipo}: ({preparar(partes[0])[0]})"
    if len(partes) == 1:
        return f'__sumar("{tipo}", {valor})'
    condicion = f"lambda {tipo}: ({preparar(partes[1])[0]})"
    grupo = "None"
    forma = _forma_de_grupo(tipo, partes[1])
    if forma and len(forma[1]) == 1 and not forma[2]:  # una sola parte "tipo.dato == nombre [y filtro]"
        nombre, ((dato, filtro),), _ = forma
        funcion_filtro = f"lambda {tipo}: ({preparar(filtro)[0]})" if filtro else "None"
        grupo = f'("{nombre}", (("{dato}", {funcion_filtro}),), None)'
    return f'__sumar("{tipo}", {valor}, {condicion}, {grupo})'


def preparar(expr):
    """Convierte contar(tipo donde condición) y sumar(tipo.dato donde condición) a su forma
    interna. Devuelve (código, texto_sin_contar)."""
    codigo, sin_contar, resto = "", "", expr
    while True:
        m = re.search(r"\b(contar|sumar)\s*\(", resto)
        if not m:
            return codigo + resto, sin_contar + resto
        fin = _cierre(resto, m.end())
        if m.group(1) == "sumar":
            codigo += resto[: m.start()] + _sumar_interno(resto[m.end():fin])
            sin_contar += resto[: m.start()] + "0"
            resto = resto[fin + 1 :]
            continue
        partes = re.split(r"\s+donde\s+", resto[m.end():fin], maxsplit=1)
        tipo = partes[0].strip()
        if not re.fullmatch(r"\w+", tipo):
            raise ErrorPacto('se escribe "contar(tipo)" o "contar(tipo donde condición)"')
        if len(partes) == 2:
            # Forma "tipo.dato == nombre" (ej. libro.prestado_a == socio): se puede contar con un
            # índice agrupado por el valor del dato, sin revisar cada hecho
            grupo = ""
            forma = _forma_de_grupo(tipo, partes[1])
            if forma:
                nombre, del_de_afuera, generales = forma

                def funcion(texto):
                    return f"lambda {tipo}: ({preparar(texto)[0]})" if texto else "None"
                lista = ", ".join(f'("{dato}", {funcion(filtro)})' for dato, filtro in del_de_afuera)
                general = funcion(" o ".join(f"({g})" for g in generales))
                grupo = f', ("{nombre}", ({lista},), {general})'
            elif rango := _forma_de_rango(tipo, partes[1]):
                dato, op, umbral, filtro = rango
                funcion_filtro = f"lambda {tipo}: ({preparar(filtro)[0]})" if filtro else "None"
                grupo = f', ("rango", "{dato}", "{op}", lambda: ({preparar(umbral)[0]}), {funcion_filtro})'
            interno = f'__contar("{tipo}", lambda {tipo}: ({preparar(partes[1])[0]}){grupo})'
        else:
            interno = f'__contar("{tipo}")'
        codigo += resto[: m.start()] + interno
        sin_contar += resto[: m.start()] + "0"
        resto = resto[fin + 1 :]


def _separar(texto, palabra):
    """Separa una condición en sus partes unidas por "y" u "o" (fuera de paréntesis y comillas)."""
    partes, actual, nivel = [], "", 0
    for trozo in _partes(texto):
        if trozo.startswith('"'):
            actual += trozo
            continue
        i = 0
        while i < len(trozo):
            c = trozo[i]
            if c in "([{":
                nivel += 1
            elif c in ")]}":
                nivel -= 1
            antes_libre = i == 0 or not (trozo[i - 1].isalnum() or trozo[i - 1] == "_")
            if nivel == 0 and antes_libre and re.match(rf"{palabra}\b", trozo[i:]):
                partes.append(actual)
                actual, i = "", i + len(palabra)
                continue
            actual += c
            i += 1
    partes.append(actual)
    return [p.strip() for p in partes]


_OPERADORES = (">=", "<=", "==", "!=", ">", "<")


def _comparacion(texto):
    """ "p.cantidad >= n + 1" -> ("p.cantidad", ">=", "n + 1") si tiene una sola comparación
    fuera de paréntesis y comillas; si no, None. Sirve para mostrar el valor de cada lado."""
    hallados, nivel, pos = [], 0, 0
    for k, trozo in enumerate(_partes(texto)):
        if k % 2 == 0:
            i = 0
            while i < len(trozo):
                c = trozo[i]
                if c in "([{":
                    nivel += 1
                elif c in ")]}":
                    nivel -= 1
                elif nivel == 0 and (op := next((o for o in _OPERADORES if trozo.startswith(o, i)), None)):
                    hallados.append((pos + i, op))
                    i += len(op)
                    continue
                i += 1
        pos += len(trozo)
    if len(hallados) != 1:
        return None
    i, op = hallados[0]
    izq, der = texto[:i].strip(), texto[i + len(op):].strip()
    return (izq, op, der) if izq and der else None


def _cambiar_nombres(texto, nombres):
    partes = _partes(texto)
    for i in range(0, len(partes), 2):
        partes[i] = re.sub(r"(?<!\.)\b\w+\b", lambda m: nombres.get(m.group(0), m.group(0)), partes[i])
    return "".join(partes)


def _con_nombres(texto, nombres):
    """Cambia los nombres locales por el hecho al que se refieren (producto -> p1), fuera de los
    textos y de contar(...)/sumar(...), donde ese nombre puede ser otro hecho."""
    if not nombres:
        return texto
    salida, resto = "", texto
    while m := re.search(r"\b(contar|sumar)\s*\(", resto):
        fin = _cierre(resto, m.end())
        salida += _cambiar_nombres(resto[:m.start()], nombres) + resto[m.start():fin + 1]
        resto = resto[fin + 1:]
    return salida + _cambiar_nombres(resto, nombres)


def _quitar_parentesis(texto):
    """ "(a y b)" -> "a y b", solo si los paréntesis de fuera envuelven todo."""
    texto = texto.strip()
    while texto.startswith("(") and _cierre(texto, 1) == len(texto) - 1:
        texto = texto[1:-1].strip()
    return texto


def _menciona(nombre, texto):
    return re.search(rf"\b{nombre}\b", re.sub(_TEXTO, '""', texto)) is not None


def _forma_de_grupo(tipo, condicion):
    """Reconoce condiciones que se pueden contar con índices agrupados:
    partes unidas por "o", donde cada parte es
      - "del registro de afuera": tipo.dato == nombre, quizá con más partes unidas por "y"
        que no mencionan a nombre (ej. libro.prestado_a == socio y no libro.danado), o
      - "general": no menciona a nombre (ej. libro.destacado).
    Todas las partes "de afuera" deben usar el mismo nombre y debe haber al menos una.
    Devuelve (nombre, [(dato, filtro o None)], [generales]) o None."""
    disyuntos = [_quitar_parentesis(d) for d in _separar(condicion, "o")]
    if any(not d for d in disyuntos):
        return None
    elegido, partes, generales = None, [], []
    for d in disyuntos:
        encontrado = None
        conjuntos = [_quitar_parentesis(c) for c in _separar(d, "y")]
        for k, c in enumerate(conjuntos):
            dato = nombre = None
            if m := re.fullmatch(rf"{tipo}\.(\w+)\s*==\s*([^\W\d]\w*)", c):
                dato, nombre = m.groups()
            elif m := re.fullmatch(rf"([^\W\d]\w*)\s*==\s*{tipo}\.(\w+)", c):
                nombre, dato = m.groups()
            if not nombre or nombre in PALABRAS or nombre in FUNCIONES or nombre == tipo:
                continue
            if elegido and nombre != elegido:
                continue
            otras = conjuntos[:k] + conjuntos[k + 1:]
            if any(not o for o in otras) or _menciona(nombre, " ".join(otras)):
                continue
            encontrado = (nombre, dato, " y ".join(f"({o})" for o in otras))
            break
        if encontrado:
            elegido = encontrado[0]
            partes.append((encontrado[1], encontrado[2]))
        else:
            generales.append(d)
    if not elegido or any(_menciona(elegido, g) for g in generales):
        return None
    return elegido, partes, generales


_VOLTEAR = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}


def _forma_de_rango(tipo, condicion):
    """Reconoce "tipo.dato OP umbral [y filtro]", con OP en < <= > >= (o al revés: umbral OP
    tipo.dato). El umbral no menciona al tipo (ej. socio.limite * 2). Devuelve
    (dato, OP, texto del umbral, texto del filtro) o None."""
    if len(_separar(condicion, "o")) > 1:
        return None
    conjuntos = [_quitar_parentesis(c) for c in _separar(condicion, "y")]
    for k, c in enumerate(conjuntos):
        dato = op = umbral = None
        if m := re.fullmatch(rf"{tipo}\.(\w+)\s*(<=|>=|<|>)(?!=)\s*(.+)", c):
            dato, op, umbral = m.groups()
        elif m := re.fullmatch(rf"(.+?)\s*(<=|>=|<|>)(?!=)\s*{tipo}\.(\w+)", c):
            umbral, op, dato = m.groups()
            op = _VOLTEAR[op]
        if not dato or _menciona(tipo, umbral) or re.search(r"[<>=!]", re.sub(_TEXTO, '""', umbral)):
            continue
        otras = conjuntos[:k] + conjuntos[k + 1:]
        if any(not o for o in otras):
            continue
        return dato, op, umbral, " y ".join(f"({o})" for o in otras)
    return None


def _cuentas_con_donde(expr):
    """Las cuentas "contar(tipo donde ...)" y "sumar(tipo.dato donde ...)" de una expresión:
    [(clase, texto completo, tipo, condición)]. Solo las de afuera (no las que van dentro de otra)."""
    hallados, resto = [], expr
    while m := re.search(r"\b(contar|sumar)\s*\(", resto):
        try:
            fin = _cierre(resto, m.end())
        except ErrorPacto:
            break
        partes = re.split(r"\s+donde\s+", resto[m.end():fin], maxsplit=1)
        if len(partes) == 2 and (t := re.match(r"\s*([^\W\d]\w*)", partes[0])):
            hallados.append((m.group(1), resto[m.start():fin + 1], t.group(1), partes[1].strip()))
        resto = resto[fin + 1:]
    return hallados


def _sugerencia_de_indice(clase, tipo, condicion, de_afuera):
    """Cómo escribir una cuenta para que tenga índice (para el aviso de cuentas lentas)."""
    if clase == "sumar":
        return (f'sumar solo es rápida con una parte "{tipo}.dato == {de_afuera}" (y filtros unidos '
                f'con "y" que no hablan de {de_afuera})')
    if len(_separar(condicion, "o")) > 1:
        return (f'con "o", cada parte que habla de {de_afuera} debe ser "{tipo}.dato == {de_afuera}". '
                f'Si las partes no se pisan, puedes contarlas por separado y sumarlas')
    for c in (_quitar_parentesis(c) for c in _separar(condicion, "y")):
        m = re.fullmatch(r"(.+?)\s*(<=|>=|<|>)(?!=)\s*(.+)", c)
        if not m:
            continue
        izq, op, der = m.group(1).strip(), m.group(2), m.group(3).strip()
        if _menciona(tipo, der) and not _menciona(tipo, izq):
            izq, op, der = der, _VOLTEAR[op], izq
        if _menciona(tipo, izq) and not _menciona(de_afuera, izq) and not re.fullmatch(rf"{tipo}\.\w+", izq):
            return (f'calcula un dato con esa cuenta (ej. "{tipo}.valor es {izq}") y compara con '
                    f'él: "{tipo}.valor {op} {der}"')
    return (f'solo son rápidas "{tipo}.dato == {de_afuera}" (con "y" u "o") y "{tipo}.dato > '
            f'{de_afuera}.dato" (con < <= > >=, unidas con "y")')


def _ahora():
    """La hora para el historial y la auditoría. Con PACTO_AHORA sigue el mismo reloj fijo que
    "hoy" y "ahora" (así las pruebas no dependen de la hora real)."""
    fijo = os.environ.get("PACTO_AHORA")
    if fijo:
        valor = _a_fecha(fijo)
        if not isinstance(valor, dt.datetime):
            valor = dt.datetime.combine(valor, dt.time())
        return valor.strftime("%Y-%m-%dT%H:%M:%S")
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _fecha(iso):
    """ "2026-11-20T18:30:05" -> "20/11/2026 18:30" """
    try:
        return time.strftime("%d/%m/%Y %H:%M", time.strptime(iso, "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return str(iso)


def _leer_accion(texto, linea):
    """La acción de un permiso: "ampliar_cupo", "crear clase", "cambiar empleado.rol"..."""
    texto = texto.strip()
    if m := re.fullmatch(r"(crear|eliminar)\s+(\w+)", texto):
        return (m.group(1), m.group(2))
    if m := re.fullmatch(r"cambiar\s+(\w+)(?:\.(\w+))?", texto):
        return ("cambiar", m.group(1), m.group(2))
    if m := re.fullmatch(r"ver\s+(\w+)(?:\.(\w+))?", texto):  # quién puede leer (la API)
        return ("ver", m.group(1), m.group(2))
    if m := re.fullmatch(r"recibir avisos de\s+(\w+)", texto):  # quién recibe los avisos de otro
        return ("recibir", m.group(1))
    if texto == "entrar":  # quién puede entrar (y seguir dentro): "entrar solo si usuario.activo"
        return ("entrar", None)
    if texto == "descubrir":  # quién recibe lo que Pacto descubre en los datos (la API y sus avisos)
        return ("descubrir", None)
    if re.fullmatch(r"\w+", texto):
        return ("suceso", texto)
    raise ErrorPacto(f'línea {linea}: después de "siempre" va un suceso, "crear tipo", '
                     f'"cambiar tipo[.dato]", "eliminar tipo", "ver tipo[.dato]", '
                     f'"recibir avisos de tipo", "entrar" o "descubrir", y luego "solo si condición"')


def _partir_en(texto, signo):
    """Parte el texto en el primer "signo" que esté fuera de comillas y paréntesis."""
    nivel, en_texto, i = 0, False, 0
    while i < len(texto):
        c = texto[i]
        if en_texto:
            if c == "\\":
                i += 1
            elif c == '"':
                en_texto = False
        elif c == '"':
            en_texto = True
        elif c in "([{":
            nivel += 1
        elif c in ")]}":
            nivel -= 1
        elif c == signo and nivel == 0:
            return texto[:i].strip(), texto[i + 1:].strip()
        i += 1
    return None


def _pedir_clave(texto):
    """Pide una clave sin mostrarla. Si la entrada no es una terminal (ej. pruebas), lee una línea."""
    if sys.stdin.isatty():
        import getpass
        return getpass.getpass(texto)
    print(texto, end="", flush=True)
    linea = sys.stdin.readline()
    print()
    return linea.rstrip("\n")


# ---------- lector propio de expresiones ----------
# Pacto lee sus expresiones por sí mismo (no usa eval): el texto se convierte en un árbol de
# tuplas (leer_expresion) y el árbol en funciones de Python (Pacto._compilar), que se guardan.
#
# Nodos: ("num", v) ("texto", s) ("logico", v) ("nombre", n) ("dato", nodo, n)
#        ("llamada", nombre, [args], [(nombre, valor)]) ("indice", nodo, i) ("lista", [..])
#        ("tupla", [..]) ("menos", x) ("mas", x) ("no", x) ("bin", op, a, b)
#        ("comparar", [a, b, ...], [op, ...]) ("y", [..]) ("o", [..]) ("si", valor, condicion, otro)
#        ("contar", tipo, condicion|None, texto de la condición|None)
#        ("sumar", tipo, valor, condicion|None, texto de la condición|None)
# No se pueden leer datos que empiezan con "_" ni llamar a algo que no sea una función por su
# nombre (redondear(x, 2) sí; texto.upper() no): así una expresión no llega a las partes
# internas de Python.

_FICHAS = re.compile(r"""
    (?P<espacio>\s+)
  | (?P<num>\d+\.\d+|\d+)
  | (?P<texto>"(?:[^"\\]|\\.)*")
  | (?P<signo>\*\*|//|==|!=|<=|>=|[-+*/%<>()\[\],.=])
  | (?P<nombre>[^\W\d]\w*)
""", re.VERBOSE)

_ESCAPES = {"\\": "\\", '"': '"', "n": "\n", "t": "\t", "r": "\r", "'": "'", "0": "\0"}


def _leer_texto(ficha):
    """El valor de "un texto": las barras se leen como en Python (\\n, \\", \\\\)."""
    cuerpo, salida, i = ficha[1:-1], [], 0
    while i < len(cuerpo):
        c = cuerpo[i]
        if c == "\\" and i + 1 < len(cuerpo):
            siguiente = cuerpo[i + 1]
            salida.append(_ESCAPES.get(siguiente, "\\" + siguiente))
            i += 2
        else:
            salida.append(c)
            i += 1
    return "".join(salida)


def _fichas(texto):
    """[(clase, valor, dónde empieza)], y al final ("fin", "", largo)."""
    fichas, i = [], 0
    while i < len(texto):
        m = _FICHAS.match(texto, i)
        if not m:
            raise ErrorPacto(f"no entiendo «{texto[i:i + 10]}» en «{texto}»")
        if m.lastgroup != "espacio":
            fichas.append((m.lastgroup, m.group(), i))
        i = m.end()
    fichas.append(("fin", "", len(texto)))
    return fichas


_COMPARACIONES = {"==", "!=", "<", ">", "<=", ">="}
_VACIO = {}  # los nombres atados de una expresión de afuera (ninguno); nunca se modifica


class _Lector:
    """Lector de expresiones: descenso recursivo, con la misma precedencia que tenía eval."""

    def __init__(self, texto):
        self.texto, self.fichas, self.i = texto, _fichas(texto), 0

    def ver(self, k=0):
        return self.fichas[self.i + k]

    def es(self, valor, k=0):
        clase, v, _ = self.fichas[self.i + k]
        return v == valor and clase in ("signo", "nombre")

    def tomar(self):
        ficha = self.fichas[self.i]
        self.i += 1
        return ficha

    def esperar(self, valor):
        if not self.es(valor):
            raise ErrorPacto(f"en «{self.texto}» esperaba «{valor}» y encontré «{self.ver()[1] or 'el final'}»")
        self.tomar()

    def todo(self):
        nodo = self.expresion()
        if self.ver()[0] != "fin":
            raise ErrorPacto(f"en «{self.texto}» sobra «{self.ver()[1]}»")
        return nodo

    def expresion(self):  # valor si condición sino otro
        valor = self.o()
        if self.es("si"):
            self.tomar()
            condicion = self.o()
            self.esperar("sino")
            return ("si", valor, condicion, self.expresion())
        return valor

    def o(self):
        partes = [self.y()]
        while self.es("o"):
            self.tomar()
            partes.append(self.y())
        return partes[0] if len(partes) == 1 else ("o", partes)

    def y(self):
        partes = [self.no()]
        while self.es("y"):
            self.tomar()
            partes.append(self.no())
        return partes[0] if len(partes) == 1 else ("y", partes)

    def no(self):
        if self.es("no"):
            self.tomar()
            return ("no", self.no())
        return self.comparar()

    def comparar(self):
        lados, ops = [self.suma()], []
        while True:
            if self.ver()[0] == "signo" and self.ver()[1] in _COMPARACIONES:
                ops.append(self.tomar()[1])
            elif self.es("en"):
                self.tomar()
                ops.append("en")
            elif self.es("no") and self.es("en", 1):
                self.i += 2
                ops.append("no en")
            else:
                break
            lados.append(self.suma())
        return lados[0] if not ops else ("comparar", lados, ops)

    def suma(self):
        nodo = self.producto()
        while self.es("+") or self.es("-"):
            nodo = ("bin", self.tomar()[1], nodo, self.producto())
        return nodo

    def producto(self):
        nodo = self.unario()
        while any(self.es(s) for s in ("*", "/", "//", "%")):
            nodo = ("bin", self.tomar()[1], nodo, self.unario())
        return nodo

    def unario(self):
        if self.es("-"):
            self.tomar()
            return ("menos", self.unario())
        if self.es("+"):
            self.tomar()
            return ("mas", self.unario())
        return self.potencia()

    def potencia(self):
        nodo = self.primario()
        if self.es("**"):
            self.tomar()
            return ("bin", "**", nodo, self.unario())
        return nodo

    def primario(self):
        nodo = self.atomo()
        while True:
            if self.es("."):
                self.tomar()
                clase, nombre, _ = self.tomar()
                if clase != "nombre":
                    raise ErrorPacto(f"en «{self.texto}» después de «.» va el nombre de un dato")
                if nombre.startswith("_"):
                    raise ErrorPacto(f"en «{self.texto}» no se puede leer «{nombre}»: "
                                     f"en Pacto ningún dato empieza con _")
                nodo = ("dato", nodo, nombre)
            elif self.es("("):
                if nodo[0] != "nombre":
                    quien = f"«{nodo[2]}»" if nodo[0] == "dato" else "eso"
                    raise ErrorPacto(f"en «{self.texto}» no se puede llamar a {quien}: en Pacto solo se "
                                     f"llaman funciones por su nombre, como redondear(x, 2)")
                self.tomar()
                args, nombrados = self.argumentos(")")
                nodo = ("llamada", nodo[1], args, nombrados)
            elif self.es("["):
                self.tomar()
                indice = self.expresion()
                self.esperar("]")
                nodo = ("indice", nodo, indice)
            else:
                return nodo

    def argumentos(self, cierre):
        args, nombrados = [], []
        while not self.es(cierre):
            if self.ver()[0] == "nombre" and self.es("=", 1):
                nombre = self.tomar()[1]
                self.tomar()
                nombrados.append((nombre, self.expresion()))
            else:
                args.append(self.expresion())
            if not self.es(","):
                break
            self.tomar()
        self.esperar(cierre)
        return args, nombrados

    def atomo(self):
        clase, v, _ = self.tomar()
        if clase == "num":
            return ("num", float(v) if "." in v else int(v))
        if clase == "texto":
            return ("texto", _leer_texto(v))
        if clase == "nombre":
            if v in ("verdadero", "falso"):
                return ("logico", v == "verdadero")
            if v in ("contar", "sumar") and self.es("("):
                return self.cuenta(v)
            if v in PALABRAS or v in ("sino", "donde"):
                raise ErrorPacto(f"en «{self.texto}» no esperaba «{v}»")
            return ("nombre", v)
        if v == "(":
            if self.es(")"):
                self.tomar()
                return ("tupla", [])
            primero = self.expresion()
            if self.es(")"):
                self.tomar()
                return primero
            items = [primero]
            while self.es(","):
                self.tomar()
                if self.es(")"):
                    break
                items.append(self.expresion())
            self.esperar(")")
            return ("tupla", items)
        if v == "[":
            items, nombrados = self.argumentos("]")
            if nombrados:
                raise ErrorPacto(f"en «{self.texto}» una lista no lleva nombre=valor")
            return ("lista", items)
        raise ErrorPacto(f"en «{self.texto}» no esperaba «{v or 'el final'}»")

    def cuenta(self, clase):
        """contar(tipo [donde condición]) y sumar(tipo.dato [donde condición]). Se guarda también
        el texto de la condición: con él se reconocen las formas que usan un índice."""
        self.esperar("(")
        if clase == "contar":
            ficha, tipo, _ = self.tomar()
            if ficha != "nombre":
                raise ErrorPacto('se escribe "contar(tipo)" o "contar(tipo donde condición)"')
            valor = None
        else:
            valor = self.expresion()
            tipo = _primer_nombre(valor)
            if tipo is None:
                raise ErrorPacto('se escribe "sumar(tipo.dato)" o "sumar(tipo.dato donde condición)"')
        condicion = texto = None
        if self.es("donde"):
            self.tomar()
            inicio = self.ver()[2]
            condicion = self.expresion()
            texto = self.texto[inicio:self.ver()[2]].strip()
        self.esperar(")")
        if clase == "contar":
            return ("contar", tipo, condicion, texto)
        return ("sumar", tipo, valor, condicion, texto)


def _primer_nombre(nodo):
    """El tipo de sumar(linea.unidades * linea.precio): el primer nombre, si va seguido de un dato."""
    if nodo[0] == "bin":  # 2 * linea.precio o linea.precio * 2: el primer lado que lo tenga
        return _primer_nombre(nodo[2]) or _primer_nombre(nodo[3])
    while nodo[0] in ("comparar", "y", "o", "si", "indice"):
        nodo = nodo[1][0] if nodo[0] in ("comparar", "y", "o") else nodo[1]
        if nodo[0] == "bin":
            return _primer_nombre(nodo)
    if nodo[0] != "dato":
        return None
    while nodo[1][0] == "dato":
        nodo = nodo[1]
    return nodo[1][1] if nodo[1][0] == "nombre" else None


def leer_expresion(texto):
    """El árbol de una expresión de Pacto."""
    return _Lector(texto).todo()


def _no_contiene(a, b):
    return a not in b


_OPERACIONES = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv,
    "//": operator.floordiv, "%": operator.mod, "**": operator.pow,
    "==": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt, "<=": operator.le,
    ">=": operator.ge, "en": lambda a, b: a in b, "no en": _no_contiene,
}


class _Funcion:
    """Una expresión ya compilada. "clave" la identifica en las cuentas guardadas (como el código
    de una lambda) y "nombres" son los que usa (para saber si depende de "hoy", "actor"...)."""
    __slots__ = ("f", "clave", "nombres")

    def __init__(self, f, clave, nombres):
        self.f, self.clave, self.nombres = f, clave, frozenset(nombres)

    def __call__(self, *args):
        return self.f(*args)

    def __eq__(self, otra):  # la misma expresión (se arma una _Funcion nueva en cada cuenta)
        return isinstance(otra, _Funcion) and otra.clave == self.clave

    def __hash__(self):
        return hash(self.clave)


def _codigo_de(f):
    """Lo que identifica a una función en las cuentas guardadas: su clave, o su código (las
    lambdas de los sucesos)."""
    return f.clave if isinstance(f, _Funcion) else f.__code__


# Para revisar tipos al cargar: un valor de muestra de cada tipo, cómo se nombra cada uno y qué
# reciben las funciones de Pacto
class _Muestra:
    """Un hecho, para probar operaciones al cargar (no se suma ni se compara con <)."""


def _muestra(t):
    if isinstance(t, tuple):
        return _Muestra()
    return {"numero": 2, "texto": "a", "sino": True, "fecha": dt.date(2026, 1, 1),
            "momento": dt.datetime(2026, 1, 1, 8, 0), "dias": dt.timedelta(days=1), "lista": []}[t]


_DESCRIBIR = {"numero": "un número", "texto": "un texto", "sino": "un sí/no", "fecha": "una fecha",
              "momento": "un momento (fecha y hora)", "dias": "una cantidad de días", "lista": "una lista"}


def _DESCRIBIR_T(t):
    if isinstance(t, tuple):
        return f"un hecho de tipo {t[1]}" if t[0] == "hecho" else f"el hecho {t[1]}"
    return _DESCRIBIR[t]


_NUMERICO = ("numero", "sino")
_DE_TIEMPO = ("fecha", "momento")
_FIRMAS = {  # nombre: ({"cuantos": cantidades de datos, "datos": tipos de cada uno}, lo que da)
    "largo": ({"cuantos": {1}, "datos": [("texto", "lista")]}, "numero"),
    "suma": ({"cuantos": {1}, "datos": [("lista",)]}, "numero"),
    "redondear": ({"cuantos": {1, 2}, "datos": [_NUMERICO]}, "numero"),
    "absoluto": ({"cuantos": {1}, "datos": [_NUMERICO + ("dias",)]}, None),
    "minimo": ({"cuantos": set(range(1, 50)), "datos": [None]}, None),
    "maximo": ({"cuantos": set(range(1, 50)), "datos": [None]}, None),
    "fecha": ({"cuantos": {1}, "datos": [("texto",)]}, None),
    "dias": ({"cuantos": {1}, "datos": [_NUMERICO]}, "dias"),
    "dia": ({"cuantos": {1}, "datos": [_DE_TIEMPO]}, "fecha"),
    "dias_entre": ({"cuantos": {2}, "datos": [_DE_TIEMPO]}, "numero"),
    "mes": ({"cuantos": {1}, "datos": [_DE_TIEMPO]}, "texto"),
}


def _escrito(nodo):
    """Cómo se escribe un nodo (para los mensajes)."""
    clase = nodo[0]
    if clase == "num":
        return formato(nodo[1])
    if clase == "texto":
        return '"' + nodo[1] + '"'
    if clase == "logico":
        return "verdadero" if nodo[1] else "falso"
    if clase == "nombre":
        return nodo[1]
    if clase == "dato":
        return f"{_escrito(nodo[1])}.{nodo[2]}"
    if clase == "llamada":
        partes = [_escrito(x) for x in nodo[2]] + [f"{k}={_escrito(v)}" for k, v in nodo[3]]
        return f"{nodo[1]}({', '.join(partes)})"
    if clase == "bin":
        return f"{_escrito(nodo[2])} {nodo[1]} {_escrito(nodo[3])}"
    if clase == "comparar":
        texto = _escrito(nodo[1][0])
        for op, x in zip(nodo[2], nodo[1][1:]):
            texto += f" {op} {_escrito(x)}"
        return texto
    if clase in ("y", "o"):
        return f" {clase} ".join(_escrito(x) for x in nodo[1])
    if clase == "no":
        return f"no {_escrito(nodo[1])}"
    if clase in ("menos", "mas"):
        return ("-" if clase == "menos" else "+") + _escrito(nodo[1])
    if clase == "si":
        return f"{_escrito(nodo[1])} si {_escrito(nodo[2])} sino {_escrito(nodo[3])}"
    if clase in ("lista", "tupla"):
        dentro = ", ".join(_escrito(x) for x in nodo[1])
        return f"[{dentro}]" if clase == "lista" else f"({dentro})"
    if clase == "indice":
        return f"{_escrito(nodo[1])}[{_escrito(nodo[2])}]"
    if clase == "contar":
        return f"contar({nodo[1]}" + (f" donde {nodo[3]})" if nodo[3] else ")")
    if clase == "sumar":
        return f"sumar({_escrito(nodo[2])}" + (f" donde {nodo[4]})" if nodo[4] else ")")
    return "…"


def _separar_comas(texto):
    """Separa por comas que no estén dentro de comillas, paréntesis o corchetes."""
    partes, actual, nivel = [], "", 0
    for trozo in _partes(texto):
        if trozo.startswith('"'):
            actual += trozo
            continue
        for c in trozo:
            if c in "([{":
                nivel += 1
            elif c in ")]}":
                nivel -= 1
            if c == "," and nivel == 0:
                partes.append(actual)
                actual = ""
            else:
                actual += c
    partes.append(actual)
    return partes


_CLASES = {"str": "un texto", "int": "un número", "float": "un número", "bool": "un sí/no",
           "NoneType": "nada", "list": "una lista", "date": "una fecha", "datetime": "un momento",
           "timedelta": "días", "Objeto": "un hecho", "dict": "un dato raro"}


def _no_encajan(e, expr, local):
    """ "'>' not supported between instances of 'str' and 'int'" -> en español, con el hecho y el
    dato que lo causan (ej. "p2.costo es el texto "caro""). None si no es de esa forma."""
    texto = str(e)
    if m := re.search(r"'(.+?)' not supported between instances of '(\w+)' and '(\w+)'", texto):
        op, a, b = m.groups()
    elif m := re.search(r"unsupported operand type\(s\) for (.+?): '(\w+)' and '(\w+)'", texto):
        op, a, b = m.groups()
    elif m := re.search(r'can only concatenate str \(not "(\w+)"\) to str', texto):
        op, a, b = "+", "str", m.group(1)
    else:
        return None
    clase = lambda t: _CLASES.get(t, t)
    frase = f"no se puede usar {op} entre {clase(a)} y {clase(b)}"
    pistas = []
    for nombre, obj in (local or {}).items():
        if not isinstance(obj, Objeto):
            continue
        for dato in dict.fromkeys(re.findall(rf"\b{nombre}\.(\w+)", re.sub(_TEXTO, '""', expr))):
            v = obj._campos.get(dato)
            if type(v).__name__ in (a, b) and not (dato in obj._secretos):
                pistas.append(f"{obj._nombre}.{dato} es {clase(type(v).__name__)} ({formato(v)})")
    return frase + (": " + ", ".join(pistas) if pistas else "")


def explicar(e, linea):
    """Traduce un error interno a un mensaje entendible."""
    donde = _en(linea)
    if isinstance(e, ErrorPacto):
        return f"{donde}{e}"
    if isinstance(e, NameError) and "'actor'" in str(e):
        return f'{donde}esto usa "actor" (quien da la orden), y nadie entró: usa "entrar nombre"'
    if isinstance(e, NameError):
        m = re.search(r"'(\w+)'", str(e))
        return f'{donde}no conozco el nombre "{m.group(1) if m else "?"}"'
    if isinstance(e, ZeroDivisionError):
        return f"{donde}no se puede dividir entre cero"
    if isinstance(e, SyntaxError):
        return f"{donde}no entiendo cómo está escrito esto"
    if isinstance(e, TypeError):
        if "unexpected keyword" in str(e) or "positional" in str(e):
            return f"{donde}los datos están mal escritos"
        return f"{donde}los tipos de datos no encajan ({e})"
    return f"{donde}{e}"


class Objeto:
    """Un hecho: un grupo de datos con nombre. Si viene de un tipo, solo acepta sus datos."""

    lector = None        # si es un conjunto, anota cada dato que se lee (para saber dependencias)
    lector_tipos = None  # si es un conjunto, anota cada tipo que se cuenta con contar()
    lector_cuentas = None  # si es un conjunto, anota cada cuenta guardada que se usa (contar ... donde)
    al_tocar = None      # si es una función, avisa al motor antes de que un dato pueda cambiar

    def __init__(self, nombre, tipo=None, permitidos=None, secretos=frozenset()):
        object.__setattr__(self, "_nombre", nombre)
        object.__setattr__(self, "_tipo", tipo)
        object.__setattr__(self, "_permitidos", permitidos)
        object.__setattr__(self, "_secretos", secretos)  # datos que guardan una clave
        object.__setattr__(self, "_campos", {})
        object.__setattr__(self, "_orden", next(_ORDEN))  # para mostrar todo en orden de creación

    def __getattr__(self, clave):
        if clave.startswith("__"):
            raise AttributeError(clave)
        campos = object.__getattribute__(self, "_campos")
        if Objeto.lector is not None:  # se anota aunque falte: así se sabe que hay que volver a mirar
            Objeto.lector.add((self._nombre, clave))
        if clave in object.__getattribute__(self, "_secretos") or isinstance(campos.get(clave), Secreto):
            raise ErrorPacto(f'"{self._nombre}.{clave}" es secreta: las reglas y los sucesos no pueden leerla')
        if clave not in campos:
            raise ErrorPacto(f'"{self._nombre}" no tiene el dato "{clave}"')
        valor = campos[clave]
        if Objeto.al_tocar is not None and isinstance(valor, (list, dict)):
            Objeto.al_tocar(self, clave)  # una lista se puede cambiar por dentro (ej. agregar)
        return valor

    def __deepcopy__(self, memo):
        return self  # un hecho dentro de otro es una referencia, no se duplica

    def __copy__(self):
        return self

    def __setattr__(self, clave, valor):
        if self._permitidos is not None and clave not in self._permitidos:
            raise ErrorPacto(f'un {self._tipo} no tiene el dato "{clave}"')
        if clave in self._secretos and not isinstance(valor, Secreto):
            raise ErrorPacto(f'"{self._nombre}.{clave}" es secreta: se pone al crear, con cambiar o con "poner clave"')
        if Objeto.al_tocar is not None:
            Objeto.al_tocar(self, clave)
        self._campos[clave] = valor


class Secreto:
    """Una clave guardada solo como huella (scrypt con sal aleatoria). Nunca se muestra."""

    __slots__ = ("huella",)
    TAPADO = "••••"

    def __init__(self, huella):
        self.huella = huella

    @staticmethod
    def de_clave(clave):
        """Crea la huella de una clave nueva."""
        if not isinstance(clave, str):
            raise ErrorPacto("una clave tiene que ser un texto")
        if len(clave) < 8:
            raise ErrorPacto("la clave debe tener al menos 8 caracteres")
        if len(clave) > 256:
            raise ErrorPacto("la clave es demasiado larga (máximo 256 caracteres)")
        return Secreto(_huella(clave, os.urandom(16)))

    def coincide(self, clave):
        try:
            metodo, *partes = self.huella.split("$")
            sal = bytes.fromhex(partes[-2])
            return hmac.compare_digest(_huella(clave, sal, metodo, partes[:-2]), self.huella)
        except (ValueError, IndexError):
            return False

    def __eq__(self, otro):
        return isinstance(otro, Secreto) and otro.huella == self.huella

    def __hash__(self):
        return hash(self.huella)

    def __repr__(self):
        return Secreto.TAPADO

    __str__ = __repr__

    def __deepcopy__(self, memo):
        return self


def _huella(clave, sal, metodo=None, parametros=None):
    """scrypt (n=2**14, r=8, p=1) si está disponible; si no, pbkdf2 con sha256."""
    datos = clave.encode("utf-8")
    if metodo in (None, "scrypt") and hasattr(hashlib, "scrypt"):
        n, r, p = (int(x) for x in parametros) if parametros else (2 ** 14, 8, 1)
        try:
            h = hashlib.scrypt(datos, salt=sal, n=n, r=r, p=p, dklen=32)
            return f"scrypt${n}${r}${p}${sal.hex()}${h.hex()}"
        except ValueError:
            if metodo == "scrypt":
                raise
    vueltas = int(parametros[0]) if parametros else 600_000
    h = hashlib.pbkdf2_hmac("sha256", datos, sal, vueltas)
    return f"pbkdf2${vueltas}${sal.hex()}${h.hex()}"


_HUELLA_FALSA = Secreto(_huella("x" * 12, b"\0" * 16))  # para no delatar si un usuario existe


_ORDEN = itertools.count()


def _nombres_usados(codigo):
    """Nombres que usa una expresión compilada, o un código de Python (las lambdas de los sucesos),
    incluidas las funciones que tiene dentro."""
    if isinstance(codigo, _Funcion):
        return set(codigo.nombres)
    if hasattr(codigo, "__code__"):
        codigo = codigo.__code__
    nombres = set(codigo.co_names)
    for c in codigo.co_consts:
        if hasattr(c, "co_names"):
            nombres |= _nombres_usados(c)
    return nombres


def _siempre(_):
    return True


def _numero_para_sumar(v):
    """sumar solo suma números (sí/no cuenta como 1/0, igual que en Python)."""
    if isinstance(v, (int, float)):
        return v
    raise ErrorPacto(f"sumar solo suma números, y {formato(v)} no lo es")


def _sumar_numeros(valores):
    """Suma exacta: enteros con sum(); si hay decimales, math.fsum (no acumula errores)."""
    valores = [_numero_para_sumar(v) for v in valores]
    return math.fsum(valores) if any(isinstance(v, float) for v in valores) else sum(valores)


def _mismo_valor(a, b):
    return a is b or (a == b and type(a) is type(b))


def _igual_para_el_lector(a, b):
    """Lo mismo, del mismo tipo (1 no es 1.0 ni verdadero), también dentro de listas y tuplas."""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return type(a) is type(b) and len(a) == len(b) and all(map(_igual_para_el_lector, a, b))
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a is b or (type(a) is type(b) and a == b)


def _normal(texto):
    """Para buscar: sin tildes ni mayúsculas ("Café" -> "cafe")."""
    return "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn").lower()


def _clave_de_orden(v, nombre_de):
    """Cómo se ordena un valor en JSON: números, textos (sin tildes ni mayúsculas; un hecho por su
    nombre), sí/no, fechas y listas, en ese orden si se mezclan."""
    if isinstance(v, bool):
        return (2, v)
    if isinstance(v, (int, float)):
        return (0, v)
    if isinstance(v, str):
        return (1, _normal(v))
    if isinstance(v, dict):
        if "hecho" in v:
            return (1, _normal(nombre_de(v["hecho"])))
        if "dias" in v:
            return (0, v["dias"])
        return (3, str(v.get("momento") or v.get("fecha") or ""))
    return (4, len(v) if isinstance(v, list) else 0)


def _mismo_numero(a, b):
    return a is b or (a is not None and b is not None and a == b and type(a) is type(b))


def _se_puede_agrupar(v):
    """Un valor sirve para un índice si se puede usar como clave (listas no)."""
    try:
        hash(v)
        return True
    except TypeError:
        return False
_FALTA = object()  # marca "no había nada" (distinto de cualquier valor)
_RARO = object()   # en un índice ordenado: el dato no es un número


class Diario:
    """Lo que toca una orden mientras se ejecuta: sirve para deshacerla,
    para mostrar qué cambió y para revisar solo lo afectado."""

    def __init__(self, completo):
        self.hechos = {}       # nombre -> (objeto, copia de sus datos antes; None si es nuevo)
        # lo que cambió: ("c", hecho, dato); ("t", tipo) si se creó o eliminó uno de ese tipo;
        # ("n", hecho) creado; ("b", hecho) eliminado; ("k", cuenta) si cambió el total de una cuenta
        self.sucios = set()
        self.cola = []         # avisos pendientes para los cálculos
        self.cola_cuentas = []  # avisos pendientes para las cuentas guardadas
        self.creados, self.borrados = set(), set()
        self.origen = set()    # claves del origen que cambiaron
        self.errores = {}      # hechos que una cuenta o un índice no pudo revisar (se reintentan al final,
                               # en el orden en que fallaron: así el mensaje es siempre el mismo)
        self.deshacer = []     # funciones que deshacen cada paso, en orden
        self.completo = completo  # True: esta orden recalcula todo desde cero

    def marcar(self, cosa):
        # Se avisa cada vez, aunque ya se haya avisado: un dato puede cambiar dos veces en una orden
        self.sucios.add(cosa)
        self.cola.append(cosa)
        self.cola_cuentas.append(cosa)


class Extension:
    """Una función de un archivo .py que el programa carga con: funciones "carpeta/archivo".
    Solo calcula: recibe valores (nunca un hecho, así no puede cambiar datos por detrás de los
    acuerdos) y debe devolver un valor que Pacto sepa guardar. Pacto no puede comprobar que sea
    pura (sin azar, sin hora, sin red): si no lo es, "qué pasa si" y "lograr" dejan de valer."""

    def __init__(self, nombre, funcion, archivo):
        import inspect
        self.nombre, self.funcion, self.archivo = nombre, funcion, archivo
        self.ayuda = " ".join((inspect.getdoc(funcion) or "").split())
        self.firma = inspect.signature(funcion)
        self.datos = list(self.firma.parameters)

    def __repr__(self):
        return f"{self.nombre}({', '.join(self.datos)})"

    def admite(self, cantidad):
        """None si se puede llamar con esa cantidad de datos; si no, el mensaje."""
        try:
            self.firma.bind(*range(cantidad))
            return None
        except TypeError:
            pide = len(self.datos)
            return (f'la función {self.nombre} ({self.archivo}) recibe {pide} dato{"s" if pide != 1 else ""} '
                    f'({", ".join(self.datos) or "ninguno"}), y aquí le das {cantidad}')

    def _valor(self, v, para):
        """Revisa (y copia, si es una lista) un valor que entra o sale de la función."""
        if isinstance(v, Objeto):
            if para == "entra":
                raise ErrorPacto(f'la función {self.nombre} recibe valores, no hechos: en vez de '
                                 f'{self.nombre}({v._nombre}), pásale un dato, por ejemplo {self.nombre}({v._nombre}.precio)')
            raise ErrorPacto(f"la función {self.nombre} ({self.archivo}) devolvió un hecho, y solo puede devolver valores")
        if isinstance(v, list):
            return [self._valor(x, para) for x in v]
        if isinstance(v, float) and not math.isfinite(v):
            raise ErrorPacto(f"la función {self.nombre} ({self.archivo}) dio {v}, que no es un número que Pacto pueda usar")
        if isinstance(v, (bool, int, float, str, dt.date, dt.timedelta)):
            return v
        if v is None and para == "sale":
            raise ErrorPacto(f"la función {self.nombre} ({self.archivo}) no devolvió nada (¿le falta el return?)")
        if para == "entra":
            raise ErrorPacto(f"la función {self.nombre} no puede recibir {formato(v)}")
        raise ErrorPacto(f"la función {self.nombre} ({self.archivo}) dio un valor que Pacto no sabe guardar: "
                         f"{type(v).__name__}. Puede dar números, textos, verdadero/falso, fechas o listas")

    def __call__(self, *args, **nombrados):
        args = [self._valor(a, "entra") for a in args]
        nombrados = {k: self._valor(a, "entra") for k, a in nombrados.items()}
        try:
            resultado = self.funcion(*args, **nombrados)
        except ErrorPacto:
            raise
        except Exception as e:
            raise ErrorPacto(f"la función {self.nombre} ({self.archivo}) falló: {e or type(e).__name__}") from None
        return self._valor(resultado, "sale")


def formato(v):
    if isinstance(v, Secreto):
        return Secreto.TAPADO
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, dt.timedelta):
        return f"{v.days} día" + ("" if v.days == 1 else "s")
    if v is True:
        return "sí"
    if v is False:
        return "no"
    if isinstance(v, str):
        return f'"{v}"'
    if isinstance(v, float):
        v = _redondeo_comercial(v, 2)
        return str(int(v)) if v.is_integer() else str(v)
    if isinstance(v, list):
        return "[" + ", ".join(formato(x) for x in v) + "]"
    if isinstance(v, Objeto):
        return v._nombre
    return str(v)


def _texto_seguro(v):
    """Un texto entre comillas, con sus comillas, barras y saltos de línea escritos con barra."""
    return '"' + "".join({"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c, c)
                         for c in v) + '"'


def _dato_seguro(v):
    """Un valor escrito como lo acepta una orden de la web (accion_segura)."""
    if isinstance(v, Objeto):
        return v._nombre
    if v is True or v is False:
        return "verdadero" if v else "falso"
    if isinstance(v, dt.datetime):
        return f'fecha("{v.isoformat(timespec="minutes")}")'
    if isinstance(v, dt.date):
        return f'fecha("{v.isoformat()}")'
    if isinstance(v, str):
        return _texto_seguro(v)
    if isinstance(v, list):
        return "[" + ", ".join(_dato_seguro(x) for x in v) + "]"
    return str(v)


class _SinTiempo(Exception):
    """Se acabó el tiempo para buscar propuestas."""


def _celda(v):
    if v is None:
        return "-"
    return v if isinstance(v, str) else formato(v)


def _es_numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def tabla(filas, sangria="    "):
    """Alinea filas de texto en columnas."""
    if not filas:
        return f"{sangria}(sin cambios)"
    anchos = [max(len(f[i]) for f in filas) for i in range(len(filas[0]) - 1)]
    lineas = []
    for f in filas:
        cols = [f[i].ljust(anchos[i]) for i in range(len(anchos))] + [f[-1]]
        lineas.append(sangria + "  ".join(cols).rstrip())
    return "\n".join(lineas)


class Permiso:
    """Un permiso: "siempre <acción> solo si <condición>". Se revisa antes de ejecutar una
    orden de esa acción, con "actor" (quien da la orden) y los datos de la orden.
    accion: ("suceso", nombre) | ("crear", tipo) | ("cambiar", tipo o hecho, dato o None)
            | ("eliminar", tipo) | ("entrar", None)"""

    def __init__(self, acuerdo, accion, condicion, linea):
        self.acuerdo, self.accion, self.condicion, self.linea = acuerdo, accion, condicion, linea
        self.mensaje = None
        self.unico = None
        self.tipos_entrar = ()  # "entrar": los tipos de usuario a los que se aplica (_revisar)
        # Si no menciona a "actor" no es un permiso sino una condición de la acción: vale siempre
        self.usa_actor = re.search(r"\bactor\b", re.sub(_TEXTO, '""', condicion)) is not None

    def aplica(self, accion):
        if self.accion == accion:
            return True
        # "cambiar empleado" (sin dato) vale para cualquier dato de un empleado
        return self.accion[0] == "cambiar" and self.accion[2] is None and accion[:2] == self.accion[:2]

    def texto_accion(self):
        clase, *resto = self.accion
        if clase == "suceso":
            return resto[0]
        if clase in ("entrar", "descubrir"):
            return clase
        if clase in ("cambiar", "ver"):
            return f"{clase} {resto[0]}" + (f".{resto[1]}" if resto[1] else "")
        if clase == "recibir":
            return f"recibir avisos de {resto[0]}"
        return f"{clase} {resto[0]}"


class Transicion:
    """Un salto permitido: "venta.estado pasa de "abierta" a "pagada" [solo si condición]".
    Si un dato tiene transiciones, cualquier cambio de valor que no esté declarado se rechaza.
    Se revisa comparando el valor de antes con el de después dentro de la misma orden."""

    def __init__(self, acuerdo, tipo, dato, desde, hacia, condicion, linea, declarada=True):
        self.acuerdo, self.tipo, self.dato = acuerdo, tipo, dato
        self.desde, self.hacia, self.condicion, self.linea = desde, hacia, condicion, linea
        self.declarada = declarada  # False: un salto que no está en la lista (solo para el mensaje)
        self.mensaje = None
        self.unico = None
        self.hecho = None


class Consecuencia:
    """ "reserva.estado pasa a "cancelada" cuando su clase.estado pasa a "cancelada"": cuando en
    una orden el dato del hecho apuntado (yoga.estado) llega a ese valor, cada hecho que apunta a
    él (las reservas de yoga) pasa también a su valor. Se guarda como un cambio más de la orden.
    Sin "su" (ref es None), la dispara el mismo hecho: "venta.pagada_en pasa a ahora cuando
    venta.estado pasa a "pagada"". "solo si X" (condicion) se revisa en cada hecho afectado.
    Si el valor usa nombres (ahora, venta.total), "expresion" lo guarda y se calcula al aplicarla."""

    def __init__(self, acuerdo, tipo, dato, valor, ref, ref_dato, disparo, linea, condicion=None, expresion=None):
        self.acuerdo, self.tipo, self.dato, self.valor = acuerdo, tipo, dato, valor
        self.ref, self.ref_dato, self.disparo, self.linea = ref, ref_dato, disparo, linea
        self.condicion, self.expresion = condicion, expresion

    def texto_valor(self):
        return self.expresion if self.expresion is not None else formato(self.valor)

    def texto_cuando(self):
        quien = f"su {self.ref}" if self.ref else self.tipo
        return (f"cuando {quien}.{self.ref_dato} pasa a {formato(self.disparo)}"
                + (f" solo si {self.condicion}" if self.condicion else ""))

    def texto(self):
        return f"{self.tipo}.{self.dato} pasa a {self.texto_valor()} {self.texto_cuando()}"


class AlLlegar:
    """ "consulta.estado pasa a "terminada" cuando llega consulta.vence [solo si condición]": cuando
    la hora llega a ese momento (un dato del hecho, o una cuenta con él), el reloj de Pacto pone el
    valor, como una orden más (se revisan transiciones y acuerdos). Se aplica una vez por momento:
    el rastro de "por qué" recuerda con qué momento lo puso. Si el reloj llega tarde (el programa
    estaba cerrado), se aplica al abrir."""

    def __init__(self, acuerdo, tipo, dato, valor, expresion, momento, condicion, linea):
        self.acuerdo, self.tipo, self.dato, self.valor, self.expresion = acuerdo, tipo, dato, valor, expresion
        self.momento, self.condicion, self.linea = momento, condicion, linea

    def texto_valor(self):
        return self.expresion if self.expresion is not None else formato(self.valor)

    def texto(self):
        return (f"{self.tipo}.{self.dato} pasa a {self.texto_valor()} cuando llega {self.momento}"
                + (f" solo si {self.condicion}" if self.condicion else ""))


class Aviso:
    """ "avisar viaje.pasajero cuando viaje.estado pasa a "llego": "Tu conductor llegó"": cuando una
    orden aceptada lleva un dato a ese valor (o crea un hecho del tipo, con "cuando se crea un
    viaje"), se arma el texto para el destinatario. El destinatario es un hecho (destino, una
    expresión con el tipo como nombre local) o cada hecho de otro tipo que cumple una condición
    ("avisar cada conductor donde conductor.en_servicio cuando se crea un viaje: ..."). Los avisos
    no cambian nada: solo dicen a quién le importa lo que pasó."""

    def __init__(self, acuerdo, linea, tipo, disparo, destino, cada, cada_donde, texto, escrito):
        self.acuerdo, self.linea, self.tipo, self.disparo = acuerdo, linea, tipo, disparo
        self.destino, self.cada, self.cada_donde, self.texto = destino, cada, cada_donde, texto
        self.escrito = escrito  # la línea como se escribió, sin "avisar"

    def texto_cuando(self):
        if self.disparo[0] == "crea":
            return f"cuando se crea un {self.tipo}"
        return f"cuando {self.tipo}.{self.disparo[1]} pasa a {formato(self.disparo[2])}"

    def texto_destino(self):
        if self.cada:
            return f"cada {self.cada}" + (f" donde {self.cada_donde}" if self.cada_donde else "")
        return self.destino


class Restriccion:
    def __init__(self, acuerdo, condicion, linea, unico=None):
        self.acuerdo, self.condicion, self.linea = acuerdo, condicion, linea
        self.unico = unico  # (tipo, (dato, ...)) si es una regla de "es único" o "juntos son únicos"
        self.unico_cuando = None  # "... es único cuando X": solo cuentan los hechos que cumplen X
        #                           (también el "cuando" de "no se cruzan")
        self.cruce = None  # (tipo, inicio, fin, (datos del grupo, ...)) si es "a.inicio a a.fin no se cruzan"
        self.mensaje = None
        self.texto = condicion  # la regla como se escribió (con "cuando", si lo tiene)


class Migracion:
    """migración "nombre": pasos que llevan los datos viejos al programa nuevo. Se aplica una sola
    vez al abrir la memoria (la base anota cuáles ya se aplicaron)."""
    def __init__(self, nombre, linea, pasos):
        self.nombre, self.linea = nombre, linea
        self.pasos = pasos  # [(clase, tipo, dato, extra, línea)]: "renombrar" (extra = nuevo),
        #                    "poner" (extra = (valor, condición|None)) o "descartar"


class Derivado:
    def __init__(self, acuerdo, objetivo, expresion, linea):
        self.acuerdo, self.objetivo, self.expresion, self.linea = acuerdo, objetivo, expresion, linea


# Errores de la base de datos (se agrega el de PostgreSQL cuando se usa)
ERRORES_BD = (sqlite3.Error,)
POSTGRES = "postgres"  # el valor de "memoria" cuando se guarda en PostgreSQL


class Postgres:
    """Conexión a PostgreSQL ("memoria postgres") que se usa igual que una de SQLite.
    Solo se carga psycopg si un programa la pide: con SQLite, Pacto no necesita nada más."""

    def __init__(self, url):
        global ERRORES_BD
        try:
            import psycopg
            from psycopg.types.json import Jsonb
        except ImportError:
            raise ErrorPacto('"memoria postgres" necesita psycopg. Instálalo con:  pip install "psycopg[binary]"') from None
        ERRORES_BD = (sqlite3.Error, psycopg.Error)
        self._psycopg, self.Jsonb, self._url, self._con = psycopg, Jsonb, url, None
        self.revisar()

    def revisar(self):
        """Abre la conexión, o la vuelve a abrir si se cortó (en un servidor puede pasar)."""
        if self._con is not None and not self._con.closed:
            try:
                self._con.execute("SELECT 1")
                return
            except self._psycopg.OperationalError:
                pass
        try:
            self._con = self._psycopg.connect(self._url, autocommit=True)
        except self._psycopg.Error as e:
            raise ErrorPacto(f"no pude conectarme a PostgreSQL ({str(e).strip()})") from None

    def execute(self, sql, valores=None):
        return self._con.execute(sql.replace("?", "%s"), valores)

    def executemany(self, sql, filas):
        with self._con.cursor() as c:
            c.executemany(sql.replace("?", "%s"), filas)

    def tablas(self):
        return [t for (t,) in self.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")]

    def columnas(self, tabla):
        return [c for (c,) in self.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND table_name = ? ORDER BY ordinal_position", (tabla,))]

    def __enter__(self):  # "with con:" es una transacción, como en SQLite
        self._tx = self._con.transaction()
        self._tx.__enter__()
        return self

    def __exit__(self, *error):
        return self._tx.__exit__(*error)


class Pacto:
    LIMITE_INTENTOS = 150_000

    def __init__(self):
        self.hechos = {}
        self.tipos = {}
        self.restricciones = []
        self.migraciones = []
        self.al_llegar = []          # "pasa a ... cuando llega <momento>": las aplica el reloj
        self._llegadas_fallidas = set()  # (n° de regla, hecho, momento) que el reloj no pudo aplicar
        self._llegadas_hechas = []
        self._origen_reloj = None   # lo que aplicó el reloj y el servidor todavía no repartió
        self._en_reloj = False
        self.permisos = []
        self.transiciones = []
        self._iniciales = {}  # (tipo, dato) -> valores con que puede empezar (con "empieza en")
        # (tipo, dato) -> ("se elimina" | "se vacía", línea, acuerdo): qué pasa con un hecho que
        # apunta a otro cuando ese otro se elimina. Sin declarar: no se deja eliminar.
        self._al_eliminar = {}
        self.derivados = []
        self.consecuencias = []
        self.reglas_de_aviso = []  # "avisar ... cuando ...: texto"
        self.envios = {}           # tipo -> (variable de entorno, línea, acuerdo): "enviar avisos de tipo a VARIABLE"
        self._salidas = []         # envíos pendientes (bandeja de salida), en orden
        # Código al entrar: "entrar pide código [cuando condición]" -> (condición o None, línea, acuerdo);
        # "el código de entrada vence en N minutos"; "enviar códigos de entrada a VARIABLE" -> (variable, línea)
        self.codigo_entrada = None
        self.codigo_minutos = 5
        self.codigo_envio = None
        self._salidas_nuevas = []  # los de esta orden: se guardan en su misma transacción
        self.buzon = []            # los últimos avisos enviados (en memoria; n° creciente)
        self._n_aviso = 0
        self._avisos_ultimos = []  # los avisos de la última orden (o simulación)
        self.sucesos = {}
        self.memoria = None
        self.extensiones = {}  # nombre -> Extension (de los .py cargados con "funciones")
        self.entorno = {
            "__builtins__": {}, **FUNCIONES,
            "__contar": self._contar, "__sumar": self._sumar, "__crear": self._crear_en_suceso,
            "__kw": lambda **datos: datos,
        }
        # El reloj: "hoy" y "ahora" son nombres del entorno que se ponen al día antes de cada orden
        self._usa_reloj_cache = {}
        self._poner_reloj()
        self._hoy_visto = self.entorno["hoy"]
        # origen[(hecho, dato)] guarda por qué cada dato tiene su valor
        self.origen = {}
        self._historial = []  # órdenes aceptadas (si hay memoria, también en la base de datos)
        self.ultimo_plan = None
        self._compilado = {}
        self._tipo_de_regla = {}
        # Para revisar solo lo afectado por cada cambio:
        self._por_tipo = {}    # tipo -> {nombre: objeto}, en orden de creación
        self._diario = None    # el Diario de la orden en curso
        self._completo = True  # True: la próxima orden recalcula todo (al empezar o tras "lograr")
        self._deps = {}        # ("d", n° de cálculo, hecho) o ("r", n° de regla, hecho|None) -> lo que leyó
        self._usan = {}        # lo contrario: ("c", hecho, dato) o ("t", tipo) -> quiénes lo leyeron
        self._unicos = {}      # n° de regla "es único" -> ({hecho: valor}, {valor: {hechos}})
        # Cuentas guardadas de "contar(tipo donde condición)". La clave es (código de la condición,
        # nombres locales con su hecho), ej. la cuenta de reservas "donde reserva.clase == clase"
        # para clase = yoga. Cada una: {"tipo", "cond", "local", "valores": {hecho: cumple}, "total"}.
        # Lo que leyó la condición para cada hecho se guarda en _deps con la clave ("q", cuenta, hecho).
        self._cuentas = {}
        self._cuentas_por_tipo = {}  # tipo -> cuentas que cuentan hechos de ese tipo
        self._grupos = {}            # índices agrupados (ver _contar_grupo)
        self._grupos_por_tipo = {}   # tipo -> claves de los índices agrupados de ese tipo
        self._rangos = {}            # índices ordenados (ver _contar_rango)
        self._rangos_por_tipo = {}
        self._local_actual = {}      # nombres locales de la evaluación en curso
        self._arboles = {}           # expresión -> árbol del lector propio (o el error al leerla)
        self._claves = 0             # numera las expresiones compiladas (su clave en las cuentas)
        self._al_dia_activo = False
        self._sin_cache = False      # True: contar recorre todo (para comparar en _verificar)
        self._contadores = {}        # tipo -> siguiente número para nombrar lo que crea un suceso
        self.avisos = []             # cuentas lentas que se avisan al cargar: [(línea, texto)]

    # ---------- el reloj ----------
    def _reloj(self):
        """La hora actual. Con la variable PACTO_AHORA (ej. 2026-11-20T10:00) queda fija: así las
        pruebas dan siempre lo mismo."""
        fijo = os.environ.get("PACTO_AHORA")
        if fijo:
            valor = _a_fecha(fijo)
            return valor if isinstance(valor, dt.datetime) else dt.datetime.combine(valor, dt.time())
        return dt.datetime.now().replace(microsecond=0)

    def _poner_reloj(self):
        ahora = self._reloj()
        self.entorno["ahora"], self.entorno["hoy"] = ahora, ahora.date()

    def _usa_reloj(self, codigo):
        """¿Este código lee "hoy" o "ahora"? (se recuerda por código)"""
        if codigo not in self._usa_reloj_cache:
            self._usa_reloj_cache[codigo] = bool({"hoy", "ahora"} & _nombres_usados(codigo))
        return self._usa_reloj_cache[codigo]

    def _con_reloj(self, leido, *funciones):
        """Si alguna función lee "hoy", lo que leyó también depende del día: ("hoy",)."""
        if any(f is not None and self._usa_reloj(f) for f in funciones):
            return leido | {("hoy",)}
        return leido

    def al_reloj(self):
        """Pone el reloj al día. Si cambió el día, recalcula solo lo que usa "hoy", lo guarda y lo
        anota en el historial como "(reloj)". Después aplica lo que ya llegó ("cuando llega").
        Se llama antes de cada orden y de cada consulta."""
        self._al_dia_del_reloj()
        if self.al_llegar and not self._en_reloj:
            self.aplicar_llegadas()

    def _al_dia_del_reloj(self):
        self._poner_reloj()
        hoy = self.entorno["hoy"]
        if hoy == self._hoy_visto:
            return
        self._hoy_visto = hoy
        if self._completo:
            return  # la próxima orden recalcula todo de todos modos
        d = self._diario = Diario(completo=False)
        try:
            d.marcar(("hoy",))
            self.aplicar_derivados()
            roto = self.acuerdo_roto()
            self._revisar_errores(d)
        except ErrorPacto as e:
            self._diario = None
            self._deshacer(d)
            self._completo = True
            print(f"Aviso: al empezar el día {formato(hoy)} no pude recalcular: {e}")
            return
        finally:
            self._diario = None
        if roto:  # el tiempo no se puede deshacer: se avisa y se sigue
            print(f'Aviso: al empezar el día {formato(hoy)} ya no se cumple el acuerdo "{roto[0].acuerdo}"'
                  f'{" en " + roto[1] if roto[1] else ""}: {self._motivo(roto)}.')
            self._completo = True
        lista = self._ordenar(self.cambios(d))
        if lista:
            entrada = {"cuando": _ahora(), "quien": "(reloj)", "orden": f"empieza el día {formato(hoy)}",
                       "cambios": self.cambios_json(lista)}
            self._historial.append(entrada)
            self.guardar({f[1] for f in lista}, d.origen, entrada)

    # ---------- utilidades ----------
    def evaluar(self, expr, linea, local=None):
        """Calcula una expresión de Pacto con su función compilada (sin eval). "local" son los
        nombres de esta revisión (ej. el socio que se revisa)."""
        try:
            codigo = self._compilado.get(expr) or self._codigo(expr)
            if codigo is None:
                self.arbol(expr)  # está mal escrita: da el error del lector
            if not local:
                return codigo.f(_VACIO)
            return self._con_locales(local, lambda: codigo.f(_VACIO))
        except Exception as e:
            if isinstance(e, TypeError) and (texto := _no_encajan(e, expr, local)):
                raise ErrorPacto(_en(linea) + texto) from None
            raise ErrorPacto(explicar(e, linea)) from None

    # ---------- expresiones compiladas (el lector propio) ----------
    def arbol(self, expr):
        """El árbol de una expresión (se lee una vez). Si no se puede leer, el error."""
        arbol = self._arboles.get(expr)
        if arbol is None:
            try:
                arbol = leer_expresion(expr)
            except ErrorPacto as e:
                arbol = e
            self._arboles[expr] = arbol
        if isinstance(arbol, ErrorPacto):
            raise arbol
        return arbol

    def _codigo(self, expr):
        """La expresión compilada (una _Funcion sin datos; se guarda), o None si está mal escrita:
        el error se verá al usarla."""
        if expr not in self._compilado:
            try:
                f, nombres = self._compilar(self.arbol(expr), frozenset())
            except ErrorPacto:
                return None
            self._claves += 1
            self._compilado[expr] = _Funcion(f, ("e", self._claves), nombres)
        return self._compilado[expr]

    def _compilar(self, nodo, ligados):
        """(función, nombres que usa). La función recibe "a": los nombres que ata un contar o un
        sumar de afuera (ligados); los demás se leen del entorno al calcular, como hacía eval."""
        clase = nodo[0]
        if clase in ("num", "texto", "logico"):
            v = nodo[1]
            return (lambda a: v), set()
        if clase == "nombre":
            n = nodo[1]
            if n in ligados:
                def ligado(a):
                    try:
                        return a[n]
                    except KeyError:
                        raise NameError(f"name '{n}' is not defined") from None
                return ligado, set()
            entorno = self.entorno

            def nombre(a):
                try:
                    return entorno[n]
                except KeyError:
                    raise NameError(f"name '{n}' is not defined") from None
            if n == "__builtins__":
                def nombre(a):
                    raise NameError(f"name '{n}' is not defined")
            return nombre, {n}
        if clase == "dato":
            base, nombres = self._compilar(nodo[1], ligados)
            k = nodo[2]
            return (lambda a: getattr(base(a), k)), nombres | {k}
        partes = []  # (función, nombres) de cada hijo
        if clase == "comparar":
            fs, nombres = self._varios(nodo[1], ligados)
            ops = [_OPERACIONES[o] for o in nodo[2]]
            if len(ops) == 1:
                f0, f1, op = fs[0], fs[1], ops[0]
                return (lambda a: op(f0(a), f1(a))), nombres

            def comparar(a):
                izquierda = fs[0](a)
                for op, f in zip(ops, fs[1:]):
                    derecha = f(a)
                    if not op(izquierda, derecha):
                        return False
                    izquierda = derecha
                return True
            return comparar, nombres
        if clase == "bin":
            (f0, n0), (f1, n1) = self._compilar(nodo[2], ligados), self._compilar(nodo[3], ligados)
            op = _OPERACIONES[nodo[1]]
            return (lambda a: op(f0(a), f1(a))), n0 | n1
        if clase in ("y", "o"):
            fs, nombres = self._varios(nodo[1], ligados)
            if clase == "y":
                def unir(a):
                    for f in fs:
                        v = f(a)
                        if not v:
                            return v
                    return v
            else:
                def unir(a):
                    for f in fs:
                        v = f(a)
                        if v:
                            return v
                    return v
            return unir, nombres
        if clase in ("no", "menos", "mas"):
            f, nombres = self._compilar(nodo[1], ligados)
            op = {"no": operator.not_, "menos": operator.neg, "mas": operator.pos}[clase]
            return (lambda a: op(f(a))), nombres
        if clase == "si":
            (fv, nv), (fc, nc), (fo, no) = (self._compilar(x, ligados) for x in nodo[1:])
            return (lambda a: fv(a) if fc(a) else fo(a)), nv | nc | no
        if clase == "llamada":
            funcion, _ = self._compilar(("nombre", nodo[1]), ligados)
            fs, nombres = self._varios(nodo[2], ligados)
            claves = [k for k, _ in nodo[3]]
            fk, nk = self._varios([v for _, v in nodo[3]], ligados)
            if not claves:
                return (lambda a: funcion(a)(*[f(a) for f in fs])), nombres | {nodo[1]}
            return (lambda a: funcion(a)(*[f(a) for f in fs], **{k: f(a) for k, f in zip(claves, fk)})), \
                nombres | nk | {nodo[1]}
        if clase == "indice":
            (f0, n0), (f1, n1) = self._compilar(nodo[1], ligados), self._compilar(nodo[2], ligados)
            return (lambda a: f0(a)[f1(a)]), n0 | n1
        if clase in ("lista", "tupla"):
            fs, nombres = self._varios(nodo[1], ligados)
            if clase == "lista":
                return (lambda a: [f(a) for f in fs]), nombres
            return (lambda a: tuple(f(a) for f in fs)), nombres
        if clase == "contar":
            return self._compilar_contar(nodo, ligados)
        if clase == "sumar":
            return self._compilar_sumar(nodo, ligados)
        raise ErrorPacto(f"no sé calcular «{clase}»")

    def _varios(self, nodos, ligados):
        hechos = [self._compilar(x, ligados) for x in nodos]
        return [f for f, _ in hechos], set().union(*(n for _, n in hechos)) if hechos else set()

    def _funcion_de(self, tipo, texto_o_nodo, ligados, sin_dato=False):
        """Una _Funcion(lambda tipo: expresión) para contar/sumar y sus índices. Ata "tipo" (y los
        de afuera). Como la lambda que armaba eval, sus nombres no incluyen los atados."""
        nodo = self.arbol(texto_o_nodo) if isinstance(texto_o_nodo, str) else texto_o_nodo
        propios = ligados | {tipo} if not sin_dato else ligados
        f, nombres = self._compilar(nodo, propios)
        self._claves += 1
        clave = ("f", self._claves)
        return (lambda a: _Funcion((lambda: f(a)) if sin_dato else (lambda i: f({**a, tipo: i})), clave, nombres)), \
            nombres - propios

    def _compilar_contar(self, nodo, ligados):
        _, tipo, condicion, texto = nodo
        cuenta = self.entorno["__contar"]
        if condicion is None:
            return (lambda a: cuenta(tipo)), set()
        armar, nombres = self._funcion_de(tipo, condicion, ligados)
        indice = self._indice_de_contar(tipo, texto, ligados)
        if indice is None:
            return (lambda a: cuenta(tipo, armar(a))), nombres
        return (lambda a: cuenta(tipo, armar(a), indice(a))), nombres

    def _indice_de_contar(self, tipo, texto, ligados):
        """Las mismas formas con índice que reconocía preparar(): agrupado o por rango."""
        if forma := _forma_de_grupo(tipo, texto):
            nombre, del_de_afuera, generales = forma
            filtros = [(dato, self._funcion_de(tipo, filtro, ligados)[0] if filtro else None)
                       for dato, filtro in del_de_afuera]
            general = (self._funcion_de(tipo, " o ".join(f"({g})" for g in generales), ligados)[0]
                       if generales else None)

            def grupo(a):
                return (nombre, tuple((dato, f(a) if f else None) for dato, f in filtros),
                        general(a) if general else None)
            return grupo
        if rango := _forma_de_rango(tipo, texto):
            dato, op, umbral, filtro = rango
            f_umbral = self._funcion_de(tipo, umbral, ligados, sin_dato=True)[0]
            f_filtro = self._funcion_de(tipo, filtro, ligados)[0] if filtro else None
            return lambda a: ("rango", dato, op, f_umbral(a), f_filtro(a) if f_filtro else None)
        return None

    def _compilar_sumar(self, nodo, ligados):
        _, tipo, valor, condicion, texto = nodo
        suma = self.entorno["__sumar"]
        armar_valor, nombres = self._funcion_de(tipo, valor, ligados)
        if condicion is None:
            return (lambda a: suma(tipo, armar_valor(a))), nombres
        armar, n_cond = self._funcion_de(tipo, condicion, ligados)
        forma = _forma_de_grupo(tipo, texto)
        if forma and len(forma[1]) == 1 and not forma[2]:  # una sola parte "tipo.dato == nombre [y filtro]"
            nombre, ((dato, filtro),), _ = forma
            f_filtro = self._funcion_de(tipo, filtro, ligados)[0] if filtro else None
            return (lambda a: suma(tipo, armar_valor(a), armar(a),
                                   (nombre, ((dato, f_filtro(a) if f_filtro else None),), None))), nombres | n_cond
        return (lambda a: suma(tipo, armar_valor(a), armar(a), None)), nombres | n_cond

    def _con_locales(self, local, funcion):
        """Pone los nombres locales (ej. "usuario") en el entorno un momento, sin copiarlo entero."""
        previos = {k: self.entorno.get(k, _FALTA) for k in local}
        previo_local = self._local_actual
        self.entorno.update(local)
        self._local_actual = {**previo_local, **local}
        try:
            return funcion()
        finally:
            self._local_actual = previo_local
            for k, v in previos.items():
                if v is _FALTA:
                    del self.entorno[k]
                else:
                    self.entorno[k] = v

    def instancias(self, tipo):
        return list(self._por_tipo.get(tipo, {}).values())

    def _contar(self, tipo, condicion=None, grupo=None):
        if tipo not in self.tipos:
            raise ErrorPacto(f'no existe el tipo "{tipo}"')
        if condicion is None:
            if Objeto.lector_tipos is not None:
                Objeto.lector_tipos.add(tipo)
            return len(self._por_tipo.get(tipo, {}))
        d = self._diario
        if d is None or self._sin_cache:  # sin orden en curso (ej. "lograr", "por qué"): se recorre todo
            if Objeto.lector_tipos is not None:
                Objeto.lector_tipos.add(tipo)
            return sum(1 for i in self.instancias(tipo) if condicion(i))
        if grupo is not None and len(grupo) == 5:  # forma "tipo.dato > umbral": índice ordenado
            total = self._contar_rango(d, tipo, *grupo[1:])
            if total is not None:
                return total
        elif grupo is not None:  # forma "tipo.dato == nombre" (con "y"/"o"): índice agrupado
            total = self._contar_grupo(d, tipo, *grupo)
            if total is not None:
                return total
        # Con orden en curso: se usa la cuenta guardada, puesta al día con lo que cambió
        usados = _nombres_usados(condicion)  # una condición que no usa "socio" se comparte
        clave = (_codigo_de(condicion), tuple(sorted(((k, v) for k, v in self._local_actual.items() if k in usados),
                                                  key=lambda kv: kv[0])))
        self._al_dia(d)
        cuenta = self._cuentas.get(clave)
        if cuenta is None:
            cuenta = self._nueva_cuenta(clave, tipo, condicion)
        for n in list(cuenta["errores"]):  # quizá ya tienen el dato que les faltaba
            self._reevaluar(clave, n)
        if cuenta["errores"]:
            raise next(iter(cuenta["errores"].values()))
        if Objeto.lector_cuentas is not None:
            Objeto.lector_cuentas.add(clave)
        return cuenta["total"]

    def _sumar(self, tipo, valor, condicion=None, grupo=None):
        """sumar(linea.importe donde linea.venta == venta): la suma de un dato (o una cuenta con
        él) en los hechos de un tipo que cumplen la condición. Usa los mismos índices que contar."""
        if tipo not in self.tipos:
            raise ErrorPacto(f'no existe el tipo "{tipo}"')
        d = self._diario
        if d is None or self._sin_cache:  # sin orden en curso: se recorre todo
            if Objeto.lector_tipos is not None:
                Objeto.lector_tipos.add(tipo)
            return _sumar_numeros(valor(i) for i in self.instancias(tipo) if condicion is None or condicion(i))
        if grupo is not None:
            total = self._contar_grupo(d, tipo, *grupo, valor_f=valor)
            if total is not None:
                return total
        usados = _nombres_usados(valor) | (_nombres_usados(condicion) if condicion else set())
        clave = ("suma", _codigo_de(valor), _codigo_de(condicion) if condicion else None,
                 tuple(sorted(((k, v) for k, v in self._local_actual.items() if k in usados), key=lambda kv: kv[0])))
        self._al_dia(d)
        cuenta = self._cuentas.get(clave)
        if cuenta is None:
            cuenta = self._nueva_cuenta(clave, tipo, condicion or _siempre, valor)
        for n in list(cuenta["errores"]):
            self._reevaluar(clave, n)
        if cuenta["errores"]:
            raise next(iter(cuenta["errores"].values()))
        if Objeto.lector_cuentas is not None:
            Objeto.lector_cuentas.add(clave)
        return self._total_cuenta(cuenta)

    @staticmethod
    def _total_cuenta(cuenta):
        if cuenta["valor"] is None:
            return cuenta["total"]
        if cuenta["flotantes"] == 0:
            return cuenta["suma_enteros"]
        return math.fsum(v for v in cuenta["valores"].values() if v is not _FALTA)

    # Índices agrupados: para contar(libro donde <partes unidas por "o">), donde cada parte es
    # "libro.dato == socio [y filtro]" o "general" (no menciona al socio). Ver _forma_de_grupo.
    # Para cada libro se calcula una vez: los valores con los que "le toca" a alguien (los datos
    # de las partes cuyo filtro cumple) y si cumple alguna parte general. Cada índice guarda:
    #   "de": {libro: frozenset de valores}, "por_valor": {valor: {libros}},
    #   "general": {libros que cumplen una parte general},
    #   "gen_por_valor": {valor: {libros generales que además le tocan a ese valor}}.
    # Cuenta de un socio = por_valor[socio] + general - gen_por_valor[socio] (sin contar dos veces).
    # Quien cuenta depende de ("k", ("g", índice, socio)) y, si hay parte general, de
    # ("k", ("G", índice)): si un libro entra o sale de la parte general, cambia para todos.
    def _contar_grupo(self, d, tipo, nombre, partes, general, valor_f=None):
        """Cuenta (o, con valor_f, suma) usando un índice agrupado. None si no se puede usar."""
        valor = self.entorno.get(nombre, _FALTA)
        if valor is _FALTA or not _se_puede_agrupar(valor):
            return None  # no se puede usar el índice: se cuenta de la otra forma
        if any(dato not in self.tipos[tipo]["permitidos"] for dato, _ in partes):
            return None
        funciones = [f for _, f in partes if f] + ([general] if general else []) + ([valor_f] if valor_f else [])
        if any(_nombres_usados(f) & set(self._local_actual) for f in funciones):
            return None  # alguna parte depende de nombres locales: no se puede compartir
        self._al_dia(d)
        clave = (tipo, tuple((dato, _codigo_de(f) if f else None) for dato, f in partes),
                 _codigo_de(general) if general else None)
        if valor_f is not None:  # un índice que suma es distinto del que cuenta
            clave += (_codigo_de(valor_f),)
        if clave not in self._grupos:
            self._nuevo_grupo(clave, partes, general, valor_f)
        indice = self._grupos[clave]
        for n in list(indice["errores"]):  # quizá ya tienen el dato que les faltaba
            self._poner_grupo(clave, n, self._miembro(clave, n))
        if indice["errores"]:
            raise next(iter(indice["errores"].values()))
        if Objeto.lector_cuentas is not None:
            Objeto.lector_cuentas.add(("g", clave, valor))
            if general:
                Objeto.lector_cuentas.add(("G", clave))
        if valor_f is not None:  # suma (solo hay una parte y ninguna general)
            enteros, flotantes = indice["sumas"].get(valor, (0, 0))
            if flotantes == 0:
                return enteros
            return math.fsum(indice["montos"][n] for n in indice["por_valor"].get(valor, ()))
        return (len(indice["por_valor"].get(valor, ())) + len(indice["general"])
                - len(indice["gen_por_valor"].get(valor, ())))

    def _nuevo_grupo(self, clave, partes, general, valor_f=None):
        tipo = clave[0]
        self._grupos[clave] = {"de": {}, "por_valor": {}, "general": set(), "gen_por_valor": {},
                               "partes": partes, "general_f": general, "errores": {},
                               "datos": {dato for dato, _ in partes},
                               # para sumar: lo que aporta cada hecho y la suma de cada grupo
                               "valor_f": valor_f, "montos": {}, "sumas": {}}
        self._grupos_por_tipo.setdefault(tipo, set()).add(clave)
        if self._con_cache():
            self._anotar(lambda: (self._grupos.pop(clave, None),
                                  self._grupos_por_tipo.get(tipo, set()).discard(clave)))
        for i in self.instancias(tipo):
            self._poner_grupo(clave, i._nombre, self._miembro(clave, i._nombre), avisar=False)

    def _calcular_miembro(self, indice, obj):
        """(valores con los que le toca a alguien, cumple una parte general, monto que aporta si
        el índice suma). Sin anotar nada."""
        valores = set()
        for dato, filtro in indice["partes"]:
            if filtro is None or filtro(obj):
                v = obj._campos[dato] if dato in obj._campos else getattr(obj, dato)
                if _se_puede_agrupar(v):
                    valores.add(v)
        general = bool(indice["general_f"](obj)) if indice["general_f"] else False
        monto = _numero_para_sumar(indice["valor_f"](obj)) if indice["valor_f"] and valores else None
        return frozenset(valores), general, monto

    def _miembro(self, clave, n):
        """Cómo entra el hecho n al índice: (valores, general). (frozenset(), False) si no entra."""
        indice = self._grupos[clave]
        obj = self.hechos.get(n)
        error, resultado = None, (frozenset(), False, None)
        if obj is None or obj._tipo != clave[0]:
            self._poner_deps(("p", clave, n), frozenset())
        else:
            try:
                resultado, leido, _ = self._leyendo(lambda: self._calcular_miembro(indice, obj))
            except Exception as e:
                error, leido = e, self._ultimo_leido
            leido = self._con_reloj(leido, *(f for _, f in indice["partes"]), indice["general_f"], indice["valor_f"])
            self._poner_deps(("p", clave, n), leido)
        anterior = indice["errores"].get(n, _FALTA)
        if anterior is not _FALTA or error is not None:
            self._poner_en(indice["errores"], n, error if error is not None else _FALTA)
            if self._con_cache():
                errores = indice["errores"]
                self._anotar(lambda: self._poner_en(errores, n, anterior))
        if error is not None and self._diario is not None:
            self._diario.errores[("grupo", clave, n)] = True  # se revisa al final de la orden
        return resultado

    def _poner_grupo(self, clave, n, nuevo, anotar=True, avisar=True):
        indice = self._grupos[clave]
        viejo = (indice["de"].get(n, frozenset()), n in indice["general"], indice["montos"].get(n))
        (v_viejos, g_viejo, m_viejo), (v_nuevos, g_nuevo, m_nuevo) = viejo, nuevo
        if v_viejos == v_nuevos and g_viejo == g_nuevo and _mismo_numero(m_viejo, m_nuevo):
            return
        for v in v_viejos:
            self._sacar_de(indice["por_valor"], v, n)
            if g_viejo:
                self._sacar_de(indice["gen_por_valor"], v, n)
            if m_viejo is not None:
                self._sumar_al_grupo(indice, v, m_viejo, -1)
        indice["general"].discard(n)
        self._poner_en(indice["de"], n, v_nuevos if v_nuevos else _FALTA)
        self._poner_en(indice["montos"], n, m_nuevo if m_nuevo is not None else _FALTA)
        for v in v_nuevos:
            indice["por_valor"].setdefault(v, set()).add(n)
            if g_nuevo:
                indice["gen_por_valor"].setdefault(v, set()).add(n)
            if m_nuevo is not None:
                self._sumar_al_grupo(indice, v, m_nuevo, 1)
        if g_nuevo:
            indice["general"].add(n)
        if anotar and self._con_cache():
            self._anotar(lambda: self._poner_grupo(clave, n, viejo, False, False))
        if avisar and self._diario is not None:
            if g_viejo != g_nuevo:
                self._diario.marcar(("k", ("G", clave)))
            igual = g_viejo == g_nuevo and _mismo_numero(m_viejo, m_nuevo)
            for v in v_viejos ^ v_nuevos if igual else v_viejos | v_nuevos:
                self._diario.marcar(("k", ("g", clave, v)))

    @staticmethod
    def _sumar_al_grupo(indice, v, monto, signo):
        """Lleva la suma de un grupo: los enteros, exactos; si hay decimales, se cuentan y la
        suma se hace con math.fsum al pedirla (exacta, sin errores acumulados)."""
        enteros, flotantes = indice["sumas"].get(v, (0, 0))
        if isinstance(monto, float):
            flotantes += signo
        else:
            enteros += signo * monto
        miembros = indice["por_valor"].get(v)
        if (enteros, flotantes) == (0, 0) and not miembros:
            indice["sumas"].pop(v, None)
        else:
            indice["sumas"][v] = (enteros, flotantes)

    # Índices ordenados: para contar(libro donde libro.precio > socio.limite [y filtro]).
    # Clave: ("rango", tipo, dato, OP, código del filtro). Cada índice:
    #   "de": {libro: precio o _RARO}, "orden": precios de menor a mayor,
    #   "raros": libros cuyo dato no es número (entonces se usa la cuenta normal, que da el
    #   mismo error que antes), "umbrales": umbrales de quienes cuentan, ordenados.
    # Quien cuenta depende de ("k", ("r", clave, umbral)). Si un precio cambia de 30 a 60,
    # solo se avisa a los umbrales entre 30 y 60.
    def _contar_rango(self, d, tipo, dato, op, umbral_f, filtro):
        umbral = umbral_f()  # lee socio.limite: eso queda anotado en quien cuenta
        if not _es_numero(umbral) or dato not in self.tipos[tipo]["permitidos"]:
            return None
        if filtro is not None and _nombres_usados(filtro) & set(self._local_actual):
            return None
        self._al_dia(d)
        clave = ("rango", tipo, dato, op, _codigo_de(filtro) if filtro else None)
        if clave not in self._rangos:
            self._nuevo_rango(clave, filtro)
        indice = self._rangos[clave]
        for n in list(indice["errores"]):
            self._poner_rango(clave, n, self._miembro_rango(clave, n))
        if indice["raros"] or indice["errores"]:
            return None  # algún dato no es número: la cuenta normal da el mismo resultado o error
        if Objeto.lector_cuentas is not None:
            Objeto.lector_cuentas.add(("r", clave, umbral))
        orden = indice["orden"]
        if op == ">":
            return len(orden) - bisect.bisect_right(orden, umbral)
        if op == ">=":
            return len(orden) - bisect.bisect_left(orden, umbral)
        if op == "<":
            return bisect.bisect_left(orden, umbral)
        return bisect.bisect_right(orden, umbral)

    def _nuevo_rango(self, clave, filtro):
        tipo = clave[1]
        self._rangos[clave] = {"de": {}, "orden": [], "raros": set(), "umbrales": [],
                               "filtro": filtro, "errores": {}}
        self._rangos_por_tipo.setdefault(tipo, set()).add(clave)
        if self._con_cache():
            self._anotar(lambda: (self._rangos.pop(clave, None),
                                  self._rangos_por_tipo.get(tipo, set()).discard(clave)))
        for i in self.instancias(tipo):
            self._poner_rango(clave, i._nombre, self._miembro_rango(clave, i._nombre), avisar=False)

    def _miembro_rango(self, clave, n):
        """El número con el que el hecho n entra al índice, _RARO si su dato no es número,
        o _FALTA si no entra (no existe o no cumple el filtro)."""
        _, tipo, dato, _, _ = clave
        indice = self._rangos[clave]
        obj = self.hechos.get(n)
        error, resultado = None, _FALTA
        if obj is None or obj._tipo != tipo:
            if indice["filtro"]:
                self._poner_deps(("p", clave, n), frozenset())
        else:
            cumple = True
            if indice["filtro"]:
                try:
                    cumple, leido, _ = self._leyendo(lambda: bool(indice["filtro"](obj)))
                except Exception as e:
                    cumple, error, leido = False, e, self._ultimo_leido
                self._poner_deps(("p", clave, n), self._con_reloj(leido, indice["filtro"]))
            if cumple:
                v = obj._campos.get(dato, _FALTA)
                resultado = v if _es_numero(v) else _RARO
        anterior = indice["errores"].get(n, _FALTA)
        if anterior is not _FALTA or error is not None:
            self._poner_en(indice["errores"], n, error if error is not None else _FALTA)
            if self._con_cache():
                errores = indice["errores"]
                self._anotar(lambda: self._poner_en(errores, n, anterior))
        if error is not None and self._diario is not None:
            self._diario.errores[("rango", clave, n)] = True  # se revisa al final de la orden
        return resultado

    def _poner_rango(self, clave, n, nuevo, anotar=True, avisar=True):
        indice = self._rangos[clave]
        viejo = indice["de"].get(n, _FALTA)
        if viejo is nuevo or (_es_numero(viejo) and _es_numero(nuevo) and viejo == nuevo
                              and type(viejo) is type(nuevo)):
            return
        orden = indice["orden"]
        if _es_numero(viejo):
            del orden[bisect.bisect_left(orden, viejo)]
        elif viejo is _RARO:
            indice["raros"].discard(n)
        self._poner_en(indice["de"], n, nuevo)
        if _es_numero(nuevo):
            bisect.insort(orden, nuevo)
        elif nuevo is _RARO:
            indice["raros"].add(n)
        if anotar and self._con_cache():
            self._anotar(lambda: self._poner_rango(clave, n, viejo, False, False))
        if avisar and self._diario is not None:
            for u in self._umbrales_afectados(indice, clave[3], viejo, nuevo):
                self._diario.marcar(("k", ("r", clave, u)))

    @staticmethod
    def _umbrales_afectados(indice, op, viejo, nuevo):
        """Los umbrales cuya cuenta puede cambiar cuando un dato pasa de viejo a nuevo."""
        u = indice["umbrales"]
        if viejo is _RARO or nuevo is _RARO:
            return list(u)  # cambia si el índice se puede usar: se avisa a todos
        if _es_numero(viejo) and _es_numero(nuevo):
            bajo, alto = min(viejo, nuevo), max(viejo, nuevo)
            return u[bisect.bisect_left(u, bajo):bisect.bisect_right(u, alto)]
        x = viejo if _es_numero(viejo) else nuevo  # entra o sale un número
        if op in (">", ">="):  # cuentan los umbrales por debajo de x
            return u[:bisect.bisect_right(u, x)]
        return u[bisect.bisect_left(u, x):]

    def _registrar_umbral(self, cosa, agregar):
        """Mantiene la lista ordenada de umbrales de un índice ordenado (ver _poner_deps)."""
        indice = self._rangos.get(cosa[1][1])
        if indice is None:
            return
        u, umbral = indice["umbrales"], cosa[1][2]
        i = bisect.bisect_left(u, umbral)
        presente = i < len(u) and u[i] == umbral
        if agregar and not presente:
            u.insert(i, umbral)
        elif not agregar and presente:
            del u[i]

    @staticmethod
    def _sacar_de(por_valor, v, n):
        grupo = por_valor.get(v)
        if grupo is not None:
            grupo.discard(n)
            if not grupo:
                del por_valor[v]

    def _nueva_cuenta(self, clave, tipo, condicion, valor=None):
        cuenta = {"tipo": tipo, "cond": condicion, "local": dict(clave[-1]), "valores": {}, "total": 0,
                  "errores": {},  # hechos que aún no se pudieron revisar (ej. les falta un dato calculado)
                  # para sumar (valor no es None): cada hecho guarda su número en "valores"
                  "valor": valor, "suma_enteros": 0, "flotantes": 0}
        self._cuentas[clave] = cuenta
        self._cuentas_por_tipo.setdefault(tipo, set()).add(clave)
        if self._con_cache():
            self._anotar(lambda: (self._cuentas.pop(clave, None),
                                  self._cuentas_por_tipo.get(tipo, set()).discard(clave)))
        for i in self.instancias(tipo):
            self._reevaluar(clave, i._nombre)
        return cuenta

    def _reevaluar(self, clave, n):
        """Vuelve a ver si el hecho n cumple la condición de una cuenta guardada."""
        cuenta = self._cuentas.get(clave)
        if cuenta is None:
            return
        obj = self.hechos.get(n)
        error = None
        if obj is None or obj._tipo != cuenta["tipo"]:
            cumple = _FALTA
            self._poner_deps(("q", clave, n), frozenset())
        else:
            if cuenta["valor"] is None:
                def revisar():
                    return bool(cuenta["cond"](obj))
            else:  # sumar: el número que aporta, o _FALTA si no cumple la condición
                def revisar():
                    return _numero_para_sumar(cuenta["valor"](obj)) if cuenta["cond"](obj) else _FALTA
            try:
                cumple, leido, _ = self._leyendo(lambda: self._con_locales(cuenta["local"], revisar))
            except Exception as e:
                # Se guarda el error: si al usar la cuenta sigue sin poder revisarse, se muestra
                cumple, error, leido = _FALTA, e, self._ultimo_leido
            leido = self._con_reloj(leido, cuenta["cond"], cuenta["valor"])
            self._poner_deps(("q", clave, n), leido)
        anterior = cuenta["errores"].get(n, _FALTA)
        if anterior is not _FALTA or error is not None:
            self._poner_en(cuenta["errores"], n, error if error is not None else _FALTA)
            if self._con_cache():
                errores = cuenta["errores"]
                self._anotar(lambda: self._poner_en(errores, n, anterior))
        if error is not None and self._diario is not None:
            self._diario.errores[("cuenta", clave, n)] = True  # se revisa al final de la orden
        self._poner_valor_cuenta(clave, n, cumple)

    def _poner_valor_cuenta(self, clave, n, cumple, anotar=True):
        cuenta = self._cuentas[clave]
        viejo = cuenta["valores"].get(n, _FALTA)
        if cuenta["valor"] is not None:  # sumar
            if viejo is cumple or (viejo is not _FALTA and cumple is not _FALTA and _mismo_numero(viejo, cumple)):
                return
            self._poner_en(cuenta["valores"], n, cumple)
            for v, signo in ((viejo, -1), (cumple, 1)):
                if isinstance(v, float):
                    cuenta["flotantes"] += signo
                elif v is not _FALTA:
                    cuenta["suma_enteros"] += signo * v
            if anotar and self._con_cache():
                self._anotar(lambda: self._poner_valor_cuenta(clave, n, viejo, False))
            if anotar and self._diario is not None:
                self._diario.marcar(("k", clave))
            return
        if viejo is cumple:
            return
        self._poner_en(cuenta["valores"], n, cumple)
        antes = cuenta["total"]
        cuenta["total"] += (cumple is True) - (viejo is True)
        if anotar and self._con_cache():
            self._anotar(lambda: self._poner_valor_cuenta(clave, n, viejo, False))
        if anotar and cuenta["total"] != antes and self._diario is not None:
            self._diario.marcar(("k", clave))

    def _al_dia(self, d):
        """Pone al día las cuentas guardadas con lo que cambió desde la última vez."""
        if self._al_dia_activo:
            return
        self._al_dia_activo = True
        try:
            while d.cola_cuentas:
                cosa = d.cola_cuentas.pop()
                if cosa[0] in ("c", "hoy"):  # un dato cambió, o cambió el día
                    for c in list(self._usan.get(cosa, ())):
                        if c[0] == "q":
                            self._reevaluar(c[1], c[2])
                        elif c[0] == "p" and c[1] in self._grupos:  # el filtro de un índice leyó esto
                            self._poner_grupo(c[1], c[2], self._miembro(c[1], c[2]))
                        elif c[0] == "p" and c[1] in self._rangos:
                            self._poner_rango(c[1], c[2], self._miembro_rango(c[1], c[2]))
                    obj = self.hechos.get(cosa[1]) if cosa[0] == "c" else None
                    if obj is not None:
                        for clave in list(self._grupos_por_tipo.get(obj._tipo, ())):
                            if clave in self._grupos and cosa[2] in self._grupos[clave]["datos"]:
                                self._poner_grupo(clave, cosa[1], self._miembro(clave, cosa[1]))
                        for clave in list(self._rangos_por_tipo.get(obj._tipo, ())):
                            if clave in self._rangos and clave[2] == cosa[2]:
                                self._poner_rango(clave, cosa[1], self._miembro_rango(clave, cosa[1]))
                elif cosa[0] in ("n", "b"):
                    obj = self.hechos.get(cosa[1]) or d.hechos[cosa[1]][0]
                    for clave in list(self._cuentas_por_tipo.get(obj._tipo, ())):
                        self._reevaluar(clave, cosa[1])
                    for clave in list(self._grupos_por_tipo.get(obj._tipo, ())):
                        self._poner_grupo(clave, cosa[1], self._miembro(clave, cosa[1]))
                    for clave in list(self._rangos_por_tipo.get(obj._tipo, ())):
                        self._poner_rango(clave, cosa[1], self._miembro_rango(clave, cosa[1]))
        finally:
            self._al_dia_activo = False

    def tipo_de_regla(self, expr):
        """Si una regla habla de un tipo (fuera de contar), se revisa para cada uno de ese tipo."""
        if expr not in self._tipo_de_regla:
            sin = re.sub(_TEXTO, '""', preparar(expr)[1])
            hallados = [t for t in self.tipos if re.search(rf"(?<![\w.]){t}\b", sin)]  # "cita.jornada" no es el tipo jornada
            if len(hallados) > 1:
                raise ErrorPacto(f"una regla solo puede hablar de un tipo a la vez ({', '.join(hallados)})")
            self._tipo_de_regla[expr] = hallados[0] if hallados else None
        return self._tipo_de_regla[expr]

    @staticmethod
    def _copiar_campos(campos):
        # Solo las listas y diccionarios pueden cambiar por dentro; lo demás no hace falta copiarlo
        return {k: copy.deepcopy(v) if isinstance(v, (list, dict)) else v for k, v in campos.items()}

    def foto(self, con_origen=True):
        hechos = {n: (o, self._copiar_campos(o._campos)) for n, o in self.hechos.items()}
        # Cada entrada del origen se reemplaza entera, nunca se modifica: basta copiar el índice
        return hechos, (dict(self.origen) if con_origen else None)

    def restaurar(self, foto):
        hechos, origen = foto
        self.hechos = {}
        for n, (o, campos) in hechos.items():
            o._campos.clear()
            o._campos.update(self._copiar_campos(campos))
            self.hechos[n] = o
        if origen is not None:
            self.origen = dict(origen)
        self._sincronizar_entorno()
        self._reindexar()

    def _sincronizar_entorno(self):
        for k in [k for k, v in self.entorno.items() if isinstance(v, Objeto) and k not in self.hechos]:
            del self.entorno[k]
        self.entorno.update(self.hechos)

    def _reindexar(self):
        """Rehace el índice por tipo. Lo calculado ya no se puede confiar: la próxima orden revisa todo."""
        self._por_tipo = {}
        for n, o in self.hechos.items():
            if o._tipo:
                self._por_tipo.setdefault(o._tipo, {})[n] = o
        self._cuentas, self._cuentas_por_tipo = {}, {}
        self._grupos, self._grupos_por_tipo = {}, {}
        self._rangos, self._rangos_por_tipo = {}, {}
        self._completo = True

    def _defecto(self, tipo, campo):
        """El valor por defecto de un dato. Si usa "ahora" u "hoy", se calcula en este momento."""
        molde = self.tipos[tipo]
        if campo in molde["al_crear"]:
            expr, linea = molde["al_crear"][campo]
            if "actor" in _nombres_usados(self._codigo(expr)):
                quien = self.hechos.get(getattr(self, "actor", None) or "")
                if quien is None:
                    raise ErrorPacto(f'falta {campo}: se pone solo con quien entró, y nadie entró. '
                                     f'Escríbelo ({campo}=...) o usa "entrar nombre"')
                return self.evaluar(expr, linea, {"actor": quien})
            return self.evaluar(expr, linea)
        return copy.deepcopy(molde["defectos"][campo])

    def _es_derivado(self, nombre, campo):
        """¿Ese dato lo calcula un acuerdo?"""
        o = self.hechos.get(nombre)
        molde = o._tipo if o is not None and o._tipo else nombre
        return any(d.objetivo == (molde, campo) for d in self.derivados)

    # ---------- el diario: anotar lo que toca una orden para poder deshacerla ----------
    def _anotar(self, deshacer):
        d = self._diario
        if d is not None:
            d.deshacer.append(deshacer)

    def _tocar(self, obj, campo):
        """Se llama antes de que cambie un dato: guarda cómo estaba el hecho la primera vez."""
        d = self._diario
        if d is None:
            return
        if obj._nombre not in d.hechos:
            d.hechos[obj._nombre] = (obj, self._copiar_campos(obj._campos))
        if campo is not None:
            d.marcar(("c", obj._nombre, campo))

    def _poner_hecho(self, obj):
        n = obj._nombre
        self.hechos[n] = self.entorno[n] = obj
        if obj._tipo:
            self._por_tipo.setdefault(obj._tipo, {})[n] = obj
        d = self._diario
        if d is not None:
            d.hechos.setdefault(n, (obj, None))
            d.creados.add(n)
            if obj._tipo:
                d.marcar(("t", obj._tipo))
                d.marcar(("n", n))
            d.deshacer.append(lambda: self._sacar(n, obj))

    def _sacar(self, n, obj):
        self.hechos.pop(n, None)
        if self.entorno.get(n) is obj:
            del self.entorno[n]
        if obj._tipo:
            self._por_tipo.get(obj._tipo, {}).pop(n, None)

    def _quitar_hecho(self, n):
        obj = self.hechos[n]
        d = self._diario
        if d is not None:
            self._tocar(obj, None)
            d.borrados.add(n)
            if obj._tipo:
                d.marcar(("t", obj._tipo))
                d.marcar(("b", n))
            for k in obj._campos:
                d.marcar(("c", n, k))
            d.deshacer.append(lambda: self._reponer(n, obj))
        self._sacar(n, obj)

    def _reponer(self, n, obj):
        """Devuelve un hecho eliminado a su lugar original (por orden de creación)."""
        self.hechos[n] = self.entorno[n] = obj
        self.hechos = dict(sorted(self.hechos.items(), key=lambda kv: kv[1]._orden))
        if obj._tipo:
            grupo = self._por_tipo.setdefault(obj._tipo, {})
            grupo[n] = obj
            self._por_tipo[obj._tipo] = dict(sorted(grupo.items(), key=lambda kv: kv[1]._orden))

    @staticmethod
    def _poner_en(dic, clave, valor):
        if valor is _FALTA:
            dic.pop(clave, None)
        else:
            dic[clave] = valor

    def _poner_origen(self, clave, valor):
        d = self._diario
        if d is not None:
            anterior = self.origen.get(clave, _FALTA)
            origen = self.origen
            d.deshacer.append(lambda: self._poner_en(origen, clave, anterior))
            d.origen.add(clave)
        self.origen[clave] = valor

    def _con_cache(self):
        """¿Hay que anotar en el diario los cambios de lo que recuerdan los cálculos y reglas?"""
        return self._diario is not None and not self._diario.completo

    def _poner_deps(self, clave, nuevas, anotar=True):
        viejas = self._deps.get(clave, frozenset())
        if viejas == nuevas:
            return
        for x in viejas - nuevas:
            self._usan[x].discard(clave)
            if not self._usan[x]:
                del self._usan[x]
                if x[0] == "k" and x[1][0] == "r":
                    self._registrar_umbral(x, False)
        for x in nuevas - viejas:
            if x not in self._usan and x[0] == "k" and x[1][0] == "r":
                self._registrar_umbral(x, True)
            self._usan.setdefault(x, set()).add(clave)
        self._poner_en(self._deps, clave, nuevas if nuevas else _FALTA)
        if anotar and self._con_cache():
            self._anotar(lambda: self._poner_deps(clave, viejas, False))

    def _poner_unico(self, ri, n, valor, anotar=True):
        de, con = self._unicos.setdefault(ri, ({}, {}))
        viejo = de.get(n, _FALTA)
        if viejo is valor or viejo == valor:
            return
        if viejo is not _FALTA:
            con[viejo].discard(n)
            if not con[viejo]:
                del con[viejo]
        if valor is _FALTA:
            del de[n]
        else:
            de[n] = valor
            con.setdefault(valor, set()).add(n)
        if anotar and self._con_cache():
            self._anotar(lambda: self._poner_unico(ri, n, viejo, False))

    def _deshacer(self, d):
        for paso in reversed(d.deshacer):
            paso()
        for o, campos in d.hechos.values():
            if campos is not None:
                o._campos.clear()
                o._campos.update(campos)
        if d.completo:
            self._completo = True

    def _nombre_libre(self, nombre):
        if nombre in RESERVADAS or nombre in self.tipos or nombre in self.sucesos or nombre in self.extensiones:
            raise ErrorPacto(f'"{nombre}" no se puede usar como nombre')

    # ---------- lectura del programa ----------
    def cargar(self, texto, ruta=None):
        """Lee el programa principal y todos los archivos que pida con "usar".
        Todos forman un solo mundo: los acuerdos valen para todo el programa.
        Devuelve las órdenes del archivo principal."""
        self._raiz = os.path.dirname(os.path.abspath(ruta)) if ruta else os.getcwd()
        self._cargados = {os.path.abspath(ruta)} if ruta else set()
        self._definidos = {}
        self._lineas_datos = {}  # (tipo, dato) -> línea donde se declara: para el editor
        self._linea_suceso = {}
        self._fuente_suceso = {}  # nombre -> (código traducido, línea de cada renglón): para _revisar_estados
        self._saltos = {}  # suceso -> [(dato del suceso, dato, estado)] que pone siempre: para que_puede
        Linea.con_archivo = bool(re.search(r"^usar\s", texto, re.M))
        self._cargados_py = set()
        declaraciones, comandos = [], []
        self._leer(texto, ruta, True, declaraciones, comandos)

        # El orden de los archivos no importa: primero los moldes, luego los hechos
        # (todos existen antes de dar valores, así pueden apuntarse entre sí),
        # después los acuerdos y al final los sucesos.
        def de(clase):
            return [(n, t, b) for c, n, t, b in declaraciones if c == clase]
        for n, t, b in de("tipo"):
            self._tipo(n, t, b)
        for n, t, b in de("hecho"):
            if m := re.fullmatch(r"hecho\s+(\w+)\s*:", t):
                self.hechos[m.group(1)] = self.entorno[m.group(1)] = Objeto(m.group(1))
        for n, t, b in de("hecho"):
            self._hecho(n, t, b)
        for n, t, b in de("acuerdo"):
            self._acuerdo(n, t, b)
        for n, t, b in de("suceso"):
            self._suceso(n, t, b)
        for n, t, b in de("migracion"):
            self._migracion(n, t, b)
        self._revisar()
        self._reindexar()
        return comandos

    def _leer(self, texto, ruta, es_principal, declaraciones, comandos):
        """Separa un archivo en declaraciones y órdenes. "usar" lee otros archivos aquí mismo."""
        archivo = os.path.relpath(os.path.abspath(ruta), self._raiz) if ruta else None
        lineas = []
        for n, cruda in enumerate(texto.splitlines(), 1):
            limpia = quitar_comentario(cruda.expandtabs(4)).rstrip()
            if limpia.strip():
                lineas.append((Linea(n, archivo), len(limpia) - len(limpia.lstrip()), limpia.strip()))

        i = 0
        while i < len(lineas):
            n, sangria, t = lineas[i]
            if sangria != 0:
                raise ErrorPacto(f"línea {n}: esta línea tiene sangría pero no pertenece a ningún bloque")
            j = i + 1
            while j < len(lineas) and lineas[j][1] > 0:
                j += 1
            bloque = lineas[i + 1 : j]
            clase = t.split()[0]
            if clase in ("migración", "migracion"):
                if m := re.match(r'migraci[oó]n\s+"([^"]+)"', t):
                    self._registrar("migración", m.group(1), n)
                declaraciones.append(("migracion", n, t, bloque))
            elif clase in ("hecho", "tipo", "acuerdo", "suceso"):
                if m := re.match(rf"{clase}\s+(\w+)", t):
                    self._registrar(clase, m.group(1), n)
                declaraciones.append((clase, n, t, bloque))
            elif bloque:
                raise ErrorPacto(f"línea {n}: solo hecho, tipo, acuerdo, suceso y migración pueden tener un bloque con sangría")
            elif clase == "usar":
                m = re.fullmatch(r'usar\s+"([^"]+)"', t)
                if not m:
                    raise ErrorPacto(f'línea {n}: se escribe usar "carpeta/archivo"')
                self._usar(m.group(1), ruta, n, declaraciones, comandos)
            elif clase == "funciones":
                m = re.fullmatch(r'funciones\s+"([^"]+)"', t)
                if not m:
                    raise ErrorPacto(f'línea {n}: se escribe funciones "carpeta/archivo" (un archivo .py)')
                self._funciones(m.group(1), ruta, n)
            elif not es_principal:
                raise ErrorPacto(
                    f"línea {n}: este archivo solo puede declarar (hecho, tipo, acuerdo, suceso, usar, funciones). "
                    f"Las órdenes y la memoria van en el archivo principal"
                )
            elif m := re.fullmatch(r'memoria\s+"([^"]+)"', t):
                self.memoria = m.group(1)
            elif t == "memoria postgres":  # la dirección va en DATABASE_URL, nunca en el programa
                self.memoria = POSTGRES
            else:
                comandos.append((n, t))
            i = j

    _FORMAS_DE_MIGRACION = ("las formas son:\n    tipo.dato ahora se llama tipo.otro_dato\n"
                             "    tipo.dato pasa a valor [donde condición]\n    tipo.dato se descarta")

    def _migracion(self, n, t, bloque):
        m = re.fullmatch(r'migraci[oó]n\s+"([^"]+)"\s*:', t)
        if not m:
            raise ErrorPacto(f'línea {n}: se escribe  migración "nombre":  y debajo, con sangría, sus pasos; '
                             + self._FORMAS_DE_MIGRACION)
        if not bloque:
            raise ErrorPacto(f'línea {n}: la migración "{m.group(1)}" no tiene pasos; ' + self._FORMAS_DE_MIGRACION)
        self.migraciones.append(Migracion(m.group(1), n, [self._paso_de_migracion(ln, x) for ln, _, x in bloque]))

    def _paso_de_migracion(self, ln, texto):
        def tipo_de(tipo):
            if tipo not in self.tipos:
                cerca = difflib.get_close_matches(tipo, list(self.tipos), n=1, cutoff=0.6)
                pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                raise ErrorPacto(f'línea {ln}: no existe el tipo "{tipo}".{pista}')
            return self.tipos[tipo]

        calculados = {d.objetivo for d in self.derivados}

        def del_tipo(tipo, dato, para):
            t = tipo_de(tipo)
            if dato not in t["campos"]:
                cerca = difflib.get_close_matches(dato, t["campos"], n=1, cutoff=0.6)
                pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                quizas = " (es un cálculo: no se escribe a mano)" if (tipo, dato) in calculados else ""
                raise ErrorPacto(f'línea {ln}: el tipo {tipo} no tiene el dato "{dato}"{quizas}, y {para}.{pista}')

        def fuera_del_tipo(tipo, dato, para):
            if dato in tipo_de(tipo)["campos"] or (tipo, dato) in calculados:
                raise ErrorPacto(f"línea {ln}: {tipo}.{dato} todavía está en el programa, y {para}")

        if m := re.fullmatch(r"(\w+)\.(\w+)\s+ahora\s+se\s+llama\s+(\w+)\.(\w+)", texto):
            tipo, viejo, tipo2, nuevo = m.groups()
            if tipo2 != tipo:
                raise ErrorPacto(f"línea {ln}: un dato solo cambia de nombre dentro de su tipo ({tipo}.{viejo} "
                                 f"ahora se llama {tipo}.{nuevo})")
            fuera_del_tipo(tipo, viejo, "solo se renombra un dato que el programa ya no tiene: quítalo del tipo")
            del_tipo(tipo, nuevo, "el dato con el nombre nuevo debe estar declarado en el tipo")
            return ("renombrar", tipo, viejo, nuevo, ln)
        if m := re.fullmatch(r"(\w+)\.(\w+)\s+se\s+descarta", texto):
            fuera_del_tipo(m.group(1), m.group(2), "solo se descarta un dato que el programa ya no tiene")
            return ("descartar", m.group(1), m.group(2), None, ln)
        if m := re.fullmatch(r"(\w+)\.(\w+)\s+pasa\s+a\s+(.+)", texto, re.S):
            tipo, dato, resto = m.groups()
            del_tipo(tipo, dato, "una migración solo pone datos declarados en el tipo")
            if dato in self.tipos[tipo]["secretos"]:
                raise ErrorPacto(f"línea {ln}: {tipo}.{dato} es secreta: una migración no puede ponerla")
            partes = _separar(resto, "donde")
            if len(partes) > 2 or not all(partes):
                raise ErrorPacto(f'línea {ln}: se escribe  {tipo}.{dato} pasa a valor donde condición  (un solo "donde")')
            for parte in partes:
                try:
                    compile(traducir(preparar(parte)[0]), "<pacto>", "eval")
                except SyntaxError:
                    raise ErrorPacto(f"línea {ln}: no entiendo cómo está escrito «{parte}»") from None
            return ("poner", tipo, dato, (partes[0], partes[1] if len(partes) > 1 else None), ln)
        raise ErrorPacto(f"línea {ln}: no entiendo este paso de la migración; " + self._FORMAS_DE_MIGRACION)

    def _registrar(self, clase, nombre, n):
        """Cada nombre se define una sola vez en todo el programa."""
        clave = (clase if clase in ("acuerdo", "migración") else "nombre", nombre)
        if clave in self._definidos:
            clase0, n0 = self._definidos[clave]
            if clase0 == clase:
                raise ErrorPacto(f'{"la" if clase == "migración" else "el"} {clase} "{nombre}" está dos veces: '
                                 f'en la línea {n0} y en la línea {n}')
            raise ErrorPacto(f'el nombre "{nombre}" está dos veces: como {clase0} en la línea {n0} '
                             f'y como {clase} en la línea {n}')
        self._definidos[clave] = (clase, n)

    def _usar(self, destino, ruta, n, declaraciones, comandos):
        """usar "modelos/cliente" lee un archivo; usar "modelos" lee todos los de esa carpeta.
        La ruta se busca desde la carpeta del archivo que la pide. Cada archivo se lee una sola vez."""
        base = os.path.dirname(os.path.abspath(ruta)) if ruta else os.getcwd()
        camino = os.path.normpath(os.path.join(base, destino))
        if os.path.isdir(camino):
            archivos = sorted(os.path.join(camino, f) for f in os.listdir(camino) if f.endswith(".pacto"))
            if not archivos:
                raise ErrorPacto(f'línea {n}: la carpeta "{destino}" no tiene archivos .pacto')
        else:
            if not camino.endswith(".pacto"):
                camino += ".pacto"
            if not os.path.isfile(camino):
                raise ErrorPacto(f'línea {n}: no encuentro "{destino}" (busqué {os.path.relpath(camino, self._raiz)})')
            archivos = [camino]
        for a in archivos:
            if a in self._cargados:
                continue
            self._cargados.add(a)
            try:
                with open(a, encoding="utf-8") as f:
                    texto = f.read()
            except OSError:
                raise ErrorPacto(f'línea {n}: no pude abrir "{os.path.relpath(a, self._raiz)}"') from None
            self._leer(texto, a, False, declaraciones, comandos)

    def _funciones(self, destino, ruta, n):
        """funciones "extensiones/impuestos" carga las funciones de ese archivo .py (las que no
        empiezan con _). Se busca desde la carpeta del archivo que lo pide."""
        import importlib.util
        import inspect
        base = os.path.dirname(os.path.abspath(ruta)) if ruta else os.getcwd()
        camino = os.path.normpath(os.path.join(base, destino))
        if not camino.endswith(".py"):
            camino += ".py"
        archivo = os.path.relpath(camino, self._raiz)
        if not os.path.isfile(camino):
            raise ErrorPacto(f'línea {n}: no encuentro "{destino}" (busqué {archivo})')
        if camino in self._cargados_py:
            return
        self._cargados_py.add(camino)
        try:
            spec = importlib.util.spec_from_file_location(f"_pacto_ext_{len(self._cargados_py)}", camino)
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)
        except Exception as e:
            raise ErrorPacto(f"línea {n}: no pude cargar {archivo}: {type(e).__name__}: {e}") from None
        halladas = [(k, v) for k, v in vars(modulo).items()
                    if inspect.isfunction(v) and v.__module__ == modulo.__name__ and not k.startswith("_")]
        if not halladas:
            raise ErrorPacto(f"línea {n}: {archivo} no tiene funciones (las que empiezan con _ no se cargan)")
        for nombre, funcion in halladas:
            if nombre in self.extensiones:
                raise ErrorPacto(f'línea {n}: la función "{nombre}" está dos veces: en '
                                 f'{self.extensiones[nombre].archivo} y en {archivo}')
            if nombre in RESERVADAS or nombre in self.entorno or nombre in _NO_DATO:
                raise ErrorPacto(f'línea {n}: la función "{nombre}" de {archivo} se llama como una palabra '
                                 f'o una función de Pacto: ponle otro nombre')
            self._registrar("función", nombre, n)  # no puede llamarse como un hecho, tipo o suceso
            self.extensiones[nombre] = self.entorno[nombre] = Extension(nombre, funcion, archivo)

    def _revisar(self):
        """Con todo el programa leído, revisa que cada cosa nombrada exista."""
        for d in self.derivados:
            if d.objetivo[0] not in self.tipos and d.objetivo[0] not in self.hechos:
                raise ErrorPacto(f'línea {d.linea}: no existe el hecho o tipo "{d.objetivo[0]}"')
            if d.objetivo[0] in self.tipos:  # un dato calculado es un dato más del tipo
                self.tipos[d.objetivo[0]]["permitidos"].add(d.objetivo[1])
        for r in self.restricciones:
            if r.unico and r.unico[0] not in self.tipos:
                raise ErrorPacto(f'línea {r.linea}: no existe el tipo "{r.unico[0]}"')
            if r.cruce and r.cruce[0] not in self.tipos:
                raise ErrorPacto(f'línea {r.linea}: no existe el tipo "{r.cruce[0]}"')
        # El tiempo: un cálculo no puede usar "ahora" (cambiaría a cada instante), y una regla
        # "siempre" no puede usar "hoy" ni "ahora" (el paso del tiempo no puede romperla)
        for d in self.derivados:
            codigo = self._codigo(d.expresion)
            if codigo is not None and "ahora" in _nombres_usados(codigo):
                raise ErrorPacto(f'línea {d.linea}: un cálculo no puede usar "ahora" (cambiaría a cada '
                                 f'instante). Usa "hoy", que cambia una vez al día')
        for r in self.restricciones:
            codigo = None if r.unico else self._codigo(r.condicion)
            if codigo is not None and {"hoy", "ahora"} & _nombres_usados(codigo):
                raise ErrorPacto(f'línea {r.linea}: una regla "siempre" no puede usar "hoy" ni "ahora": el '
                                 f'paso del tiempo la rompería sin que nadie haga nada. Usa un cálculo '
                                 f'(ej. "prestamo.vencido es prestamo.vence < hoy") o una condición de '
                                 f'acción (ej. "siempre prestar solo si ...")')
        for (tipo, dato), (efecto, linea, _) in self._al_eliminar.items():
            if tipo not in self.tipos:
                raise ErrorPacto(f'línea {linea}: no existe el tipo "{tipo}"')
            if dato not in self.tipos[tipo]["campos"]:
                raise ErrorPacto(f'línea {linea}: un {tipo} no tiene el dato "{dato}"')
        for x in self.transiciones:
            if x.tipo not in self.tipos:
                raise ErrorPacto(f'línea {x.linea}: no existe el tipo "{x.tipo}"')
            if x.dato not in self.tipos[x.tipo]["campos"]:
                raise ErrorPacto(f'línea {x.linea}: un {x.tipo} no tiene el dato "{x.dato}"')
        if self.codigo_entrada and not self.codigo_envio:
            raise ErrorPacto(f'línea {self.codigo_entrada[1]}: "entrar pide código" necesita decir a dónde se '
                             f'envía: "enviar códigos de entrada a VARIABLE" (la dirección va en esa variable)')
        if self.codigo_envio and not self.codigo_entrada:
            raise ErrorPacto(f'línea {self.codigo_envio[1]}: falta "entrar pide código [cuando condición]"')
        if self.codigo_entrada and not any(molde["secretos"] for molde in self.tipos.values()):
            raise ErrorPacto(f'línea {self.codigo_entrada[1]}: "entrar pide código" necesita un tipo con clave '
                             f'(un dato "secreta")')
        for tipo, (_, linea, _) in self.envios.items():
            if tipo not in self.tipos:
                cerca = difflib.get_close_matches(tipo, list(self.tipos), n=1, cutoff=0.6)
                pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                raise ErrorPacto(f'línea {linea}: no existe el tipo "{tipo}".{pista}')
        for x in self.al_llegar:
            if x.tipo not in self.tipos:
                raise ErrorPacto(f'línea {x.linea}: no existe el tipo "{x.tipo}"')
            if x.dato not in self.tipos[x.tipo]["campos"]:
                raise ErrorPacto(f'línea {x.linea}: {self._sin_dato(x.tipo, x.dato, self.tipos[x.tipo]["campos"])}')
            if x.dato in self.tipos[x.tipo]["secretos"]:
                raise ErrorPacto(f'línea {x.linea}: el reloj no puede cambiar un dato secreto')
            if any(d.objetivo == (x.tipo, x.dato) for d in self.derivados):
                raise ErrorPacto(f'línea {x.linea}: {x.tipo}.{x.dato} es un cálculo: no lo cambia el reloj')
            if {"ahora"} & _nombres_usados(self._codigo(x.momento)):
                raise ErrorPacto(f'línea {x.linea}: «{x.momento}» usa "ahora": nunca "llegaría" (siempre es ahora). '
                                 f'Se escribe con un dato del hecho, ej. "cuando llega {x.tipo}.vence"')
        for x in self.consecuencias:
            if x.tipo not in self.tipos:
                raise ErrorPacto(f'línea {x.linea}: no existe el tipo "{x.tipo}"')
            campos = self.tipos[x.tipo]["campos"]
            for dato in (x.dato, x.ref):
                if dato is not None and dato not in campos:
                    raise ErrorPacto(f'línea {x.linea}: {self._sin_dato(x.tipo, dato, campos)}')
            if x.ref is None and x.ref_dato not in self.tipos[x.tipo]["permitidos"]:
                raise ErrorPacto(f'línea {x.linea}: {self._sin_dato(x.tipo, x.ref_dato, self.tipos[x.tipo]["permitidos"])}')
            if x.dato == x.ref:
                raise ErrorPacto(f'línea {x.linea}: el dato que cambia no puede ser el mismo que apunta ("{x.ref}")')
            if x.dato in self.tipos[x.tipo]["secretos"]:
                raise ErrorPacto(f'línea {x.linea}: una consecuencia no puede cambiar un dato secreto')
            if any(d.objetivo == (x.tipo, x.dato) for d in self.derivados):
                raise ErrorPacto(f'línea {x.linea}: {x.tipo}.{x.dato} es un dato calculado: lo pone su cálculo, '
                                 f'no una consecuencia')
            if x.ref in self.tipos and x.ref_dato not in self.tipos[x.ref]["permitidos"]:
                raise ErrorPacto(f'línea {x.linea}: {self._sin_dato(x.ref, x.ref_dato, self.tipos[x.ref]["permitidos"])}')
        for (tipo, dato), valores in self._iniciales.items():
            if not any(x.tipo == tipo and x.dato == dato for x in self.transiciones):
                raise ErrorPacto(f'"{tipo}.{dato} empieza en" necesita transiciones ("{tipo}.{dato} pasa de ... a ...")')
        for x in self.permisos:
            clase, cual = x.accion[0], x.accion[1]
            if clase == "suceso" and cual not in self.sucesos:
                raise ErrorPacto(f'línea {x.linea}: no existe el suceso "{cual}"')
            if clase == "descubrir" and "descubrir" in self.sucesos:
                raise ErrorPacto(f'línea {x.linea}: hay un suceso llamado "descubrir", y "siempre descubrir solo si" '
                                 f'es quién recibe lo que Pacto descubre: cámbiale el nombre al suceso')
            if clase == "descubrir" and not x.usa_actor:
                raise ErrorPacto(f'línea {x.linea}: "siempre descubrir solo si" dice qué usuario lo recibe: la '
                                 f'condición usa "actor" (ej. actor.rol == "admin")')
            if clase in ("crear", "eliminar") and cual not in self.tipos:
                raise ErrorPacto(f'línea {x.linea}: no existe el tipo "{cual}"')
            if clase == "cambiar":
                if cual in self.tipos:
                    datos = self.tipos[cual]["campos"]
                elif cual in self.hechos:
                    datos = list(self.hechos[cual]._campos)
                else:
                    raise ErrorPacto(f'línea {x.linea}: no existe el tipo o hecho "{cual}"')
                if x.accion[2] and x.accion[2] not in datos:
                    raise ErrorPacto(f'línea {x.linea}: "{cual}" no tiene el dato "{x.accion[2]}"')
            if clase == "ver":
                if cual in self.tipos:
                    datos = self.tipos[cual]["permitidos"]
                elif cual in self.hechos:  # también sus datos calculados (almacen.valor_total)
                    datos = list(self.hechos[cual]._campos) + [d.objetivo[1] for d in self.derivados
                                                               if d.objetivo[0] == cual]
                else:
                    raise ErrorPacto(f'línea {x.linea}: no existe el tipo o hecho "{cual}"')
                if x.accion[2] and x.accion[2] not in datos:
                    raise ErrorPacto(f'línea {x.linea}: {self._sin_dato(cual, x.accion[2], datos)}')
            if clase == "recibir" and cual not in self.tipos:
                raise ErrorPacto(f'línea {x.linea}: no existe el tipo "{cual}"')
            if clase == "entrar":
                con_clave = [t for t, molde in self.tipos.items() if molde["secretos"]]
                if not con_clave:
                    raise ErrorPacto(f'línea {x.linea}: "entrar" necesita un tipo con clave (un dato "secreta")')
                # Vale para los tipos de usuario que nombra; si no nombra ninguno (solo actor), para todos
                sin_textos = re.sub(_TEXTO, '""', x.condicion)
                x.tipos_entrar = tuple(t for t in con_clave if re.search(rf"\b{t}\b", sin_textos)) or tuple(con_clave)
        for a in self.reglas_de_aviso:
            if a.tipo not in self.tipos:
                raise ErrorPacto(f'línea {a.linea}: no existe el tipo "{a.tipo}"')
            if a.disparo[0] == "pasa" and a.disparo[1] not in self.tipos[a.tipo]["permitidos"]:
                raise ErrorPacto(f'línea {a.linea}: {self._sin_dato(a.tipo, a.disparo[1], self.tipos[a.tipo]["permitidos"])}')
            if a.cada is not None:
                if a.cada not in self.tipos:
                    raise ErrorPacto(f'línea {a.linea}: no existe el tipo "{a.cada}"')
                if a.cada == a.tipo:
                    raise ErrorPacto(f'línea {a.linea}: "cada {a.cada}" no puede ser del mismo tipo que lo que '
                                     f'pasó ({a.tipo}): no se sabría de cuál se habla')
        for nombre, (_, params, tipos) in self.sucesos.items():
            for p, t in zip(params, tipos):
                if t not in self.tipos and t not in ("numero", "texto", "hecho", "fecha", "momento"):
                    raise ErrorPacto(f'línea {self._linea_suceso[nombre]}: el dato "{p}" del suceso '
                                     f'"{nombre}" usa el tipo "{t}", que no existe')
        self._estados = self._mapa_de_estados()
        self._revisar_nombres_de_reglas()
        self._revisar_tipos()
        self._revisar_estados()
        self.avisos = self._cuentas_lentas()

    def _revisar_nombres_de_reglas(self):
        """Al cargar, cada regla, cálculo, permiso y transición solo puede nombrar lo que existe.
        Así un error de escritura (ej. "clase.cupo >= nada") se ve al abrir el programa, y no
        días después, la primera vez que una orden hace revisar esa regla."""
        # Fuera de contar/sumar, una regla o un cálculo solo puede nombrar al tipo del que habla
        for d in self.derivados:
            de = d.objetivo[0]
            self._revisar_nombres(d.expresion, d.linea, {de: de} if de in self.tipos else {})
        for r in self.restricciones:
            if r.unico or r.cruce:
                tipo, datos = r.unico if r.unico else (r.cruce[0], (r.cruce[1], r.cruce[2], *r.cruce[3]))
                for dato in datos:
                    if dato not in self.tipos[tipo]["permitidos"]:
                        raise ErrorPacto(f'línea {r.linea}: {self._sin_dato(tipo, dato, self.tipos[tipo]["permitidos"])}')
                if r.unico_cuando:
                    self._revisar_cuando_de_unico(r, tipo)
            else:
                try:
                    de = self.tipo_de_regla(r.condicion)
                except ErrorPacto as e:
                    raise ErrorPacto(f"línea {r.linea}: {e}") from None
                self._revisar_nombres(r.condicion, r.linea, {de: de} if de else {}, r.texto)
        for x in self.permisos:
            clase, cual = x.accion[0], x.accion[1]
            if clase == "suceso":
                _, params, tipos = self.sucesos[cual]
                locales = {p: (t if t in self.tipos else None) for p, t in zip(params, tipos)}
            elif clase == "entrar":
                locales = {t: t for t in x.tipos_entrar}
            else:
                locales = {cual: cual} if cual in self.tipos else {}
            self._revisar_nombres(x.condicion, x.linea, {**locales, "actor": None},
                                  donde="un dato del suceso" if clase == "suceso" else None)
        for x in self.transiciones:
            if x.condicion is not None:
                self._revisar_nombres(x.condicion, x.linea, {x.tipo: x.tipo, "actor": None})
        for x in self.al_llegar:  # sin "actor": la aplica el reloj
            for expr in (x.expresion, x.condicion, x.momento):
                if expr is not None:
                    self._revisar_nombres(expr, x.linea, {x.tipo: x.tipo}, x.texto())
        for x in self.consecuencias:  # sin "actor": valen igual venga de quien venga el cambio
            for expr in (x.expresion, x.condicion):
                if expr is not None:
                    self._revisar_nombres(expr, x.linea, {x.tipo: x.tipo}, x.texto())
        for molde in self.tipos.values():
            for expr, linea in molde["al_crear"].values():
                self._revisar_nombres(expr, linea, {"actor": None})
        for a in self.reglas_de_aviso:  # sin "actor": un aviso vale venga de quien venga el cambio
            locales = {a.tipo: a.tipo, **({a.cada: a.cada} if a.cada else {})}
            for expr in (a.destino, a.cada_donde, a.texto):
                if expr is not None:
                    self._revisar_nombres(expr, a.linea, locales, "avisar " + a.escrito)

    # ---------- tipos revisados al cargar (fase c del núcleo propio) ----------
    # Con el árbol de cada expresión, Pacto deduce qué es cada valor: "numero", "texto", "sino",
    # "fecha", "momento", "dias", "lista", ("hecho", tipo) o ("fijo", nombre); None si no se sabe.
    # Solo da error cuando lo sabe con certeza (lo que no se sabe no se revisa), así nunca rechaza
    # un programa que funciona.

    def _revisar_tipos(self):
        """Al cargar: cadenas de datos (reserva.clase.cupoo), operaciones entre valores que no
        encajan ("caro" > 0, una fecha contra un momento) y funciones con datos que no son."""
        usuarios = [t for t, m in self.tipos.items() if m["secretos"]]
        actor = ("hecho", usuarios[0]) if len(usuarios) == 1 else None
        self._tipos_dato = {}
        self._tipos_por_uso = {}  # (tipo, dato) -> lo que piden las reglas que lo usan (False: no se sabe)
        self._nodos_de_dato = {}  # id(nodo tipo.dato) -> (tipo, dato), mientras se revisa
        casos = self._casos_para_tipos(actor)
        # Los cálculos dependen unos de otros: se deduce hasta que nada cambie, sin errores
        for _ in range(len(self.derivados) + 1):
            cambio = False
            for d in self.derivados:
                de = d.objetivo[0]
                locales = {de: ("hecho", de)} if de in self.tipos else {}
                t = self._tipo_de_expr(d.expresion, d.linea, locales, estricto=False)
                if self._tipos_dato.get(d.objetivo) != t:
                    self._tipos_dato[d.objetivo] = t
                    cambio = True
            if not cambio:
                break
        for expr, linea, locales, escrito in casos:
            self._tipo_de_expr(expr, linea, locales, estricto=True, escrito=escrito)
        for x in self.al_llegar:
            t = self._tipo_de_expr(x.momento, x.linea, {x.tipo: ("hecho", x.tipo)}, estricto=True, escrito=x.texto())
            if t is not None and t not in ("fecha", "momento"):
                raise ErrorPacto(f"línea {x.linea}: en «{x.texto()}», lo que llega debe ser una fecha o un "
                                 f"momento, y «{x.momento}» es {_DESCRIBIR_T(t)}")
        self._nodos_de_dato = None

    def _anotar_uso(self, nodo, esperado):
        """Un dato sin tipo conocido que una regla usa como número, fecha... (sumar(movimiento.monto),
        cotizacion.momento <= ahora): al crear o cambiar, ese dato debe ser de esa clase. Si dos
        reglas piden cosas distintas, no se sabe y no se revisa."""
        marcas = getattr(self, "_nodos_de_dato", None)
        clave = marcas.get(id(nodo)) if marcas else None
        if clave is None or clave in self._tipos_dato:
            return
        previo = self._tipos_por_uso.get(clave)
        self._tipos_por_uso[clave] = esperado if previo in (None, esperado) else False

    def _uso_en_operacion(self, op, a, ta, b, tb):
        for x, tx, ty in ((a, ta, tb), (b, tb, ta)):
            if tx is not None or ty is None:
                continue
            if op in ("<", "<=", ">", ">=") and ty in ("numero", "fecha", "momento", "texto"):
                self._anotar_uso(x, ty)
            elif op in ("+", "-", "*", "/", "//") and ty == "numero":
                self._anotar_uso(x, "numero")
            elif op == "+" and ty == "texto":
                self._anotar_uso(x, "texto")

    def _clase_esperada(self, tipo, dato):
        """(clase, de dónde sale) de un dato que no es un cálculo, o (None, None) si no se sabe."""
        if tipo not in self.tipos or dato in self.tipos or (tipo, dato) in getattr(self, "_tipos_dato", {}):
            return None, None
        uso = getattr(self, "_tipos_por_uso", {}).get((tipo, dato))
        if uso:
            return uso, "uso"
        try:
            t = self._tipo_del_dato(tipo, dato)
        except ErrorPacto:
            return None, None
        return (t, "molde") if isinstance(t, str) else (None, None)

    _ENCAJA = {
        "numero": lambda v: isinstance(v, (int, float)),
        "texto": lambda v: isinstance(v, str),
        "sino": lambda v: isinstance(v, bool),
        "fecha": lambda v: isinstance(v, dt.date) and not isinstance(v, dt.datetime),
        "momento": lambda v: isinstance(v, dt.datetime),
        "dias": lambda v: isinstance(v, dt.timedelta),
        "lista": lambda v: isinstance(v, list),
    }

    def _revisar_valor(self, tipo, nombre, dato, v):
        """Al crear o cambiar: un valor que no es de la clase que el dato lleva da un error claro
        antes de revisar permisos y reglas (si no, fallaría después, al calcular, con un mensaje
        que no dice qué estaba mal). Por el valor por defecto solo se rechaza un hecho (un suceso
        puede poner otra clase de valor a propósito); por lo que piden las reglas, cualquier valor
        que las haría fallar. Su valor por defecto siempre vale."""
        if v is None or isinstance(v, Secreto):
            return
        clase, origen = self._clase_esperada(tipo, dato)
        encaja = self._ENCAJA.get(clase)
        if encaja is None or encaja(v):
            return
        if origen == "molde" and not isinstance(v, Objeto):
            return
        defectos = self.tipos[tipo]["defectos"]
        if dato in defectos and _mismo_valor(v, defectos[dato]):
            return
        if isinstance(v, Objeto):
            es = f"{v._nombre} es un hecho" + (f" (de tipo {v._tipo})" if v._tipo else "")
        else:
            es = f"{formato(v)} es {_DESCRIBIR_T(t) if (t := self._tipo_de_valor(v)) else 'otra cosa'}"
        raise ErrorPacto(f"{nombre}.{dato} debe ser {_DESCRIBIR[clase]}, y {es}")

    def _casos_para_tipos(self, actor):
        """[(expresión, línea, nombres locales con su tipo, como se escribió)] de todo el programa."""
        casos = []
        for d in self.derivados:
            de = d.objetivo[0]
            casos.append((d.expresion, d.linea, {de: ("hecho", de)} if de in self.tipos else {}, None))
        for r in self.restricciones:
            if not r.unico:
                de = self.tipo_de_regla(r.condicion)
                casos.append((r.condicion, r.linea, {de: ("hecho", de)} if de else {}, r.texto))
        for x in self.permisos:
            clase, cual = x.accion[0], x.accion[1]
            if clase == "suceso":
                _, params, tipos = self.sucesos[cual]
                locales = {p: self._tipo_declarado(t) for p, t in zip(params, tipos)}
            elif clase == "entrar":
                locales = {t: ("hecho", t) for t in x.tipos_entrar}
            else:
                locales = {cual: ("hecho", cual)} if cual in self.tipos else {}
            casos.append((x.condicion, x.linea, {**locales, "actor": actor}, None))
        for x in self.transiciones:
            if x.condicion is not None:
                casos.append((x.condicion, x.linea, {x.tipo: ("hecho", x.tipo), "actor": actor}, None))
        for x in self.consecuencias:
            for expr in (x.expresion, x.condicion):
                if expr is not None:
                    casos.append((expr, x.linea, {x.tipo: ("hecho", x.tipo)}, x.texto()))
        for nombre, molde in self.tipos.items():
            for expr, linea in molde["al_crear"].values():
                casos.append((expr, linea, {"actor": actor}, None))
        for a in self.reglas_de_aviso:
            locales = {a.tipo: ("hecho", a.tipo), **({a.cada: ("hecho", a.cada)} if a.cada else {})}
            for expr in (a.destino, a.cada_donde, a.texto):
                if expr is not None:
                    casos.append((expr, a.linea, locales, "avisar " + a.escrito))
        for x in self.al_llegar:
            locales = {x.tipo: ("hecho", x.tipo)}
            for expr in (x.expresion, x.condicion):
                if expr is not None:
                    casos.append((expr, x.linea, locales, x.texto()))
        for m in self.migraciones:
            for clase, tipo, _, extra, linea in m.pasos:
                if clase == "poner":
                    for expr in extra:
                        if expr is not None:
                            casos.append((expr, linea, {tipo: ("hecho", tipo)}, None))
        return casos

    def _tipo_declarado(self, t):
        """El tipo de un dato de suceso declarado (p: producto, n: numero)."""
        if t in self.tipos:
            return ("hecho", t)
        return t if t in ("numero", "texto", "fecha", "momento") else None

    @staticmethod
    def _tipo_de_valor(v):
        if isinstance(v, bool):
            return "sino"
        if isinstance(v, (int, float)):
            return "numero"
        if isinstance(v, str):
            return "texto" if v != "" else None  # "" suele ser "vacío": también lo usan las referencias
        if isinstance(v, dt.datetime):
            return "momento"
        if isinstance(v, dt.date):
            return "fecha"
        if isinstance(v, dt.timedelta):
            return "dias"
        if isinstance(v, list):
            return "lista"
        if isinstance(v, Objeto):
            return ("hecho", v._tipo) if v._tipo else ("fijo", v._nombre)
        return None

    def _tipo_del_dato(self, de, dato):
        """El tipo de un dato de un tipo (o de un hecho fijo), o None si no se sabe."""
        if de in self.tipos:
            molde = self.tipos[de]
            if (de, dato) in self._tipos_dato:  # calculado
                return self._tipos_dato[(de, dato)]
            if dato in molde["secretos"]:
                return None
            if dato in self.tipos:  # reserva.clase apunta a una clase
                return ("hecho", dato)
            if (de, dato) in getattr(self, "_estados", {}):
                return "texto"
            if dato in molde["al_crear"]:
                expr, linea = molde["al_crear"][dato]
                return self._tipo_de_expr(expr, linea, {"actor": None}, estricto=False)
            if dato in molde["defectos"]:
                return self._tipo_de_valor(molde["defectos"][dato])
            return None
        if (de, dato) in self._tipos_dato:
            return self._tipos_dato[(de, dato)]
        o = self.hechos.get(de)
        return self._tipo_de_valor(o._campos.get(dato)) if o is not None else None

    def _tipo_de_expr(self, expr, linea, locales, estricto, escrito=None):
        try:
            nodo = self.arbol(expr)
        except ErrorPacto as e:
            if estricto:
                raise ErrorPacto(f"línea {linea}: {e}") from None
            return None
        contexto = (linea, escrito or expr, estricto)
        return self._tipo_nodo(nodo, locales, contexto)

    def _falla(self, contexto, texto):
        linea, escrito, estricto = contexto
        if estricto:
            raise ErrorPacto(f"línea {linea}: en «{escrito}», {texto}")

    def _tipo_nodo(self, nodo, locales, ctx):
        clase = nodo[0]
        if clase == "num":
            return "numero"
        if clase == "texto":
            return "texto"
        if clase == "logico":
            return "sino"
        if clase == "nombre":
            n = nodo[1]
            if n in locales:
                return locales[n]
            if n == "hoy":
                return "fecha"
            if n == "ahora":
                return "momento"
            o = self.hechos.get(n)
            if o is not None and o._tipo is None:
                return ("fijo", n)
            return None
        if clase == "dato":
            base = self._tipo_nodo(nodo[1], locales, ctx)
            k = nodo[2]
            if base is None:
                return None
            if isinstance(base, tuple):
                de = base[1]
                if base[0] == "hecho":
                    datos = set(self.tipos[de]["permitidos"]) | {c for t, c in self._tipos_dato if t == de} \
                        | {d.objetivo[1] for d in self.derivados if d.objetivo[0] == de}
                    quien = f"{_escrito(nodo[1])} es de tipo {de}, y ese tipo"
                else:
                    o = self.hechos[de]
                    datos = set(o._campos) | {d.objetivo[1] for d in self.derivados if d.objetivo[0] == de}
                    quien = f"el hecho {de}"
                if k not in datos:
                    cerca = difflib.get_close_matches(k, sorted(datos), n=1, cutoff=0.6)
                    pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                    self._falla(ctx, f'{quien} no tiene el dato "{k}".{pista}')
                    return None
                t = self._tipo_del_dato(de, k)
                if t is None and base[0] == "hecho" and getattr(self, "_nodos_de_dato", None) is not None:
                    self._nodos_de_dato[id(nodo)] = (de, k)
                return t
            self._falla(ctx, f"{_escrito(nodo[1])} es {_DESCRIBIR[base]}: no tiene datos (no tiene «{k}»)")
            return None
        if clase in ("bin", "comparar"):
            if clase == "bin":
                pares = [(nodo[1], nodo[2], nodo[3])]
            else:
                pares = [(op, a, b) for op, a, b in zip(nodo[2], nodo[1], nodo[1][1:])]
            resultado = None
            tipos = {}
            for op, a, b in pares:
                ta = tipos[id(a)] if id(a) in tipos else self._tipo_nodo(a, locales, ctx)
                tb = self._tipo_nodo(b, locales, ctx)
                tipos[id(a)], tipos[id(b)] = ta, tb
                resultado = self._operar(op, a, ta, b, tb, ctx)
            return "sino" if clase == "comparar" else resultado
        if clase in ("y", "o"):
            tipos = {self._tipo_nodo(x, locales, ctx) for x in nodo[1]}
            return tipos.pop() if len(tipos) == 1 else None
        if clase == "no":
            self._tipo_nodo(nodo[1], locales, ctx)
            return "sino"
        if clase in ("menos", "mas"):
            t = self._tipo_nodo(nodo[1], locales, ctx)
            if t is not None and t not in ("numero", "sino", "dias"):
                signo = "-" if clase == "menos" else "+"
                self._falla(ctx, f"no se puede poner {signo} delante de {_DESCRIBIR_T(t)} ({_escrito(nodo[1])})")
                return None
            return "numero" if t == "sino" else t
        if clase == "si":
            tv, _, to = (self._tipo_nodo(x, locales, ctx) for x in nodo[1:])
            return tv if tv == to else None
        if clase == "lista":
            for x in nodo[1]:
                self._tipo_nodo(x, locales, ctx)
            return "lista"
        if clase == "tupla":
            for x in nodo[1]:
                self._tipo_nodo(x, locales, ctx)
            return None
        if clase == "indice":
            self._tipo_nodo(nodo[1], locales, ctx)
            self._tipo_nodo(nodo[2], locales, ctx)
            return None
        if clase == "llamada":
            return self._tipo_llamada(nodo, locales, ctx)
        if clase in ("contar", "sumar"):
            tipo = nodo[1]
            if tipo not in self.tipos:
                cerca = difflib.get_close_matches(tipo, list(self.tipos), n=1, cutoff=0.6)
                pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                self._falla(ctx, f'no existe el tipo "{tipo}".{pista}')
                return "numero"
            dentro = {**locales, tipo: ("hecho", tipo)}
            if nodo[-2] is not None:  # la condición
                self._tipo_nodo(nodo[-2], dentro, ctx)
            if clase == "sumar":
                t = self._tipo_nodo(nodo[2], dentro, ctx)
                if t is None:
                    self._anotar_uso(nodo[2], "numero")
                if t is not None and t not in ("numero", "sino"):
                    self._falla(ctx, f"sumar solo suma números, y {_escrito(nodo[2])} es {_DESCRIBIR_T(t)}")
            return "numero"
        return None

    def _operar(self, op, a, ta, b, tb, ctx):
        """El tipo de "a op b", o un error si con esos tipos no se puede (se prueba con un valor de
        muestra de cada tipo: lo mismo que pasaría al calcular)."""
        self._uso_en_operacion(op, a, ta, b, tb)
        if ta is None or tb is None:
            return None
        if op == "%" and ta == "texto":
            return "texto"  # "%s" % x arma un texto: depende del texto, no se revisa
        try:
            valor = _OPERACIONES[op](_muestra(ta), _muestra(tb))
        except TypeError:
            self._falla(ctx, f"no se puede usar {op} entre {_DESCRIBIR_T(ta)} ({_escrito(a)}) "
                             f"y {_DESCRIBIR_T(tb)} ({_escrito(b)})")
            return None
        except (ArithmeticError, ValueError):
            return None
        return self._tipo_de_valor(valor) if not isinstance(valor, _Muestra) else None

    def _tipo_llamada(self, nodo, locales, ctx):
        _, nombre, args, nombrados = nodo
        tipos = [self._tipo_nodo(x, locales, ctx) for x in args]
        for _, v in nombrados:
            self._tipo_nodo(v, locales, ctx)
        firma = _FIRMAS.get(nombre)
        if firma is None or nombre not in self.entorno or nombre in self.extensiones:
            return None
        esperados, sale = firma
        if not nombrados and len(args) not in esperados["cuantos"]:
            cuantos = " o ".join(str(n) for n in sorted(esperados["cuantos"]))
            self._falla(ctx, f"{nombre}() recibe {cuantos} dato(s), y aquí le das {len(args)}")
            return None
        for i, (t, x) in enumerate(zip(tipos, args)):
            validos = esperados["datos"][min(i, len(esperados["datos"]) - 1)]
            if t is not None and validos is not None and t not in validos:
                self._falla(ctx, f"{nombre}() necesita {' o '.join(_DESCRIBIR_T(v) for v in validos)}, "
                                 f"y {_escrito(x)} es {_DESCRIBIR_T(t)}")
                return None
        if nombre == "fecha" and args and args[0][0] == "texto":  # fecha("2026-11-20"): se lee ya
            try:
                return self._tipo_de_valor(_a_fecha(args[0][1]))
            except ErrorPacto as e:
                self._falla(ctx, str(e))
                return None
        if nombre in ("minimo", "maximo"):
            return tipos[0] if len(set(tipos)) == 1 and len(tipos) > 1 else None
        return sale

    def _cuentas_lentas(self):
        """Las cuentas por hecho (ej. por socio) que no pueden usar un índice: cada cambio en un
        libro se vuelve a revisar una vez por cada socio. Pacto lo avisa al cargar, con la línea
        y una forma de escribirla que sí es rápida. Devuelve [(línea, texto del aviso)]."""
        avisos = []
        casos = [(d.expresion, d.linea, d.objetivo[0]) for d in self.derivados if d.objetivo[0] in self.tipos]
        for r in self.restricciones:
            if not r.unico:
                try:
                    de_afuera = self.tipo_de_regla(r.condicion)
                except ErrorPacto:
                    continue
                if de_afuera:
                    casos.append((r.condicion, r.linea, de_afuera))
        for expr, linea, de_afuera in casos:
            for clase, texto, tipo, condicion in _cuentas_con_donde(expr):
                if tipo == de_afuera or tipo not in self.tipos or not _menciona(de_afuera, condicion):
                    continue  # no depende de quién cuenta: es una sola cuenta compartida, y es rápida
                forma = _forma_de_grupo(tipo, condicion)
                if clase == "sumar":
                    rapida = forma and len(forma[1]) == 1 and not forma[2]
                else:
                    rapida = forma or _forma_de_rango(tipo, condicion)
                if not rapida:
                    avisos.append((linea, f"«{texto}» revisa cada {tipo} una vez por cada {de_afuera}, así "
                                          f"que se vuelve lenta con muchos datos. Para que sea rápida: "
                                          f"{_sugerencia_de_indice(clase, tipo, condicion, de_afuera)}"))
        return avisos

    def _revisar_cuando_de_unico(self, r, tipo):
        """ "es único cuando X": X solo puede leer datos del mismo hecho (reserva.estado), porque
        se vuelve a mirar solo cuando cambia ese hecho. Un dato de otro (reserva.clase.estado),
        una cuenta o el reloj cambiarían sin que nadie toque la reserva."""
        cond = r.unico_cuando
        self._revisar_nombres(cond, r.linea, {tipo: tipo}, r.texto)
        arbol = ast.parse(traducir(preparar(cond)[0]).strip(), mode="eval")
        for nodo in ast.walk(arbol):
            malo = None
            if isinstance(nodo, ast.Attribute) and not (isinstance(nodo.value, ast.Name) and nodo.value.id == tipo):
                malo = "un dato de otro hecho"
            elif isinstance(nodo, ast.Name) and (nodo.id in self.hechos or nodo.id in ("hoy", "ahora")
                                                 or nodo.id.startswith("__")):
                malo = f'"{nodo.id}"' if not nodo.id.startswith("__") else "una cuenta"
            if malo:
                raise ErrorPacto(f'línea {r.linea}: en «{r.texto}», el "cuando" solo puede usar datos de '
                                 f'{tipo} (ej. {tipo}.estado), no {malo}: se revisa solo cuando cambia ese hecho')

    def _sin_dato(self, de, dato, datos):
        """Mensaje para "x.dato" cuando x no tiene ese dato, con el nombre más parecido."""
        cerca = difflib.get_close_matches(dato, sorted(datos), n=1, cutoff=0.6)
        quien = f"un {de}" if de in self.tipos else f'"{de}"'
        return f'{quien} no tiene el dato "{dato}"' + (f'. ¿Quisiste decir "{cerca[0]}"?' if cerca else "")

    def _revisar_nombres(self, expr, linea, locales, texto=None, donde=None):
        """Revisa que cada nombre suelto de la expresión exista (un hecho, una función, o un
        nombre que vale ahí: el tipo de la regla, los datos del suceso, "actor"), y que cada
        "x.dato" directo exista cuando se sabe qué es x. locales: nombre -> tipo (o None)."""
        texto = texto or expr
        try:
            arbol = ast.parse(traducir(preparar(expr)[0]).strip(), mode="eval")
        except (SyntaxError, ErrorPacto):
            raise ErrorPacto(f"línea {linea}: no entiendo cómo está escrito «{texto}»") from None
        # Los nombres de dentro de contar(...) y sumar(...) son el tipo que se cuenta
        locales = dict(locales)
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Lambda):
                for a in nodo.args.args:
                    locales[a.arg] = a.arg if a.arg in self.tipos else None
        hechos_calculados = {}
        for d in self.derivados:
            hechos_calculados.setdefault(d.objetivo[0], set()).add(d.objetivo[1])
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id in self.extensiones \
                    and not nodo.keywords and not any(isinstance(a, ast.Starred) for a in nodo.args):
                if falla := self.extensiones[nodo.func.id].admite(len(nodo.args)):
                    raise ErrorPacto(f"línea {linea}: en «{texto}», {falla}")
            if isinstance(nodo, ast.Name) and nodo.id not in locales and nodo.id not in self.hechos \
                    and nodo.id not in self.entorno:
                raise ErrorPacto(f"línea {linea}: en «{texto}», {self._nombre_que_no_vale(nodo.id, locales, donde)}")
            if isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name):
                base, dato = nodo.value.id, nodo.attr
                if base in locales:
                    if locales[base] is None:
                        continue  # no se sabe de qué tipo es (ej. "actor"): se verá al usarla
                    datos = self.tipos[locales[base]]["permitidos"]
                    de = locales[base]
                elif base in self.hechos:
                    datos = set(self.hechos[base]._campos) | hechos_calculados.get(base, set())
                    de = base
                else:
                    continue
                if dato not in datos:
                    raise ErrorPacto(f"línea {linea}: en «{texto}», {self._sin_dato(de, dato, datos)}")
        for nodo in ast.walk(arbol):
            if falla := self._texto_de_estado_mal(nodo, locales):
                raise ErrorPacto(f"línea {linea}: en «{texto}», {falla}")

    # ---------- estados: lo que se puede comprobar al cargar ----------
    def _mapa_de_estados(self):
        """(tipo, dato) -> los estados que puede tener: los de sus transiciones y con qué empieza."""
        estados = {}
        for x in self.transiciones:
            estados.setdefault((x.tipo, x.dato), set()).update((x.desde, x.hacia))
        for (tipo, dato), valores in estados.items():
            valores.update(v for v in self._estados_iniciales(tipo, dato) if v is not None)
        return estados

    def _revisar_estados(self):
        """Errores que se ven en el mapa de estados, sin ejecutar nada: un estado al que nunca se
        llega, y consecuencias, avisos o sucesos que hablan de un estado que no existe o al que
        ninguna transición lleva. Sin esto, esos errores no avisan: la regla nunca se cumple, la
        consecuencia rechaza la orden o el aviso no sale, con un mensaje que no dice por qué."""
        for (tipo, dato), estados in self._estados.items():
            de_aqui = [x for x in self.transiciones if (x.tipo, x.dato) == (tipo, dato)]
            inicio = [v for v in self._estados_iniciales(tipo, dato) if v is not None]
            vistos, pendientes = set(inicio), list(inicio)
            while pendientes:
                e = pendientes.pop()
                for x in de_aqui:
                    if x.desde == e and x.hacia not in vistos:
                        vistos.add(x.hacia)
                        pendientes.append(x.hacia)
            for e in sorted(estados - vistos, key=str):
                linea = min(x.linea for x in de_aqui if e in (x.desde, x.hacia))
                raise ErrorPacto(f'línea {linea}: {tipo}.{dato} nunca puede llegar a {formato(e)}: empieza en '
                                 f'{", ".join(map(formato, inicio))} y ninguna transición lleva de ahí a '
                                 f'{formato(e)}. Agrega una ("{tipo}.{dato} pasa de ... a {formato(e)}") '
                                 f'o quita las que salen de {formato(e)}')
        for x in self.al_llegar:
            if x.expresion is None:
                if falla := self._estado_mal_escrito(x.tipo, x.dato, x.valor):
                    raise ErrorPacto(f"línea {x.linea}: en «{x.texto()}», {falla}")
                if (x.tipo, x.dato) in self._estados and not any(
                        (t.tipo, t.dato, t.hacia) == (x.tipo, x.dato, x.valor) for t in self.transiciones):
                    raise ErrorPacto(f'línea {x.linea}: el reloj llevaría {x.tipo}.{x.dato} a {formato(x.valor)}, '
                                     f'pero ninguna transición llega a {formato(x.valor)}: se rechazaría siempre')
        for x in self.consecuencias:
            if x.expresion is None:
                if falla := self._estado_mal_escrito(x.tipo, x.dato, x.valor):
                    raise ErrorPacto(f"línea {x.linea}: en «{x.texto()}», {falla}")
                if (x.tipo, x.dato) in self._estados and not any(
                        (t.tipo, t.dato, t.hacia) == (x.tipo, x.dato, x.valor) for t in self.transiciones):
                    raise ErrorPacto(f'línea {x.linea}: la consecuencia lleva {x.tipo}.{x.dato} a {formato(x.valor)}, '
                                     f'pero ninguna transición llega a {formato(x.valor)}: la orden que la dispare '
                                     f'se rechazaría siempre. Agrega "{x.tipo}.{x.dato} pasa de ... a {formato(x.valor)}"')
            de = x.tipo if x.ref is None else (x.ref if x.ref in self.tipos else None)
            if falla := self._estado_mal_escrito(de, x.ref_dato, x.disparo):
                raise ErrorPacto(f"línea {x.linea}: la consecuencia nunca se cumpliría: {falla}")
        for a in self.reglas_de_aviso:
            if a.disparo[0] == "pasa" and (falla := self._estado_mal_escrito(a.tipo, a.disparo[1], a.disparo[2])):
                raise ErrorPacto(f"línea {a.linea}: el aviso nunca se enviaría: {falla}")
        for nombre, (fuente, lineas) in self._fuente_suceso.items():
            _, params, tipos = self.sucesos[nombre]
            locales = {p: (t if t in self.tipos else None) for p, t in zip(params, tipos)}
            arbol = ast.parse(fuente)
            # Lo que el suceso pone siempre (no dentro de un "si"): "r.estado = "cancelada"".
            # Con eso que_puede sabe si el salto se puede dar desde el estado actual.
            self._saltos[nombre] = [
                (n.targets[0].value.id, n.targets[0].attr, n.value.value) for n in arbol.body[0].body
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Attribute)
                and isinstance(n.targets[0].value, ast.Name) and isinstance(n.value, ast.Constant)
                and (locales.get(n.targets[0].value.id), n.targets[0].attr) in self._estados]
            for nodo in ast.walk(arbol):  # "l = crear linea(...)": l es una linea
                if isinstance(nodo, ast.Assign) and isinstance(nodo.value, ast.Call) \
                        and isinstance(nodo.value.func, ast.Name) and nodo.value.func.id == "__crear" \
                        and nodo.value.args and isinstance(nodo.value.args[0], ast.Constant):
                    for t in nodo.targets:
                        if isinstance(t, ast.Name):
                            locales[t.id] = nodo.value.args[0].value
            for nodo in ast.walk(arbol):
                if falla := self._texto_de_estado_mal(nodo, locales):
                    linea = lineas[min(max(nodo.lineno - 2, 0), len(lineas) - 1)]
                    raise ErrorPacto(f'línea {linea}: en el suceso "{nombre}", {falla}')

    def _texto_de_estado_mal(self, nodo, locales):
        """Si el nodo compara (==, !=, en) o asigna un texto que no es un estado de ese dato, el
        mensaje; si no, None. Ej.: «reserva.clase.estado == "abierto"» con estados "abierta"."""
        pares = []
        if isinstance(nodo, ast.Compare):
            lados = [nodo.left, *nodo.comparators]
            for i, op in enumerate(nodo.ops):
                if isinstance(op, (ast.Eq, ast.NotEq)):
                    pares += [(lados[i], lados[i + 1]), (lados[i + 1], lados[i])]
                elif isinstance(op, (ast.In, ast.NotIn)):
                    pares.append((lados[i], lados[i + 1]))
        elif isinstance(nodo, ast.Assign):
            pares = [(t, nodo.value) for t in nodo.targets]
        for dato, valor in pares:
            if not isinstance(dato, ast.Attribute):
                continue
            raiz = dato.value
            while isinstance(raiz, ast.Attribute):
                raiz = raiz.value
            if isinstance(raiz, ast.Name) and raiz.id in self.hechos and raiz.id not in locales:
                continue  # un hecho fijo (tienda.estado) no es de ningún tipo con transiciones
            if isinstance(valor, ast.Constant):
                textos = [valor.value]
            elif isinstance(valor, (ast.List, ast.Tuple, ast.Set)):
                textos = [e.value for e in valor.elts if isinstance(e, ast.Constant)]
            else:
                continue
            for texto in textos:
                if falla := self._estado_mal_escrito(self._tipo_de_nodo(dato.value, locales), dato.attr, texto):
                    return falla
        return None

    def _tipo_de_nodo(self, nodo, locales):
        """De qué tipo es una expresión, si se puede saber: un nombre local con tipo, un tipo (dentro
        de contar) o un dato que se llama como un tipo ("reserva.clase" es una clase). Si no, None."""
        if isinstance(nodo, ast.Name):
            return locales[nodo.id] if nodo.id in locales else (nodo.id if nodo.id in self.tipos else None)
        if isinstance(nodo, ast.Attribute) and self._tipo_de_nodo(nodo.value, locales) is not None:
            return nodo.attr if nodo.attr in self.tipos else None
        return None

    def _estado_mal_escrito(self, tipo, dato, valor):
        """El mensaje si "valor" no puede ser un estado de tipo.dato; None si puede o no se sabe.
        Sin tipo conocido solo se queja si todos los tipos con ese dato tienen transiciones en él
        y ninguno tiene ese estado (así no confunde el "estado" de un tipo sin transiciones)."""
        if not isinstance(valor, str):
            return None
        if tipo is not None:
            if (tipo, dato) not in self._estados:
                return None
            validos, de = self._estados[(tipo, dato)], f"{tipo}.{dato}"
        else:
            con_dato = [t for t, molde in self.tipos.items() if dato in molde["permitidos"]]
            if not con_dato or any((t, dato) not in self._estados for t in con_dato):
                return None
            validos = set().union(*(self._estados[(t, dato)] for t in con_dato))
            de = f'"{dato}" en ningún tipo'
        if valor in validos:
            return None
        textos = sorted(v for v in validos if isinstance(v, str))
        parecido = difflib.get_close_matches(valor, textos, n=1, cutoff=0.6)
        return (f'{formato(valor)} no es un estado de {de} (los estados son: {", ".join(map(formato, sorted(validos, key=str)))})'
                + (f'. ¿Quisiste decir {formato(parecido[0])}?' if parecido else ""))

    def _nombre_que_no_vale(self, nombre, locales, donde):
        if nombre == "actor":
            return ('"actor" (quien da la orden) solo se puede usar en un permiso, una condición de '
                    'acción, una transición o un valor al crear')
        if nombre in self.tipos:
            return (f'"{nombre}" es un tipo, y aquí no se sabe de qué {nombre} se habla. '
                    f'Para hablar de todos, usa contar({nombre} donde ...) o sumar({nombre}.dato)')
        conocidos = set(self.hechos) | set(FUNCIONES) | set(self.extensiones) | {"hoy", "ahora"} | set(locales)
        cerca = difflib.get_close_matches(nombre, sorted(conocidos), n=1, cutoff=0.6)
        que = "un hecho, un tipo ni una función" if not donde else f"un hecho, un tipo, una función ni {donde}"
        return f'"{nombre}" no existe (no es {que})' + (f'. ¿Quisiste decir "{cerca[0]}"?' if cerca else "")

    def _hecho(self, n, t, bloque):
        m = re.fullmatch(r"hecho\s+(\w+)\s*:", t)
        if not m:
            raise ErrorPacto(f'línea {n}: se esperaba "hecho nombre:"')
        nombre = m.group(1)
        obj = self.hechos[nombre]  # ya creado en cargar(), vacío
        for n2, _, t2 in bloque:
            m2 = re.fullmatch(r"(\w+)\s*=\s*(.+)", t2)
            if not m2:
                raise ErrorPacto(f'línea {n2}: dentro de un hecho cada línea debe ser "dato = valor"')
            _nombre_de_dato(m2.group(1), n2)
            setattr(obj, m2.group(1), self.evaluar(m2.group(2), n2))
            self.origen[(nombre, m2.group(1))] = {"tipo": "inicial", "linea": int(n2)}
            if Linea.con_archivo and n2.archivo:
                self.origen[(nombre, m2.group(1))]["archivo"] = n2.archivo

    def _tipo(self, n, t, bloque):
        m = re.fullmatch(r"tipo\s+(\w+)\s*:", t)
        if not m:
            raise ErrorPacto(f'línea {n}: se esperaba "tipo nombre:"')
        nombre = m.group(1)
        if nombre in self.hechos or nombre in self.tipos or nombre in RESERVADAS:
            raise ErrorPacto(f'línea {n}: el nombre "{nombre}" ya está en uso')
        campos, defectos, secretos, al_crear = [], {}, set(), {}
        for n2, _, t2 in bloque:
            if m2 := re.fullmatch(r"(\w+)(?:\s*=.*|\s+secreta)?", t2):
                _nombre_de_dato(m2.group(1), n2)
                if (nombre, m2.group(1)) in self._lineas_datos:
                    raise ErrorPacto(f'línea {n2}: el tipo "{nombre}" ya tiene el dato "{m2.group(1)}" '
                                     f'(línea {self._lineas_datos[(nombre, m2.group(1))]}): cada dato va una sola vez')
                self._lineas_datos[(nombre, m2.group(1))] = n2
            if m2 := re.fullmatch(r"(\w+)\s+secreta", t2):  # una clave: se guarda solo su huella
                campos.append(m2.group(1))
                secretos.add(m2.group(1))
            elif m2 := re.fullmatch(r"(\w+)\s*=\s*(.+)", t2):
                campos.append(m2.group(1))
                codigo = self._codigo(m2.group(2))
                if codigo is not None and "actor" in _nombres_usados(codigo):
                    # ej. "cajero = actor": quien da la orden; se calcula al crear cada hecho
                    defectos[m2.group(1)] = None
                    al_crear[m2.group(1)] = (m2.group(2), n2)
                else:
                    defectos[m2.group(1)] = self.evaluar(m2.group(2), n2)
                    if self._usa_reloj(self._codigo(m2.group(2))):  # ej. "fecha = ahora": se calcula al crear
                        al_crear[m2.group(1)] = (m2.group(2), n2)
            elif re.fullmatch(r"\w+", t2):
                campos.append(t2)
            else:
                raise ErrorPacto(f'línea {n2}: dentro de un tipo cada línea es "dato", '
                                 f'"dato = valor por defecto" o "dato secreta"')
        if not campos:
            raise ErrorPacto(f'línea {n}: el tipo "{nombre}" no tiene datos')
        self.tipos[nombre] = {"campos": campos, "defectos": defectos, "permitidos": set(campos),
                              "secretos": frozenset(secretos), "al_crear": al_crear}

    def _consecuencia(self, acuerdo, n, tipo, dato, resto):
        """Lee "<valor> cuando [su] x.dato pasa a <valor> [solo si condición]" (lo que sigue a
        "tipo.dato pasa a"). Devuelve False si no tiene esa forma. "cuando" y "solo si" se buscan
        fuera de comillas y paréntesis, así un texto puede llevar esas palabras."""
        partes = _separar(resto, "cuando")
        if len(partes) != 2 or not partes[0]:
            return False
        valor, disparo = partes
        condicion = None
        trozos = _separar(disparo, "solo si")
        if len(trozos) == 2:
            disparo, condicion = trozos
            if not condicion:
                return False
        if m := re.fullmatch(r"llega\s+(.+)", disparo, re.S):  # lo dispara la hora
            momento = m.group(1).strip()
            for expr in (valor, momento, condicion):
                if expr is not None and self._codigo(expr) is None:
                    raise ErrorPacto(f'línea {n}: no entiendo cómo está escrito «{expr}»')
            codigo = self._codigo(valor)
            fijo, expresion = (None, valor) if _nombres_usados(codigo) else (self.evaluar(valor, n), None)
            self.al_llegar.append(AlLlegar(acuerdo, tipo, dato, fijo, expresion, momento, condicion, n))
            return True
        m = re.fullmatch(rf"(su\s+)?(\w+)\.(\w+)\s+pasa a\s+({_TEXTO}|[^\s]+)", disparo)
        if not m:
            return False
        su, ref, ref_dato, valor_disparo = m.groups()
        if not su:
            if ref != tipo:
                raise ErrorPacto(f'línea {n}: sin "su", la consecuencia la dispara el mismo {tipo} '
                                 f'(ej. "cuando {tipo}.{ref_dato} pasa a ..."); si es otro hecho al que '
                                 f'apunta, se escribe "cuando su {ref}.{ref_dato} pasa a ..."')
            if ref_dato == dato:
                raise ErrorPacto(f'línea {n}: {tipo}.{dato} no puede cambiar porque cambió él mismo: '
                                 f'daría vueltas sin terminar')
            ref = None
        codigo = self._codigo(valor)
        if codigo is None:
            raise ErrorPacto(f'línea {n}: no entiendo cómo está escrito «{valor}»')
        if _nombres_usados(codigo):  # usa algo (ahora, venta.total): se calcula al aplicarla
            fijo, expresion = None, valor
        else:
            fijo, expresion = self.evaluar(valor, n), None
        self.consecuencias.append(Consecuencia(acuerdo, tipo, dato, fijo, ref, ref_dato,
                                               self.evaluar(valor_disparo, n), n, condicion, expresion))
        return True

    _FORMA_AVISO = ('se escribe "avisar destino cuando tipo.dato pasa a valor: texto" (ej. avisar '
                    'viaje.pasajero cuando viaje.estado pasa a "llego": "Tu conductor llegó"), o "avisar '
                    'cada tipo [donde condición] cuando se crea un tipo: texto"')

    def _aviso(self, acuerdo, n, resto):
        """Lee lo que sigue a "avisar"."""
        partes = _partir_en(resto, ":")
        if partes is None or not all(partes):
            raise ErrorPacto(f"línea {n}: {self._FORMA_AVISO}")
        izquierda, texto = partes
        trozos = _separar(izquierda, "cuando")
        if len(trozos) != 2 or not all(trozos):
            raise ErrorPacto(f"línea {n}: {self._FORMA_AVISO}")
        destino, disparo = trozos
        valor = rf"({_TEXTO}|[^\s]+)"
        if m := re.fullmatch(rf"(\w+)\.(\w+)\s+pasa a\s+{valor}", disparo):
            tipo, forma = m.group(1), ("pasa", m.group(2), self.evaluar(m.group(3), n))
        elif m := re.fullmatch(r"se crea (?:un|una)\s+(\w+)", disparo):
            tipo, forma = m.group(1), ("crea",)
        else:
            raise ErrorPacto(f"línea {n}: {self._FORMA_AVISO}")
        cada = cada_donde = None
        if m := re.fullmatch(r"cada\s+(\w+)(?:\s+donde\s+(.+))?", destino):
            cada, cada_donde, destino = m.group(1), m.group(2), None
        for expr in (destino, cada_donde, texto):
            if expr is not None:
                try:
                    compile(traducir(preparar(expr)[0]), "<pacto>", "eval")
                except SyntaxError:
                    raise ErrorPacto(f'línea {n}: no entiendo cómo está escrito «{expr}»') from None
        return Aviso(acuerdo, n, tipo, forma, destino, cada, cada_donde, texto, resto)

    def _acuerdo(self, n, t, bloque):
        m = re.fullmatch(r"acuerdo\s+(\w+)\s*:", t)
        if not m:
            raise ErrorPacto(f'línea {n}: se esperaba "acuerdo nombre:"')
        if not bloque:
            raise ErrorPacto(f'línea {n}: el acuerdo "{m.group(1)}" está vacío')
        nombre, ultima = m.group(1), None
        valor = rf"({_TEXTO}|[^\s]+)"
        for n2, _, t2 in bloque:
            if m2 := re.fullmatch(rf"(\w+)\.(\w+)\s+pasa de\s+{valor}\s+a\s+{valor}(?:\s+solo si\s+(.+))?", t2):
                tipo, dato, desde, hacia, condicion = m2.groups()
                ultima = Transicion(nombre, tipo, dato, self.evaluar(desde, n2), self.evaluar(hacia, n2), condicion, n2)
                self.transiciones.append(ultima)
            elif (m2 := re.fullmatch(r"(\w+)\.(\w+)\s+pasa a\s+(.+)", t2)) and self._consecuencia(nombre, n2, *m2.groups()):
                ultima = None
            elif m2 := re.fullmatch(r"(\w+)\.(\w+)\s+pasa a\b.*", t2):
                raise ErrorPacto(f'línea {n2}: se escribe "tipo.dato pasa a valor cuando su otro.dato pasa a valor" '
                                 f'(ej. reserva.estado pasa a "cancelada" cuando su clase.estado pasa a "cancelada"), '
                                 f'o con el mismo hecho: "venta.pagada_en pasa a ahora cuando venta.estado pasa a '
                                 f'"pagada"", y si hace falta, al final "solo si condición"')
            elif m2 := re.fullmatch(r"(\w+)\.(\w+)\s+se elimina con\b.*", t2):
                self._al_eliminar[(m2.group(1), m2.group(2))] = ("se elimina", n2, nombre)
                ultima = None
            elif m2 := re.fullmatch(r"(\w+)\.(\w+)\s+se vac[ií]a al eliminar", t2):
                self._al_eliminar[(m2.group(1), m2.group(2))] = ("se vacía", n2, nombre)
                ultima = None
            elif m2 := re.fullmatch(r"(\w+)\.(\w+)\s+empieza en\s+(.+)", t2):
                valores = [self.evaluar(v.strip(), n2) for v in _separar_comas(m2.group(3))]
                self._iniciales.setdefault((m2.group(1), m2.group(2)), []).extend(valores)
                ultima = None
            elif m2 := re.fullmatch(r"entrar\s+pide\s+c[óo]digo(?:\s+cuando\s+(.+))?", t2):
                if self.codigo_entrada:
                    raise ErrorPacto(f'línea {n2}: "entrar pide código" ya está en la línea {self.codigo_entrada[1]}')
                self.codigo_entrada = (m2.group(1), n2, nombre)
                ultima = None
            elif m2 := re.fullmatch(r"el\s+c[óo]digo\s+de\s+entrada\s+vence\s+en\s+(\d+)\s+minutos?", t2):
                if not 1 <= int(m2.group(1)) <= 60:
                    raise ErrorPacto(f'línea {n2}: el código de entrada vence entre 1 y 60 minutos')
                self.codigo_minutos = int(m2.group(1))
                ultima = None
            elif m2 := re.fullmatch(r"enviar\s+c[óo]digos\s+de\s+entrada\s+a\s+([A-Z][A-Z0-9_]*)", t2):
                self.codigo_envio = (m2.group(1), n2)
                ultima = None
            elif t2.startswith("avisar "):
                self.reglas_de_aviso.append(self._aviso(nombre, n2, t2[len("avisar "):].strip()))
                ultima = None
            elif t2.startswith("enviar "):
                m2 = re.fullmatch(r"enviar\s+avisos\s+de\s+(\w+)\s+a\s+([A-Z][A-Z0-9_]*)", t2)
                if not m2:
                    raise ErrorPacto(f'línea {n2}: se escribe "enviar avisos de tipo a VARIABLE": la dirección va en '
                                     f'esa variable de entorno, en mayúsculas (ej. enviar avisos de pasajero a '
                                     f'PUENTE_WHATSAPP)')
                if m2.group(1) in self.envios:
                    raise ErrorPacto(f'línea {n2}: los avisos de {m2.group(1)} ya se envían a '
                                     f'{self.envios[m2.group(1)][0]} (línea {self.envios[m2.group(1)][1]})')
                self.envios[m2.group(1)] = (m2.group(2), n2, nombre)
                ultima = None
            elif m2 := re.fullmatch(r"siempre\s+(.+?)\s+solo si\s+(.+)", t2):
                ultima = Permiso(nombre, _leer_accion(m2.group(1), n2), m2.group(2), n2)
                self.permisos.append(ultima)
            elif m2 := re.fullmatch(r"siempre\s+(\w+)\.(\w+)\s+es\s+[úu]nico(?:\s+cuando\s+(.+))?", t2):
                ultima = Restriccion(nombre, t2[len("siempre "):], n2, unico=(m2.group(1), (m2.group(2),)))
                ultima.unico_cuando = m2.group(3)
                self.restricciones.append(ultima)
            elif re.search(r"\bno\s+se\s+cruzan\b", t2):
                # "cita.inicio a cita.fin no se cruzan por cita.medico cuando ...": dos hechos del mismo
                # grupo no ocupan el mismo tiempo. Por dentro la condición es "verdadero": se revisa aparte.
                ultima = Restriccion(nombre, "verdadero", n2)
                ultima.texto = t2[len("siempre "):] if t2.startswith("siempre ") else t2
                ultima.cruce, ultima.unico_cuando = _datos_de_cruce(t2, n2)
                self.restricciones.append(ultima)
            elif m2 := re.fullmatch(r"siempre\s+(.+?)\s+juntos\s+son\s+[úu]nicos(?:\s+cuando\s+(.+))?", t2):
                # "reserva.socio y reserva.clase juntos son únicos": la combinación no se repite
                ultima = Restriccion(nombre, t2[len("siempre "):], n2, unico=_datos_juntos(m2.group(1), n2))
                ultima.unico_cuando = m2.group(2)
                self.restricciones.append(ultima)
            elif m2 := re.fullmatch(r"siempre\s+(?:cada\s+)?(.+)", t2):
                # "X cuando Y": la regla solo se revisa cuando se cumple Y (por dentro: no (Y) o (X))
                partes = _separar(m2.group(1), "cuando")
                if len(partes) > 2 or not all(partes):
                    raise ErrorPacto(f'línea {n2}: se escribe "siempre regla cuando condición" (un solo "cuando")')
                condicion = f"no ({partes[1]}) o ({partes[0]})" if len(partes) == 2 else partes[0]
                ultima = Restriccion(nombre, condicion, n2)
                ultima.texto = m2.group(1)  # como se escribió: así se muestra
                self.restricciones.append(ultima)
            elif m2 := re.fullmatch(r"si no\s*:\s*(.+)", t2):
                if ultima is None or ultima.mensaje is not None:
                    raise ErrorPacto(f'línea {n2}: un "si no" debe ir justo después de un "siempre"')
                ultima.mensaje = str(self.evaluar(m2.group(1), n2))
            elif m2 := re.fullmatch(r"(\w+)\.(\w+)\s+es\s+(.+)", t2):
                self.derivados.append(Derivado(nombre, (m2.group(1), m2.group(2)), m2.group(3), n2))
                ultima = None
            else:
                raise ErrorPacto(
                    f'línea {n2}: en un acuerdo se escribe "siempre condición", '
                    f'"siempre acción solo si condición", "tipo.dato pasa de A a B", '
                    f'"tipo.dato se elimina con ...", "tipo.dato se vacía al eliminar", '
                    f'"si no: mensaje" o "hecho.dato es cálculo"'
                )

    def _suceso(self, n, t, bloque):
        m = re.fullmatch(r"suceso\s+(\w+)\s*\(([^)]*)\)\s*:", t)
        if not m:
            raise ErrorPacto(f'línea {n}: se esperaba "suceso nombre(datos):"')
        nombre = m.group(1)
        params, declarados = [], []
        for p in [p.strip() for p in m.group(2).split(",") if p.strip()]:
            mp = re.fullmatch(r"(\w+)(?:\s*:\s*(\w+))?", p)
            if not mp:
                raise ErrorPacto(f'línea {n}: "{p}" no es un dato válido (se escribe "dato" o "dato: tipo")')
            params.append(_nombre_de_dato(mp.group(1), n))
            declarados.append(mp.group(2))
        if not bloque:
            raise ErrorPacto(f'línea {n}: el suceso "{nombre}" está vacío')
        base = bloque[0][1]
        cuerpo = []
        for n2, s2, t2 in bloque:
            if s2 < base:
                raise ErrorPacto(f"línea {n2}: la sangría no coincide con el resto del suceso")
            # "crear linea(venta=v, ...)" o "l = crear linea(...)": crea un hecho con nombre propio
            if mc := re.fullmatch(r"(?:([^\W\d]\w*)\s*=\s*)?crear\s+(\w+)\s*\((.*)\)", t2):
                variable, tipo_nuevo, datos = mc.groups()
                if tipo_nuevo not in self.tipos:
                    raise ErrorPacto(f'línea {n2}: no existe el tipo "{tipo_nuevo}"')
                t2 = (f"{variable} = " if variable else "") + \
                    f'__crear("{tipo_nuevo}"' + (f", {datos}" if datos.strip() else "") + ")"
            cuerpo.append(" " * (s2 - base + 4) + traducir(preparar(t2)[0]))
        fuente = f"def __suceso({', '.join(params)}):\n" + "\n".join(cuerpo)
        # El código traducido a Python ya no se ejecuta: solo lo leen las revisiones de estados
        # (_revisar_estados) y de qué crea cada suceso. El suceso lo ejecuta _compilar_suceso.
        funcion = self._compilar_suceso(nombre, params, bloque)  # sus errores son los más claros
        try:
            ast.parse(fuente)
        except SyntaxError as e:
            linea = bloque[min(max((e.lineno or 2) - 2, 0), len(bloque) - 1)][0]
            raise ErrorPacto(f"línea {linea}: no entiendo cómo está escrito esto") from None
        # Si no se dijo el tipo: si un dato se usa como "dato.algo", es un hecho; si no, un número
        texto = " ".join(t2 for _, _, t2 in bloque)
        tipos = [d or ("hecho" if re.search(rf"\b{p}\.", texto) else "numero")
                 for p, d in zip(params, declarados)]
        self.sucesos[nombre] = (funcion, params, tipos)
        self._linea_suceso[nombre] = n
        self._fuente_suceso[nombre] = (fuente, [n2 for n2, _, _ in bloque])

    # ---------- cuerpos de los sucesos (sin exec) ----------
    # Cada renglón es una de estas formas, y el cuerpo se arma con el mismo compilador que las
    # expresiones:
    #   x.dato = valor        x.dato += valor (también -=, *=, /=)        variable = valor
    #   [variable =] crear tipo(dato=valor, ...)
    #   si condición:  /  sino si condición:  /  sino:   (con sangría debajo)
    _CAMBIO = {"+": operator.iadd, "-": operator.isub, "*": operator.imul, "/": operator.itruediv,
               "//": operator.ifloordiv, "%": operator.imod}

    def _compilar_suceso(self, nombre, params, bloque):
        """La función de un suceso: recibe sus datos y ejecuta su cuerpo, renglón por renglón."""
        variables = set(params)
        for _, _, t in bloque:  # como en Python: lo que se asigna en el suceso es local
            if m := re.match(r"([^\W\d]\w*)\s*=(?!=)", t):
                variables.add(m.group(1))
        ligados = frozenset(variables)
        pasos, i = self._renglones(bloque, 0, bloque[0][1], ligados)
        if i < len(bloque):
            raise ErrorPacto(f"línea {bloque[i][0]}: la sangría no coincide con el resto del suceso")
        cuantos = len(params)

        def suceso(*args):
            if len(args) != cuantos:
                raise TypeError(f"{nombre}() takes {cuantos} positional arguments but {len(args)} were given")
            a = dict(zip(params, args))
            for paso in pasos:
                paso(a)
        return suceso

    def _renglones(self, bloque, i, nivel, ligados):
        """Los pasos de los renglones con esa sangría, desde el i. Devuelve (pasos, siguiente i)."""
        pasos = []
        while i < len(bloque) and bloque[i][1] == nivel:
            n, _, t = bloque[i]
            if m := re.fullmatch(r"si\s+(.+):", t):
                ramas = []
                cuerpo, i = self._cuerpo_de(bloque, i, nivel, ligados)
                ramas.append((self._expresion_de_suceso(m.group(1), n, ligados), cuerpo))
                otro = None
                while i < len(bloque) and bloque[i][1] == nivel:
                    n2, _, t2 = bloque[i]
                    if m2 := re.fullmatch(r"sino\s+si\s+(.+):", t2):
                        cuerpo, i = self._cuerpo_de(bloque, i, nivel, ligados)
                        ramas.append((self._expresion_de_suceso(m2.group(1), n2, ligados), cuerpo))
                    elif re.fullmatch(r"sino\s*:", t2):
                        otro, i = self._cuerpo_de(bloque, i, nivel, ligados)
                        break
                    else:
                        break
                pasos.append(self._paso_si(ramas, otro))
                continue
            if re.match(r"sino\b", t):
                raise ErrorPacto(f'línea {n}: este "sino" no va después de un "si"')
            pasos.append(self._paso(n, t, ligados))
            i += 1
        return pasos, i

    def _cuerpo_de(self, bloque, i, nivel, ligados):
        """Los renglones con más sangría debajo de un "si", "sino si" o "sino"."""
        n = bloque[i][0]
        if i + 1 >= len(bloque) or bloque[i + 1][1] <= nivel:
            raise ErrorPacto(f"línea {n}: después de «{bloque[i][2]}» van renglones con más sangría")
        return self._renglones(bloque, i + 1, bloque[i + 1][1], ligados)

    @staticmethod
    def _paso_si(ramas, otro):
        def si(a):
            for condicion, cuerpo in ramas:
                if condicion(a):
                    for paso in cuerpo:
                        paso(a)
                    return
            if otro:
                for paso in otro:
                    paso(a)
        return si

    def _expresion_de_suceso(self, texto, n, ligados):
        try:
            return self._compilar(self.arbol(texto), ligados)[0]
        except ErrorPacto as e:
            raise ErrorPacto(f"línea {n}: {e}") from None

    def _paso(self, n, t, ligados):
        """Un renglón simple del suceso."""
        if mc := re.fullmatch(r"(?:([^\W\d]\w*)\s*=\s*)?crear\s+(\w+)\s*\((.*)\)", t):
            variable, tipo, datos = mc.groups()
            if tipo not in self.tipos:
                raise ErrorPacto(f'línea {n}: no existe el tipo "{tipo}"')
            crear = self.entorno["__crear"]
            try:
                nodo = self.arbol(f"__crear({datos})")
            except ErrorPacto as e:
                raise ErrorPacto(f"línea {n}: {e}") from None
            args = [self._expresion_de_suceso_nodo(x, ligados) for x in nodo[2]]
            claves = [(k, self._expresion_de_suceso_nodo(v, ligados)) for k, v in nodo[3]]

            def paso(a):
                hecho = crear(tipo, *[f(a) for f in args], **{k: f(a) for k, f in claves})
                if variable:
                    a[variable] = hecho
            return paso
        try:
            fichas = _fichas(t)
        except ErrorPacto as e:
            raise ErrorPacto(f"línea {n}: {e}") from None
        nivel, igual = 0, None
        for k, (clase, v, inicio) in enumerate(fichas):
            if v in "([":
                nivel += 1
            elif v in ")]":
                nivel -= 1
            elif clase == "signo" and v == "=" and nivel == 0:
                igual = k
                break
        if igual is None:  # una expresión sola (ej. una función de una extensión)
            f = self._expresion_de_suceso(t, n, ligados)
            return lambda a: f(a) and None
        op = fichas[igual - 1][1] if igual > 0 and fichas[igual - 1][0] == "signo" else None
        if op not in self._CAMBIO:
            op = None
        fin_izquierda = fichas[igual - 1][2] if op else fichas[igual][2]
        izquierda = t[:fin_izquierda].strip()
        derecha = t[fichas[igual][2] + 1:].strip()
        if not izquierda or not derecha:
            raise ErrorPacto(f"línea {n}: no entiendo cómo está escrito esto")
        valor = self._expresion_de_suceso(derecha, n, ligados)
        try:
            destino = self.arbol(izquierda)
        except ErrorPacto as e:
            raise ErrorPacto(f"línea {n}: {e}") from None
        cambio = self._CAMBIO[op] if op else None
        if destino[0] == "nombre":
            nombre = destino[1]
            if cambio:
                def paso(a):
                    a[nombre] = cambio(a[nombre], valor(a))
            else:
                def paso(a):
                    a[nombre] = valor(a)
            return paso
        if destino[0] == "dato":
            base, dato = self._expresion_de_suceso_nodo(destino[1], ligados), destino[2]
            if cambio:
                def paso(a):
                    hecho = base(a)
                    setattr(hecho, dato, cambio(getattr(hecho, dato), valor(a)))
            else:
                def paso(a):
                    setattr(base(a), dato, valor(a))
            return paso
        if destino[0] == "indice":
            base = self._expresion_de_suceso_nodo(destino[1], ligados)
            indice = self._expresion_de_suceso_nodo(destino[2], ligados)
            if cambio:
                def paso(a):
                    lista, k = base(a), indice(a)
                    lista[k] = cambio(lista[k], valor(a))
            else:
                def paso(a):
                    lista = base(a)
                    lista[indice(a)] = valor(a)
            return paso
        raise ErrorPacto(f"línea {n}: a la izquierda de «=» va un dato (ej. p.cantidad), y «{izquierda}» no lo es")

    def _expresion_de_suceso_nodo(self, nodo, ligados):
        return self._compilar(nodo, ligados)[0]

    # ---------- memoria ----------
    def _a_json(self, v):
        if isinstance(v, Secreto):
            return Secreto.TAPADO  # en el rastro de "por qué" no va ni la huella
        if isinstance(v, Objeto):
            return {"__hecho__": v._nombre}
        if isinstance(v, dt.datetime):
            return {"__momento__": v.isoformat()}
        if isinstance(v, dt.date):
            return {"__fecha__": v.isoformat()}
        if isinstance(v, dt.timedelta):
            return {"__dias__": v.days}
        if isinstance(v, (list, tuple)):
            return [self._a_json(x) for x in v]
        if isinstance(v, dict):
            return {str(k): self._a_json(x) for k, x in v.items()}
        if v is None or isinstance(v, (bool, int, float, str)):
            return v
        return str(v)

    def _de_json(self, v):
        if isinstance(v, dict):
            if set(v) == {"__hecho__"}:
                return self.hechos.get(v["__hecho__"])
            if set(v) == {"__secreto__"}:
                return Secreto(v["__secreto__"])
            if set(v) == {"__momento__"}:
                return dt.datetime.fromisoformat(v["__momento__"])
            if set(v) == {"__fecha__"}:
                return dt.date.fromisoformat(v["__fecha__"])
            if set(v) == {"__dias__"}:
                return dt.timedelta(days=v["__dias__"])
            return {k: self._de_json(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self._de_json(x) for x in v]
        return v

    # La memoria es una base de datos SQLite:
    #   - cada tipo es una tabla con el mismo nombre: columna "_nombre" + una columna por dato
    #     (y "_formas", que dice qué datos son sí/no, referencias a otro hecho o listas);
    #   - _pacto_hechos guarda los hechos fijos (hecho, dato, valor, forma);
    #   - _pacto_origen guarda el rastro de "por qué" (hecho, dato, info en JSON).
    # Cada guardado es una sola transacción (todo o nada) y solo escribe lo que cambió.

    def _a_sql(self, v):
        """Devuelve (valor para la tabla, forma). La forma es None si el valor se lee tal cual."""
        if isinstance(v, bool):
            return int(v), "sino"
        if isinstance(v, Secreto):
            return v.huella, "secreto"
        if isinstance(v, Objeto):
            return v._nombre, "ref"
        if isinstance(v, dt.datetime):  # en la tabla, como texto ISO: se puede consultar y ordenar
            return v.isoformat(), "momento"
        if isinstance(v, dt.date):
            return v.isoformat(), "fecha"
        if v is None or isinstance(v, (int, float, str)):
            return v, None
        return json.dumps(self._a_json(v), ensure_ascii=False), "json"

    @staticmethod
    def _de_sql(valor, forma):
        """Lo contrario de _a_sql, en el mismo formato que usaba la memoria JSON."""
        if forma == "sino":
            return bool(valor)
        if forma == "ref":
            return {"__hecho__": valor}
        if forma == "secreto":
            return {"__secreto__": valor}
        if forma == "momento":
            return {"__momento__": valor}
        if forma == "fecha":
            return {"__fecha__": valor}
        if forma == "json":
            return json.loads(valor)
        return valor

    def _fila(self, n):
        """Cómo se ve un hecho en la base de datos: (tipo, {dato: (valor, forma)})."""
        o = self.hechos[n]
        return o._tipo, {k: self._a_sql(v) for k, v in o._campos.items()}

    def _recordar_guardado(self):
        """Anota que la base de datos ya tiene todo lo que hay ahora en el programa."""
        self._guardado = ({n: self._fila(n) for n in self.hechos},
                          {k: v for k, v in self.origen.items() if k[0] in self.hechos and v.get("tipo") != "acuerdo"})

    def _nombre_memoria(self):
        return "PostgreSQL" if self.memoria == POSTGRES else os.path.basename(self.memoria)

    def _valor_bd(self, v):
        """En PostgreSQL los datos van en columnas jsonb: así un número sigue siendo número."""
        if v is None or self.memoria != POSTGRES:
            return v
        return self._con.Jsonb(v)

    def _conexion(self):
        if self.memoria == POSTGRES:
            if getattr(self, "_con", None) is None:
                url = os.environ.get("DATABASE_URL")
                if not url:
                    raise ErrorPacto('"memoria postgres" lee la dirección de la base en la variable DATABASE_URL, '
                                     'y no está puesta. Ej.: DATABASE_URL=postgresql://localhost/mi_base')
                self._con = Postgres(url)
                with self._con:
                    for sql in (
                        "CREATE TABLE IF NOT EXISTS _pacto (clave TEXT PRIMARY KEY, valor TEXT)",
                        "CREATE TABLE IF NOT EXISTS _pacto_hechos"
                        " (hecho TEXT, dato TEXT, valor JSONB, forma TEXT, PRIMARY KEY (hecho, dato))",
                        "CREATE TABLE IF NOT EXISTS _pacto_origen"
                        " (hecho TEXT, dato TEXT, info TEXT, PRIMARY KEY (hecho, dato))",
                        "CREATE TABLE IF NOT EXISTS _pacto_historial"
                        " (id BIGSERIAL PRIMARY KEY, cuando TEXT, quien TEXT, orden TEXT, cambios TEXT)",
                        "CREATE TABLE IF NOT EXISTS _pacto_pases"
                        " (llave TEXT PRIMARY KEY, usuario TEXT, huella TEXT, vence DOUBLE PRECISION)",
                        "CREATE TABLE IF NOT EXISTS _pacto_avisos"
                        " (llave TEXT, n BIGINT, datos TEXT, PRIMARY KEY (llave, n))",
                        "CREATE TABLE IF NOT EXISTS _pacto_migraciones (nombre TEXT PRIMARY KEY, cuando TEXT)",
                        "CREATE TABLE IF NOT EXISTS _pacto_rechazos (id TEXT PRIMARY KEY, n BIGINT, cuando TEXT, datos TEXT)",
                        "CREATE TABLE IF NOT EXISTS _pacto_salidas (id TEXT PRIMARY KEY, orden BIGINT, variable TEXT,"
                        " cuerpo TEXT, intentos INTEGER, proximo DOUBLE PRECISION, estado TEXT, error TEXT, creado TEXT)",
                        "INSERT INTO _pacto VALUES ('version', '2') ON CONFLICT (clave) DO NOTHING",
                    ):
                        self._con.execute(sql)
            else:
                self._con.revisar()
            if getattr(self, "_guardado", None) is None:
                self._guardado = ({}, {})
            return self._con
        if getattr(self, "_con", None) is None:
            carpeta = os.path.dirname(self.memoria)
            if carpeta:
                os.makedirs(carpeta, exist_ok=True)
            self._con = sqlite3.connect(self.memoria, check_same_thread=False)  # el servidor usa hilos, con candado
            self._con.execute("PRAGMA synchronous = FULL")
            self._con.executescript("""
                CREATE TABLE IF NOT EXISTS _pacto (clave TEXT PRIMARY KEY, valor);
                CREATE TABLE IF NOT EXISTS _pacto_hechos
                    (hecho TEXT, dato TEXT, valor, forma TEXT, PRIMARY KEY (hecho, dato));
                CREATE TABLE IF NOT EXISTS _pacto_origen
                    (hecho TEXT, dato TEXT, info TEXT, PRIMARY KEY (hecho, dato));
                CREATE TABLE IF NOT EXISTS _pacto_historial
                    (id INTEGER PRIMARY KEY AUTOINCREMENT, cuando TEXT, quien TEXT, orden TEXT, cambios TEXT);
                CREATE TABLE IF NOT EXISTS _pacto_pases
                    (llave TEXT PRIMARY KEY, usuario TEXT, huella TEXT, vence REAL);
                CREATE TABLE IF NOT EXISTS _pacto_avisos
                    (llave TEXT, n INTEGER, datos TEXT, PRIMARY KEY (llave, n));
                CREATE TABLE IF NOT EXISTS _pacto_migraciones (nombre TEXT PRIMARY KEY, cuando TEXT);
                CREATE TABLE IF NOT EXISTS _pacto_rechazos (id TEXT PRIMARY KEY, n INTEGER, cuando TEXT, datos TEXT);
                CREATE TABLE IF NOT EXISTS _pacto_salidas (id TEXT PRIMARY KEY, orden INTEGER, variable TEXT,
                    cuerpo TEXT, intentos INTEGER, proximo REAL, estado TEXT, error TEXT, creado TEXT);
                INSERT OR REPLACE INTO _pacto VALUES ('version', 2);
            """)
            self._con.commit()
            if getattr(self, "_guardado", None) is None:
                self._guardado = ({}, {})
        return self._con

    def _columnas(self, con, tabla):
        """Columnas de una tabla (se recuerdan para no preguntarle a SQLite cada vez)."""
        cache = self.__dict__.setdefault("_cols", {})
        if tabla not in cache:
            cache[tabla] = (con.columnas(tabla) if self.memoria == POSTGRES
                            else [f[1] for f in con.execute(f'PRAGMA table_info("{tabla}")')])
        return cache[tabla]

    def guardar(self, cambiados=None, origen_tocado=None, historial=None):
        """Escribe en la memoria. "cambiados" son los hechos que tocó la orden y "origen_tocado"
        las claves del origen que cambiaron; si faltan, se revisa todo."""
        if not self.memoria:
            self._salidas_nuevas = []  # sin memoria, los envíos viven solo en este proceso
            return
        try:
            self._guardar(cambiados, origen_tocado, historial)
        except ERRORES_BD as e:
            self._cols = {}
            raise ErrorPacto(f'no pude guardar en la memoria "{self._nombre_memoria()}" ({e})') from None

    def _guardar(self, cambiados, origen_tocado, historial=None):
        con = self._conexion()
        guardado_hechos, guardado_origen = self._guardado
        if not guardado_hechos:  # primera vez: se guarda todo
            cambiados = origen_tocado = None
        if cambiados is None:
            revisar = list(self.hechos)
            borrados = list(guardado_hechos.keys() - self.hechos.keys())
        else:
            revisar = [n for n in cambiados if n in self.hechos]
            borrados = [n for n in cambiados if n not in self.hechos and n in guardado_hechos]
        # El rastro de lo que calcula un acuerdo no se guarda: se recalcula al abrir el programa
        if origen_tocado is None:
            claves = [k for k, v in self.origen.items() if k[0] in self.hechos and v.get("tipo") != "acuerdo"]
        else:
            claves = [k for k in origen_tocado if k[0] in self.hechos and self.origen[k].get("tipo") != "acuerdo"]
        ahora = {n: self._fila(n) for n in revisar}
        with con:  # una sola transacción: si algo falla o se va la luz, no queda nada a medias
            for n in borrados:
                self._borrar_fila(con, n, guardado_hechos[n][0])
            for n, (tipo, campos) in ahora.items():
                previo = guardado_hechos.get(n)
                if previo == (tipo, campos):
                    continue
                if previo and previo[0] != tipo:
                    self._borrar_fila(con, n, previo[0])
                if tipo is None:
                    con.execute("DELETE FROM _pacto_hechos WHERE hecho = ?", (n,))
                    con.executemany("INSERT INTO _pacto_hechos VALUES (?, ?, ?, ?)",
                                    [(n, k, self._valor_bd(v), f) for k, (v, f) in campos.items()])
                    continue
                existentes = self._columnas(con, tipo)
                if not existentes:
                    if self.memoria == POSTGRES:  # _orden: el orden de creación (SQLite tiene rowid)
                        con.execute(f'CREATE TABLE "{tipo}" (_nombre TEXT PRIMARY KEY, _formas TEXT, _orden BIGSERIAL)')
                        existentes.extend(["_nombre", "_formas", "_orden"])
                    else:
                        con.execute(f'CREATE TABLE "{tipo}" (_nombre TEXT PRIMARY KEY, _formas TEXT)')
                        existentes.extend(["_nombre", "_formas"])
                for k in campos:
                    if k not in existentes:
                        clase = " JSONB" if self.memoria == POSTGRES else ""
                        con.execute(f'ALTER TABLE "{tipo}" ADD COLUMN "{k}"{clase}')
                        existentes.append(k)
                formas = {k: f for k, (_, f) in campos.items() if f}
                columnas = ["_nombre", "_formas", *campos]
                valores = [n, json.dumps(formas) if formas else None, *(self._valor_bd(v) for v, _ in campos.values())]
                lista = ", ".join(f'"{c}"' for c in columnas)
                # Si ya existe se actualiza en su lugar: así conserva su orden en la tabla
                actualizar = ", ".join(f'"{c}" = excluded."{c}"' for c in columnas[1:])
                con.execute(f'INSERT INTO "{tipo}" ({lista}) VALUES ({", ".join("?" * len(valores))}) '
                            f'ON CONFLICT(_nombre) DO UPDATE SET {actualizar}', valores)
            if origen_tocado is None:
                for clave in [k for k in guardado_origen if k[0] not in self.hechos or k not in self.origen]:
                    con.execute("DELETE FROM _pacto_origen WHERE hecho = ? AND dato = ?", clave)
                    del guardado_origen[clave]
            for n in borrados:
                for clave in [k for k in guardado_origen if k[0] == n]:
                    del guardado_origen[clave]
            nuevos = [(clave, self.origen[clave]) for clave in claves if guardado_origen.get(clave) != self.origen[clave]]
            con.executemany("INSERT INTO _pacto_origen VALUES (?, ?, ?) "
                            "ON CONFLICT (hecho, dato) DO UPDATE SET info = excluded.info",
                            [(*clave, json.dumps(self._a_json(v), ensure_ascii=False)) for clave, v in nuevos])
            if historial:  # en la misma transacción: si el cambio queda guardado, su registro también
                con.execute("INSERT INTO _pacto_historial (cuando, quien, orden, cambios) VALUES (?, ?, ?, ?)",
                            (historial["cuando"], historial["quien"], historial["orden"],
                             json.dumps(historial["cambios"], ensure_ascii=False)))
            for e in self._salidas_nuevas:  # si la orden queda guardada, su envío pendiente también
                con.execute("INSERT INTO _pacto_salidas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (e["id"], e["orden"], e["variable"], e["cuerpo"], e["intentos"], e["proximo"],
                             e["estado"], e["error"], e["creado"]))
            mig = getattr(self, "_por_guardar_migracion", None)
            marcar = (mig["nombres"] if mig else []) + (getattr(self, "_migraciones_por_marcar", None) or [])
            for nombre in marcar:
                con.execute("INSERT INTO _pacto_migraciones VALUES (?, ?) ON CONFLICT (nombre) DO NOTHING",
                            (nombre, _ahora()))
            for tipo, dato in sorted(mig["quitar"]) if mig else ():
                columnas = self._columnas(con, tipo)
                if dato in columnas:
                    if self.memoria == POSTGRES or sqlite3.sqlite_version_info >= (3, 35):
                        con.execute(f'ALTER TABLE "{tipo}" DROP COLUMN "{dato}"')
                        columnas.remove(dato)
                    else:
                        con.execute(f'UPDATE "{tipo}" SET "{dato}" = NULL')
        self._por_guardar_migracion = self._migraciones_por_marcar = None
        self._salidas_nuevas = []
        for n in borrados:
            del guardado_hechos[n]
        guardado_hechos.update(ahora)
        guardado_origen.update(nuevos)

    def _borrar_fila(self, con, nombre, tipo):
        con.execute("DELETE FROM _pacto_origen WHERE hecho = ?", (nombre,))
        if tipo is None:
            con.execute("DELETE FROM _pacto_hechos WHERE hecho = ?", (nombre,))
        elif self._columnas(con, tipo):
            con.execute(f'DELETE FROM "{tipo}" WHERE _nombre = ?', (nombre,))

    def _leer_memoria(self):
        """Lee la memoria y la devuelve como {"hechos": ..., "origen": ...}, y si era JSON (versión vieja)."""
        if self.memoria == POSTGRES:
            inicio = b"SQLite format 3"  # se lee igual, con lo que cambia entre las dos bases
        else:
            with open(self.memoria, "rb") as f:
                inicio = f.read(16)
        if inicio.startswith(b"SQLite format 3"):
            con = self._conexion()
            pg = self.memoria == POSTGRES
            hechos = {}
            for h, d, v, f in con.execute("SELECT hecho, dato, valor, forma FROM _pacto_hechos"):
                hechos.setdefault(h, {"tipo": None, "campos": {}})["campos"][d] = self._de_sql(v, f)
            # las tablas propias de Pacto empiezan con "_pacto" (hechos fijos, origen, historial)
            todas = con.tablas() if pg else [t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            tablas = [t for t in todas if not t.startswith(("_pacto", "sqlite_"))]
            for tabla in tablas:
                cursor = con.execute(f'SELECT * FROM "{tabla}" ORDER BY {"_orden" if pg else "rowid"}')
                columnas = [c[0] for c in cursor.description]
                for fila in cursor:
                    fila = dict(zip(columnas, fila))
                    fila.pop("_orden", None)
                    formas = json.loads(fila.pop("_formas") or "{}")
                    nombre = fila.pop("_nombre")
                    campos = {k: self._de_sql(v, formas.get(k)) for k, v in fila.items()
                              if v is not None or k in formas}
                    hechos[nombre] = {"tipo": tabla, "campos": campos}
            origen = {f"{h}.{d}": json.loads(i) for h, d, i in con.execute("SELECT * FROM _pacto_origen")}
            return {"hechos": hechos, "origen": origen}, False
        with open(self.memoria, encoding="utf-8") as f:
            return json.load(f), True

    def cargar_memoria(self):
        self._migrando = None
        if self.memoria:  # una base nueva no tiene nada que migrar: se le anotan como hechas al guardar
            self._migraciones_por_marcar = [m.nombre for m in self.migraciones]
        if not self.memoria or (self.memoria != POSTGRES and not os.path.exists(self.memoria)):
            return
        try:
            datos, era_json = self._leer_memoria()
        except (OSError, ValueError, *ERRORES_BD) as e:
            detalle = f" ({str(e).strip()})" if self.memoria == POSTGRES else ""
            raise ErrorPacto(f'no pude leer la memoria "{self._nombre_memoria()}"{detalle}') from None
        if self.memoria == POSTGRES and not datos["hechos"] and not datos["origen"]:
            return  # base vacía: es como un archivo que todavía no existe
        self._migraciones_por_marcar = None
        guardados = datos.get("hechos", {})
        # Primero se crean los hechos, luego se llenan (porque unos pueden apuntar a otros)
        for n, info in guardados.items():
            tipo = info.get("tipo")
            if tipo:
                if tipo not in self.tipos:
                    print(f'Aviso: en la memoria hay un "{tipo}" llamado {n}, pero ese tipo ya no existe.')
                    continue
                if n not in self.hechos:
                    self.hechos[n] = Objeto(n, tipo, self.tipos[tipo]["permitidos"], self.tipos[tipo]["secretos"])
            elif n not in self.hechos:
                print(f'Aviso: en la memoria está el hecho "{n}", pero ya no está en el programa.')
        for n, info in guardados.items():
            obj = self.hechos.get(n)
            if obj is None or obj._tipo != info.get("tipo"):
                continue
            for k, v in info.get("campos", {}).items():
                obj._campos[k] = self._de_json(v)
            if obj._tipo:
                t = self.tipos[obj._tipo]
                for c in t["campos"]:
                    if c not in obj._campos and c in t["defectos"]:
                        try:
                            obj._campos[c] = self._defecto(obj._tipo, c)
                        except ErrorPacto:
                            pass  # depende de quien da la orden (ej. "cajero = actor"): no hay a quién
        for clave, v in datos.get("origen", {}).items():
            h, c = clave.split(".", 1)
            if h in self.hechos:
                v = self._de_json(v)
                if "deps" in v:
                    v["deps"] = [tuple(d) for d in v["deps"]]
                self.origen[(h, c)] = v
        self._sincronizar_entorno()
        self._reindexar()
        nombre = self._nombre_memoria()
        if era_json:
            # Memoria de la versión anterior: se guarda una copia y se pasa a SQLite
            respaldo = self.memoria + ".respaldo.json"
            os.replace(self.memoria, respaldo)
            self._con, self._guardado = None, ({}, {})
            self.guardar()
            print(f"(Memoria: pasé {nombre} al formato nuevo de base de datos. "
                  f"La versión anterior quedó en {os.path.basename(respaldo)}.)")
        else:
            # Lo que está en la base de datos, para guardar después solo lo que cambie
            self._recordar_guardado()
        creados = sum(1 for o in self.hechos.values() if o._tipo)
        print(f"(Memoria: recordé los datos de {nombre}, con {creados} hecho(s) creado(s).)\n")
        self._migrar()
        self._avisar_datos_viejos()

    # ---------- migraciones ----------
    def _migrar(self):
        """Aplica, en memoria, las migraciones que la base todavía no tiene. Se guardan (con la
        marca de aplicadas) solo si después se cumplen todos los acuerdos: ver preparar_inicio."""
        if not self.migraciones:
            return
        aplicadas = {n for (n,) in self._conexion().execute("SELECT nombre FROM _pacto_migraciones")}
        pendientes = [m for m in self.migraciones if m.nombre not in aplicadas]
        if not pendientes:
            return
        cambios, quitar = [], set()
        for mig in pendientes:
            for clase, tipo, dato, extra, ln in mig.pasos:
                instancias = [o for o in self.hechos.values() if o._tipo == tipo]
                origen = {"tipo": "migracion", "migracion": mig.nombre, "linea": int(ln),
                          "archivo": getattr(ln, "archivo", None), "cuando": _ahora()}
                if clase in ("renombrar", "descartar"):
                    quitar.add((tipo, dato))
                    for o in instancias:
                        if dato not in o._campos:
                            continue
                        v = o._campos.pop(dato)
                        rastro = self.origen.pop((o._nombre, dato), None)
                        if clase == "renombrar":
                            previo = o._campos.get(extra)
                            o._campos[extra] = v
                            self.origen[(o._nombre, extra)] = rastro or {**origen, "antes": previo}
                            cambios.append(("campo", o._nombre, extra, previo, v, previo is None))
                    continue
                valor, condicion = extra
                campos = self.tipos[tipo]["campos"]
                # un dato que el hecho viejo no tiene se lee como "" (así se puede escribir "donde ... == """)
                huecos = {(o._nombre, c) for o in instancias for c in campos if c not in o._campos}
                for o in instancias:
                    for c in campos:
                        o._campos.setdefault(c, "")
                try:
                    for o in instancias:
                        local = {tipo: o}
                        try:
                            if condicion is not None and not self.evaluar(condicion, ln, local):
                                continue
                            v = self.evaluar(valor, ln, local)
                        except ErrorPacto as e:
                            raise ErrorPacto(f'la migración "{mig.nombre}" no se pudo aplicar a {o._nombre}: {e}') from None
                        hueco = (o._nombre, dato) in huecos
                        previo = None if hueco else o._campos.get(dato)
                        if not hueco and _mismo_valor(previo, v):
                            continue
                        huecos.discard((o._nombre, dato))
                        o._campos[dato] = v
                        self.origen[(o._nombre, dato)] = {**origen, "antes": previo}
                        cambios.append(("campo", o._nombre, dato, previo, v, hueco))
                finally:
                    for n, c in huecos:
                        self.hechos[n]._campos.pop(c, None)
        self._sincronizar_entorno()
        self._reindexar()
        self._migrando = {"nombres": [m.nombre for m in pendientes], "cambios": cambios, "quitar": quitar}

    def _avisar_datos_viejos(self):
        """Lo que la memoria tiene y el programa ya no (un dato renombrado o quitado), y los datos
        obligatorios que les faltan a los hechos viejos: con la migración que lo arregla."""
        calculados = {d.objetivo for d in self.derivados}
        sobran, faltan = {}, {}
        for o in self.hechos.values():
            if not o._tipo:
                continue
            t = self.tipos[o._tipo]
            for k in o._campos:
                if k not in t["campos"] and (o._tipo, k) not in calculados:
                    sobran[(o._tipo, k)] = sobran.get((o._tipo, k), 0) + 1
            for c in t["campos"]:  # una clave es opcional al crear: no se avisa
                if c not in o._campos and c not in t["defectos"] and c not in t["secretos"]:
                    faltan[(o._tipo, c)] = faltan.get((o._tipo, c), 0) + 1
        for (tipo, dato), n in sobran.items():
            cerca = difflib.get_close_matches(dato, self.tipos[tipo]["campos"], n=1, cutoff=0.5)
            print(f'Aviso: en la memoria, {n} {tipo}(s) tienen el dato "{dato}", que el programa ya no tiene '
                  f'(sigue guardado, sin usarse). Si lo renombraste, escribe en una migración: '
                  f'{tipo}.{dato} ahora se llama {tipo}.{cerca[0] if cerca else "<nuevo>"}. '
                  f'Si ya no sirve: {tipo}.{dato} se descarta.')
        for (tipo, dato), n in faltan.items():
            print(f'Aviso: {n} {tipo}(s) de la memoria no tienen "{dato}", que es obligatorio. '
                  f'Para ponérselo, escribe en una migración: {tipo}.{dato} pasa a <valor>.')

    def _quienes_rompen(self, regla):
        """Los hechos que no cumplen una regla (para el mensaje al abrir)."""
        if getattr(regla, "cruce", None):
            return self._cruces_en_todos(regla, todos=True)
        if regla.unico:
            tipo, campos = regla.unico
            por_valor = {}
            for i in self.instancias(tipo):
                v = self._clave_unica(i, campos, regla)
                if v is not _FALTA:
                    por_valor.setdefault(v, []).append(i._nombre)
            return [n for grupo in por_valor.values() if len(grupo) > 1 for n in grupo]
        tipo = self.tipo_de_regla(regla.condicion) if isinstance(regla, Restriccion) else None
        if not tipo:
            return []
        rompen = []
        for i in self.instancias(tipo):
            try:
                if not self.evaluar(regla.condicion, regla.linea, {tipo: i}):
                    rompen.append(i._nombre)
            except ErrorPacto:
                rompen.append(i._nombre)
        return rompen

    def reglas_contra_datos(self, maximo=10):
        """Cada regla "siempre" contra los datos que hay ahora: cuántos hechos revisa, cuántos la
        rompen y por qué (los primeros "maximo"). Lo usa el editor ("reglas vivas") para decir,
        mientras se escribe una regla, si la base de hoy la cumple. No cambia nada."""
        salida = []
        self._sin_cache = True
        try:
            for r in self.restricciones:
                fila = {"acuerdo": r.acuerdo, "regla": r.texto, "mensaje": r.mensaje,
                        "archivo": getattr(r.linea, "archivo", None), "linea": int(r.linea)}
                rompen = []  # (nombre o None, por qué)
                if r.cruce:
                    tipo = r.cruce[0]
                    try:
                        for nombre in self._cruces_en_todos(r, todos=True):
                            obj = self.hechos[nombre]
                            otros = ", ".join(x._nombre for x in self._cruces(obj, r))
                            rompen.append((nombre, [f"va de {formato(obj._campos[r.cruce[1]])} a "
                                                    f"{formato(obj._campos[r.cruce[2]])} y se cruza con {otros}"]))
                    except ErrorPacto as e:
                        rompen.append((None, [f"no se pudo revisar: {e}"]))
                    fila["tipo"], total = tipo, len(self.instancias(tipo))
                elif r.unico:
                    tipo, campos = r.unico
                    hechos = self.instancias(tipo)
                    grupos = {}
                    for i in hechos:
                        try:
                            v = self._clave_unica(i, campos, r)
                        except ErrorPacto as e:
                            rompen.append((i._nombre, [f"no se pudo revisar: {e}"]))
                            continue
                        if v is not _FALTA:
                            grupos.setdefault(v, []).append(i)
                    for grupo in grupos.values():
                        if len(grupo) > 1:
                            for i in grupo:
                                valores = ", ".join(f"{c} = {formato(i._campos[c])}" for c in campos)
                                otros = ", ".join(x._nombre for x in grupo if x is not i)
                                rompen.append((i._nombre, [f"tiene {valores}, igual que {otros}"]))
                    fila["tipo"], total = tipo, len(hechos)
                else:
                    tipo = self.tipo_de_regla(r.condicion)
                    objetivos = list(self.instancias(tipo)) if tipo else [None]
                    for i in objetivos:
                        locales = {tipo: i} if i is not None else None
                        try:
                            ok = self.evaluar(r.condicion, r.linea, locales)
                        except ErrorPacto as e:
                            rompen.append((i._nombre if i is not None else None, [f"no se pudo revisar: {e}"]))
                            continue
                        if not ok:
                            rompen.append((i._nombre if i is not None else None, None))
                    fila["tipo"], total = tipo, len(objetivos)
                lista = []
                for nombre, por_que in rompen[:maximo]:
                    if por_que is None:
                        por_que = self._por_que_rompe(r, nombre)
                    lista.append({"hecho": nombre, "por_que": por_que})
                fila.update(total=total, rompen=len(rompen), ejemplos=lista)
                salida.append(fila)
        finally:
            self._sin_cache = False
        return salida

    def _por_que_rompe(self, r, nombre):
        """Las partes de la regla que no se cumplen en ese hecho, con sus valores."""
        tipo = self.tipo_de_regla(r.condicion)
        locales = {tipo: self.hechos[nombre]} if nombre else None
        nombres = {tipo: nombre} if nombre else {}
        partes = _separar(r.texto, "cuando")
        texto = partes[0] if len(partes) == 2 else r.condicion
        lineas = [x.strip() for x in self._desglose(texto, locales, r.linea, nombres, "")]
        malas = [x for x in lineas if x.startswith(("✘", "?"))]
        return malas or lineas

    def mensaje_de_inicio(self, roto):
        """El error de abrir un programa cuyos datos rompen un acuerdo: quiénes lo rompen y, si
        hay una migración en curso, que no se aplicó nada; si no, cómo arreglarlo con una."""
        regla, en = roto
        donde = lugar(regla.linea) or f" (línea {int(regla.linea)})"
        quienes = self._quienes_rompen(regla) or ([en] if en else [])
        lista = ", ".join(quienes[:8]) + (f" y {len(quienes) - 8} más" if len(quienes) > 8 else "")
        rompen = f" Lo rompen: {lista}." if lista else ""
        motivo = self._motivo(roto)
        mig = getattr(self, "_migrando", None)
        if mig:
            nombres = ", ".join(f'"{x}"' for x in mig["nombres"])
            return (f'la migración {nombres} deja datos que rompen el acuerdo "{regla.acuerdo}"{donde}: {motivo}.'
                    f'{rompen} No se aplicó nada: la memoria quedó como estaba.')
        texto = f'los datos iniciales ya rompen el acuerdo "{regla.acuerdo}"{" en " + en if en else ""}{donde}: {motivo}.{rompen}'
        tipo = regla.unico[0] if regla.unico else (
            self.tipo_de_regla(regla.condicion) if isinstance(regla, Restriccion) else None)
        if self.memoria and tipo and not regla.unico:
            texto += (f'\n  Para arreglar los datos viejos, escribe una migración, por ejemplo:\n'
                      f'      migración "arreglar {regla.acuerdo}":\n'
                      f'          {tipo}.<dato> pasa a <valor> donde no ({regla.condicion})')
        return texto

    # ---------- el motor de acuerdos ----------
    # Hay dos formas de revisar:
    #   - completa: recalcula todo y revisa cada regla para cada hecho (al empezar, durante
    #     "lograr" y la primera orden después de "lograr");
    #   - por cambios: cada cálculo y cada regla recuerdan qué leyeron (self._deps). Tras una
    #     orden solo se revisa lo que leyó algo que la orden cambió (Diario.sucios).
    def _objetivos(self, der):
        h = der.objetivo[0]
        if h in self.tipos:
            return [(i, {h: i}) for i in self.instancias(h)]
        if h in self.hechos:
            return [(self.hechos[h], None)]
        raise ErrorPacto(f'línea {der.linea}: no existe el hecho o tipo "{h}"')

    def _leyendo(self, funcion):
        """Ejecuta funcion() anotando qué datos y qué tipos lee. Devuelve (resultado, lo leído)."""
        previo = Objeto.lector, Objeto.lector_tipos, Objeto.lector_cuentas
        Objeto.lector, Objeto.lector_tipos, Objeto.lector_cuentas = set(), set(), set()
        try:
            resultado = funcion()
        finally:
            leido = (frozenset(("c", h, c) for h, c in Objeto.lector)
                     | frozenset(("t", t) for t in Objeto.lector_tipos)
                     | frozenset(("k", k) for k in Objeto.lector_cuentas))
            datos = Objeto.lector
            self._ultimo_leido = leido  # por si funcion() falló: lo que alcanzó a leer
            Objeto.lector, Objeto.lector_tipos, Objeto.lector_cuentas = previo
        return resultado, leido, datos

    def _calcular(self, di, obj, local, recordar):
        """Recalcula un dato que calcula un acuerdo. Devuelve True si cambió."""
        der = self.derivados[di]
        campo = der.objetivo[1]
        valor, leido, datos = self._leyendo(lambda: self.evaluar(der.expresion, der.linea, local))
        if self._usa_reloj(self._codigo(der.expresion)):
            leido = leido | {("hoy",)}  # se recalcula cuando cambia el día
        if recordar:
            self._poner_deps(("d", di, obj._nombre), leido)
        origen = {
            "tipo": "acuerdo", "acuerdo": der.acuerdo, "expresion": der.expresion,
            "deps": sorted(datos - {(obj._nombre, campo)}), "alias": [der.objetivo[0], obj._nombre] if local else None,
        }
        if self.origen.get((obj._nombre, campo)) != origen:
            self._poner_origen((obj._nombre, campo), origen)
        actual = obj._campos.get(campo, _FALTA)
        if actual is _FALTA or actual != valor or type(actual) is not type(valor):
            self._tocar(obj, campo)
            obj._campos[campo] = valor
            return True
        return False

    def aplicar_derivados(self):
        d = self._diario
        if d is None or d.completo:
            return self._derivados_todos(recordar=d is not None)
        return self._derivados_cambiados(d)

    def _derivados_todos(self, recordar):
        if recordar:  # se empieza de cero lo que recuerdan los cálculos y las reglas
            self._deps, self._usan, self._unicos = {}, {}, {}
            self._cuentas, self._cuentas_por_tipo = {}, {}
            self._grupos, self._grupos_por_tipo = {}, {}
            self._rangos, self._rangos_por_tipo = {}, {}
        for _ in range(50):
            # Como en _derivados_cambiados: un cálculo escrito antes que el dato que lee (un total
            # que suma inversion.valor de una inversión recién creada) falla en esta vuelta y se
            # reintenta en la siguiente; el error sale solo si una vuelta no cambió nada.
            hubo_cambio, primer_error = False, None
            for di, der in enumerate(self.derivados):
                for obj, local in self._objetivos(der):
                    try:
                        if self._calcular(di, obj, local, recordar):
                            hubo_cambio = True
                    except Exception as e:
                        primer_error = primer_error or e
            if not hubo_cambio:
                if primer_error is not None:
                    raise primer_error
                return
        raise ErrorPacto("los acuerdos se cambian entre sí sin parar (hay un ciclo)")

    def _de_tipo(self, tipo):
        """Los n° de cálculo y de regla (no "es único") que se revisan para cada hecho de ese tipo."""
        calculos = [di for di, der in enumerate(self.derivados) if der.objetivo[0] == tipo]
        reglas = [ri for ri, r in enumerate(self.restricciones)
                  if not r.unico and self.tipo_de_regla(r.condicion) == tipo]
        return calculos, reglas

    def _derivados_cambiados(self, d):
        pendientes = set()
        for n in d.borrados:  # lo que recordaban los hechos eliminados ya no sirve
            tipo = d.hechos[n][0]._tipo
            calculos, reglas = self._de_tipo(tipo)
            for di in calculos:
                self._poner_deps(("d", di, n), frozenset())
            for ri in reglas:
                self._poner_deps(("r", ri, n), frozenset())
        for n in d.creados:
            if n in self.hechos:
                pendientes.update(("d", di, n) for di in self._de_tipo(self.hechos[n]._tipo)[0])
        for _ in range(50):
            self._al_dia(d)  # primero las cuentas guardadas: si cambia un total, avisa ("k", cuenta)
            while d.cola:
                cosa = d.cola.pop()
                pendientes.update(c for c in self._usan.get(cosa, ()) if c[0] == "d")
            pendientes = {c for c in pendientes if c[2] in self.hechos}
            if not pendientes:
                return
            orden = sorted(pendientes, key=lambda c: (c[1], self.hechos[c[2]]._orden))
            pendientes = set()
            # Se calcula en el orden de las líneas, que no siempre es el de las dependencias: un
            # total escrito antes que el dato que suma puede leer un hecho recién creado que aún
            # no tiene ese dato. Lo que falla se reintenta en la vuelta siguiente, ya con lo demás
            # al día; el error solo sale si en una vuelta ningún cálculo avanzó.
            fallidos, primer_error = [], None
            for c in orden:
                _, di, n = c
                obj = self.hechos[n]
                local = {self.derivados[di].objetivo[0]: obj} if obj._tipo else None
                try:
                    self._calcular(di, obj, local, True)
                except Exception as e:
                    fallidos.append(c)
                    primer_error = primer_error or e
            if fallidos:
                if len(fallidos) == len(orden):
                    raise primer_error
                pendientes.update(fallidos)
        raise ErrorPacto("los acuerdos se cambian entre sí sin parar (hay un ciclo)")

    @staticmethod
    def _valor_unico(v):
        # La clase va en la clave: el texto "1" no choca con el número 1,
        # pero 1 y 1.0 sí son el mismo número
        if isinstance(v, str):
            return ("t", v.strip().lower())
        if isinstance(v, bool):
            return ("b", v)
        if isinstance(v, (int, float)):
            return ("n", v)
        try:
            hash(v)
            return ("v", v)
        except TypeError:
            return ("r", repr(v))

    def _cumple(self, ri, r, nombre, recordar):
        """¿Se cumple la regla r (para el hecho "nombre", o en general si es None)?"""
        tipo = self.tipo_de_regla(r.condicion)
        local = {tipo: self.hechos[nombre]} if nombre else None
        if not recordar:
            return self.evaluar(r.condicion, r.linea, local)
        ok, leido, _ = self._leyendo(lambda: self.evaluar(r.condicion, r.linea, local))
        self._poner_deps(("r", ri, nombre), leido)
        return ok

    def acuerdo_roto(self):
        """Devuelve (regla, nombre_del_hecho_que_la_rompe o None), o None si todo se cumple."""
        d = self._diario
        if d is None or d.completo:
            return self._roto_todo(recordar=d is not None)
        return self._roto_cambiados(d)

    def _roto_todo(self, recordar):
        for ri, r in enumerate(self.restricciones):
            if r.cruce:
                if roto := self._cruces_en_todos(r):
                    return r, roto
                continue
            if r.unico:
                tipo, campos = r.unico
                de, con = {}, {}
                for i in self.instancias(tipo):
                    v = self._clave_unica(i, campos, r)
                    if v is not _FALTA:
                        if v in con:
                            return r, i._nombre
                        de[i._nombre], con[v] = v, {i._nombre}
                if recordar:
                    self._unicos[ri] = (de, con)
                continue
            if self.tipo_de_regla(r.condicion):
                for i in self.instancias(self.tipo_de_regla(r.condicion)):
                    if not self._cumple(ri, r, i._nombre, recordar):
                        return r, i._nombre
            elif not self._cumple(ri, r, None, recordar):
                return r, None
        return None

    def _roto_cambiados(self, d):
        # Antes de la orden todo se cumplía: solo puede romperse lo que leyó algo que cambió
        self._al_dia(d)
        afectadas = {}
        for cosa in d.sucios:
            for c in self._usan.get(cosa, ()):
                if c[0] == "r":
                    afectadas.setdefault(c[1], set()).add(c[2])
        for n in d.creados:
            if n in self.hechos:
                for ri in self._de_tipo(self.hechos[n]._tipo)[1]:
                    afectadas.setdefault(ri, set()).add(n)
        for ri, r in enumerate(self.restricciones):
            if r.cruce:
                tipo, inicio, fin, grupo = r.cruce
                tocados = [n for n, (obj, _) in d.hechos.items() if obj._tipo == tipo and n in self.hechos and (
                    n in d.creados or any(("c", n, c) in d.sucios for c in (inicio, fin, *grupo))
                    or (r.unico_cuando and any(x[0] == "c" and x[1] == n for x in d.sucios)))]
                # Antes todo se cumplía: si ahora dos se cruzan, uno de ellos lo tocó la orden, y es a
                # ese al que se culpa (el que se acaba de crear o cambiar)
                for n in sorted(tocados, key=lambda x: self.hechos[x]._orden):
                    if self._cruces(self.hechos[n], r):
                        return r, n
                continue
            if r.unico:
                n = self._unico_roto(ri, r, d)
                if n:
                    return r, n
                continue
            nombres = [n for n in afectadas.get(ri, ()) if n is None or n in self.hechos]
            for n in sorted(nombres, key=lambda x: -1 if x is None else self.hechos[x]._orden):
                if not self._cumple(ri, r, n, True):
                    return r, n
        return None

    def _clave_unica(self, obj, campos, r=None):
        """Lo que no se puede repetir: el valor del dato, o la combinación de los datos "juntos".
        Si le falta alguno de los datos, o no cumple el "cuando", no cuenta (_FALTA)."""
        if any(c not in obj._campos for c in campos):
            return _FALTA
        if r is not None and r.unico_cuando and not self.evaluar(r.unico_cuando, r.linea, {obj._tipo: obj}):
            return _FALTA
        if len(campos) == 1:
            return self._valor_unico(obj._campos[campos[0]])
        return tuple(self._valor_unico(obj._campos[c]) for c in campos)

    def _tramo(self, obj, r):
        """(grupo, inicio, fin) de un hecho en una regla "no se cruzan", o _FALTA si no cuenta: le
        falta un dato, el inicio o el fin está vacío, o no cumple el "cuando"."""
        tipo, inicio, fin, grupo = r.cruce
        if any(obj._campos.get(c, "") in ("", None) for c in (inicio, fin)) or \
                any(c not in obj._campos for c in grupo):
            return _FALTA
        if r.unico_cuando and not self.evaluar(r.unico_cuando, r.linea, {tipo: obj}):
            return _FALTA
        tramo = (tuple(self._valor_unico(obj._campos[c]) for c in grupo), obj._campos[inicio], obj._campos[fin])
        self._se_cruzan(tramo, tramo, r)  # el inicio y el fin se pueden comparar (si no, da el mensaje)
        return tramo

    def _se_cruzan(self, a, b, r):
        """Dos tramos se cruzan si cada uno empieza antes de que termine el otro. Uno que termina
        justo cuando empieza el otro (9:00-9:30 y 9:30-10:00) no se cruza."""
        try:
            return a[1] < b[2] and b[1] < a[2]
        except TypeError:
            tipo, inicio, fin, _ = r.cruce
            raise ErrorPacto(f'línea {r.linea}: para saber si se cruzan, {tipo}.{inicio} y {tipo}.{fin} deben ser '
                             f'del mismo tipo: fechas, momentos o números') from None

    def _cruces(self, obj, r):
        """Los hechos que se cruzan con obj (por orden de creación)."""
        propio = self._tramo(obj, r)
        if propio is _FALTA:
            return []
        salida = []
        for otro in self.instancias(r.cruce[0]):
            if otro is not obj:
                suyo = self._tramo(otro, r)
                if suyo is not _FALTA and suyo[0] == propio[0] and self._se_cruzan(propio, suyo, r):
                    salida.append(otro)
        return salida

    def _cruza_con(self, obj, r):
        """El primer hecho que se cruza con obj, o None."""
        return next(iter(self._cruces(obj, r)), None)

    def _cruces_en_todos(self, r, todos=False):
        """Revisión completa: por grupo, de menor a mayor inicio (sin comparar cada par). Da el nombre
        del primero que se cruza con uno anterior, o con todos=True la lista de los que se cruzan."""
        grupos = {}
        for i in self.instancias(r.cruce[0]):
            t = self._tramo(i, r)
            if t is not _FALTA:
                grupos.setdefault(t[0], []).append((t, i))
        rotos = []
        for lista in grupos.values():
            try:
                lista.sort(key=lambda x: (x[0][1], x[1]._orden))
            except TypeError:
                self._se_cruzan(lista[0][0], (None, lista[1][0][1], None), r)  # da el mensaje
            mayor = None  # el tramo que termina más tarde entre los anteriores
            for t, i in lista:
                if mayor is not None and self._se_cruzan(t, mayor[0], r):
                    rotos.append(lista)
                    break
                if mayor is None or t[2] > mayor[0][2]:
                    mayor = (t, i)
        if not rotos:
            return [] if todos else None
        # Hay cruces (pasa solo al rechazar o al abrir datos malos): se miran los pares de esos grupos,
        # para culpar a lo mismo que la revisión por cambios (el más nuevo del par)
        pares = [(a[1], b[1]) for lista in rotos for k, a in enumerate(lista) for b in lista[k + 1:]
                 if self._se_cruzan(a[0], b[0], r)]
        if todos:
            return sorted({x._nombre for par in pares for x in par}, key=lambda n: self.hechos[n]._orden)
        return min((max(par, key=lambda x: x._orden) for par in pares), key=lambda x: x._orden)._nombre

    def _unico_roto(self, ri, r, d):
        tipo, campos = r.unico
        revisados = []
        for n, (obj, _) in d.hechos.items():
            if obj._tipo != tipo:
                continue
            if n not in self.hechos:
                self._poner_unico(ri, n, _FALTA)
            elif n in d.creados or any(("c", n, c) in d.sucios for c in campos) or \
                    (r.unico_cuando and any(x[0] == "c" and x[1] == n for x in d.sucios)):
                self._poner_unico(ri, n, self._clave_unica(obj, campos, r))
                revisados.append(n)
        de, con = self._unicos.setdefault(ri, ({}, {}))
        peor = None
        for n in revisados:
            v = de.get(n, _FALTA)
            if v is not _FALTA and len(con[v]) > 1:
                segundo = sorted(con[v], key=lambda x: self.hechos[x]._orden)[1]
                if peor is None or self.hechos[segundo]._orden < self.hechos[peor]._orden:
                    peor = segundo
        return peor

    def _verificar(self, estado, detalle):
        """Modo de prueba (PACTO_VERIFICAR=1): compara la revisión por cambios con la completa."""
        self._sin_cache = True  # contar recorre todo, sin usar las cuentas guardadas
        try:
            return self._verificar_todo(estado, detalle)
        finally:
            self._sin_cache = False

    def _verificar_todo(self, estado, detalle):
        for clave, indice in self._rangos.items():
            de = {}
            for i in self.instancias(clave[1]):
                if indice["filtro"] is None or indice["filtro"](i):
                    v = i._campos.get(clave[2], _FALTA)
                    de[i._nombre] = v if _es_numero(v) else _RARO
            numeros = sorted(v for v in de.values() if v is not _RARO)
            if de != indice["de"] or numeros != indice["orden"]:
                return f"VERIFICACIÓN FALLÓ: el índice ordenado de {clave[1]}.{clave[2]} no coincide"
            esperados = sorted({x[1][2] for x in self._usan if x[0] == "k" and x[1][0] == "r" and x[1][1] == clave})
            if esperados != indice["umbrales"]:
                return f"VERIFICACIÓN FALLÓ: los umbrales de {clave[1]}.{clave[2]} no coinciden"
        for clave, indice in self._grupos.items():
            de, general, montos = {}, set(), {}
            for i in self.instancias(clave[0]):
                valores, g, monto = self._calcular_miembro(indice, i)
                if valores:
                    de[i._nombre] = valores
                if g:
                    general.add(i._nombre)
                if monto is not None:
                    montos[i._nombre] = monto
            if de != indice["de"] or general != indice["general"] or montos != indice["montos"]:
                return f"VERIFICACIÓN FALLÓ: un índice agrupado de {clave[0]} no coincide con los datos"
        for clave, cuenta in self._cuentas.items():
            if cuenta["valor"] is None:
                real = self._con_locales(cuenta["local"], lambda: sum(
                    1 for i in self.instancias(cuenta["tipo"]) if cuenta["cond"](i)))
            else:
                real = self._con_locales(cuenta["local"], lambda: _sumar_numeros(
                    cuenta["valor"](i) for i in self.instancias(cuenta["tipo"]) if cuenta["cond"](i)))
            if not _mismo_numero(real, self._total_cuenta(cuenta)):
                return f"VERIFICACIÓN FALLÓ: una cuenta de {cuenta['tipo']} guardó {self._total_cuenta(cuenta)} y son {real}"
        for der in self.derivados:
            for obj, local in self._objetivos(der):
                valor = self.evaluar(der.expresion, der.linea, local)
                actual = obj._campos.get(der.objetivo[1], _FALTA)
                if actual is _FALTA or actual != valor or type(actual) is not type(valor):
                    return f"VERIFICACIÓN FALLÓ: {obj._nombre}.{der.objetivo[1]} quedó en {actual} y debería ser {valor}"
        esperado = self._roto_todo(recordar=False)
        obtenido = detalle if estado == "roto" else None
        if esperado and obtenido and esperado[0] is obtenido[0] and getattr(esperado[0], "cruce", None):
            # "no se cruzan": la rápida culpa al que tocó la orden; basta que sea uno de los que se cruzan
            if obtenido[1] in self._cruces_en_todos(esperado[0], todos=True):
                esperado = obtenido
        if (esperado and (esperado[0], esperado[1])) != (obtenido and (obtenido[0], obtenido[1])):
            return f"VERIFICACIÓN FALLÓ: la revisión completa dice {esperado} y la rápida {obtenido}"
        return None

    def preparar_inicio(self):
        """Primera revisión completa al abrir el programa. Devuelve el acuerdo roto, si hay."""
        self._poner_reloj()
        self._hoy_visto = self.entorno["hoy"]
        d = self._diario = Diario(completo=True)
        try:
            self.aplicar_derivados()
            roto = self.acuerdo_roto()
        finally:
            self._diario = None
        if roto:
            return roto
        self._completo = False
        mig = getattr(self, "_migrando", None)
        if mig:  # todo se cumple: la migración se guarda entera, con su marca, en una transacción
            self._migrando = None
            entrada = {"cuando": _ahora(), "quien": "(migración)",
                       "orden": "migración " + ", ".join(f'"{x}"' for x in mig["nombres"]),
                       "cambios": self.cambios_json(mig["cambios"])}
            self._historial.append(entrada)
            self._por_guardar_migracion = mig
            self.guardar(None, None, entrada)
            datos = len(mig["cambios"])
            print(f'(Migración: apliqué {entrada["orden"][10:]}: {datos} dato(s) cambiado(s)'
                  f'{", " + str(len(mig["quitar"])) + " dato(s) viejo(s) quitado(s) de la memoria" if mig["quitar"] else ""}.)\n')
            return None
        cambiados = {f[1] for f in self.cambios(d)}
        if cambiados or d.origen:  # cálculos que cambiaron (por ejemplo, si cambió una regla)
            self.guardar(cambiados, d.origen)
        return None

    def cambios(self, antes):
        """Filas: ("creado", n, tipo) | ("eliminado", n, tipo) | ("campo", n, k, previo, nuevo, es_nuevo).
        "antes" es un Diario (solo lo tocado) o una foto completa (la usa "lograr")."""
        if isinstance(antes, Diario):
            entradas = sorted(antes.hechos.items(), key=lambda kv: kv[1][0]._orden)
            presentes = [(n, o, campos) for n, (o, campos) in entradas if self.hechos.get(n) is o]
            eliminados = [(n, o) for n, (o, campos) in entradas
                          if self.hechos.get(n) is not o and campos is not None]
        else:
            hechos_antes = antes[0]
            presentes = [(n, o, hechos_antes[n][1] if n in hechos_antes else None) for n, o in self.hechos.items()]
            eliminados = [(n, o) for n, (o, _) in hechos_antes.items() if n not in self.hechos]
        lista = []
        for n, o, campos_antes in presentes:
            if campos_antes is None:
                lista.append(("creado", n, o._tipo))
                lista += [("campo", n, k, None, v, True) for k, v in o._campos.items()]
                continue
            for k, v in o._campos.items():
                if k not in campos_antes:
                    lista.append(("campo", n, k, None, v, True))
                else:
                    previo = campos_antes[k]
                    if previo != v or type(previo) is not type(v):
                        lista.append(("campo", n, k, previo, v, False))
        lista += [("eliminado", n, o._tipo) for n, o in eliminados]
        return lista

    def tabla_cambios(self, lista, sangria="    "):
        ancho = max([len(formato(f[3])) for f in lista if f[0] == "campo" and not f[5]] or [0])
        filas = []
        for f in lista:
            if f[0] == "creado":
                filas.append((f[1], "", f"(nuevo {f[2] or 'hecho'})"))
            elif f[0] == "eliminado":
                filas.append((f[1], "", "(eliminado)"))
            else:
                _, n, k, previo, v, nuevo = f
                texto = f"= {formato(v)}" if nuevo else f"{formato(previo).rjust(ancho)} → {formato(v)}"
                filas.append((n, k, texto))
        return tabla(filas, sangria)

    @staticmethod
    def _ordenar(lista):
        """Primero lo creado, luego los cambios, al final lo eliminado."""
        creados = {f[1] for f in lista if f[0] == "creado"}
        return ([f for f in lista if f[1] in creados] + [f for f in lista if f[1] not in creados and f[0] != "eliminado"]
                + [f for f in lista if f[0] == "eliminado"])

    def _marcar(self, antes, llamada):
        """Anota en el origen los datos que cambió la orden directamente."""
        for f in self.cambios(antes):
            if f[0] != "campo":
                continue
            _, n, k, previo, _, nuevo = f
            if self._es_derivado(n, k):
                continue
            anterior = self.origen.get((n, k), {}) if not nuevo else {}
            if nuevo:
                veces = 0
            else:
                veces = anterior.get("veces", 0) + 1 if anterior.get("tipo") == "suceso" else 1
            info = {"tipo": "suceso", "llamada": llamada, "nuevo": nuevo, "antes": previo, "veces": veces}
            if self._origen_reloj and (n, k) == self._origen_reloj["dato"]:  # lo puso el reloj
                info = {**self._origen_reloj["info"], "antes": previo}
            if getattr(self, "actor", None):  # quién y cuándo (auditoría)
                info["quien"], info["cuando"] = self.actor, _ahora()
            self._poner_origen((n, k), info)

    def _intentar(self, hacer, llamada, antes):
        """Ejecuta una orden sin deshacerla. Devuelve ("ok"|"roto"|"error", detalle)."""
        try:
            sin_permiso = self._sin_permiso(hacer)
            if sin_permiso:
                return "roto", sin_permiso
            Objeto.al_tocar = self._tocar if self._diario is not None else None
            quien = self.hechos.get(getattr(self, "actor", None) or "")
            if quien is not None:
                self.entorno["actor"] = quien  # un suceso puede usar a quien da la orden
            try:
                hacer()
            finally:
                Objeto.al_tocar = None
                self.entorno.pop("actor", None)
            if self._diario is not None:
                # Una lista se marca al leerla, antes de cambiarla por dentro: se repasa al final
                self._diario.cola_cuentas.extend(c for c in self._diario.sucios if c[0] == "c")
            self._marcar(antes, llamada)
            self.aplicar_derivados()
            por_consecuencia = self._aplicar_consecuencias(antes, llamada)
            self._revisar_referencias(antes)
            roto = self._transicion_rota(antes) or self.acuerdo_roto()  # el salto de estado es lo más directo
            if roto and isinstance(roto[0], Transicion) and (roto[1], roto[0].dato) in por_consecuencia:
                x = copy.copy(roto[0])  # el salto lo pidió una consecuencia: se dice cuál
                x.mensaje = f"{self._motivo(roto)} ({por_consecuencia[(roto[1], roto[0].dato)]})"
                roto = (x, roto[1])
            if not roto and self._diario is not None:
                self._revisar_errores(self._diario)
        except Exception as e:
            return "error", explicar(e, None)
        return ("roto", roto) if roto else ("ok", None)

    def _revisar_referencias(self, antes):
        """Un dato que se llama como un tipo (reserva.clase, producto.categoria) debe apuntar a un
        hecho de ese tipo: es la costumbre con la que Pacto ya razona sobre los datos (estados,
        pistas de la página), y aquí la vigila al guardar. Vale "" solo si es su valor por
        defecto (dato opcional); las listas no se revisan. Solo mira lo que cambió la orden."""
        for f in self.cambios(antes):
            if f[0] != "campo" or f[2] not in self.tipos:
                continue
            _, n, k, _, v, _ = f
            o = self.hechos.get(n)
            if o is None or o._tipo is None or k in o._secretos or isinstance(v, list) or v is None:
                continue
            if isinstance(v, Objeto) and v._tipo == k:
                continue
            if isinstance(v, str) and v == "" and self.tipos[o._tipo]["defectos"].get(k) == "":
                continue
            if isinstance(v, Objeto):
                es = f"{v._nombre} es de tipo {v._tipo}" if v._tipo else f"{v._nombre} es un hecho fijo"
            elif isinstance(v, str):
                es = "está vacío" if v == "" else f"es el texto {formato(v)}"
            else:
                es = f"es {formato(v)}"
            raise ErrorPacto(f'{n}.{k} debe apuntar a un hecho de tipo {k}, y {es}')

    LIMITE_CONSECUENCIAS = 50

    def _aplicar_consecuencias(self, antes, llamada):
        """Aplica las consecuencias hasta que nada cambie: si yoga.estado pasó a "cancelada" en esta
        orden, cada reserva que apunta a yoga pasa a "cancelada" (y eso puede provocar otras).
        Devuelve {(hecho, dato): por qué} de lo que cambió así, para los mensajes."""
        hechas = {}
        if not self.consecuencias:
            return hechas
        vistos = set()  # (consecuencia, hecho que la disparó): cada una se aplica una vez por orden
        for _ in range(self.LIMITE_CONSECUENCIAS):
            disparos = []
            for f in self.cambios(antes):
                if f[0] != "campo" or f[5]:
                    continue
                _, n, k, previo, ahora, _ = f
                for ci, x in enumerate(self.consecuencias):
                    if k == x.ref_dato and (ci, n) not in vistos and _mismo_valor(ahora, x.disparo) \
                            and not _mismo_valor(previo, x.disparo):
                        vistos.add((ci, n))
                        disparos.append((x, n))
            if not disparos:
                return hechas
            Objeto.al_tocar = self._tocar if self._diario is not None else None
            try:
                for x, n in disparos:
                    apuntado = self.hechos.get(n)
                    if x.ref is None:  # la dispara el mismo hecho
                        motivo = f'porque {n}.{x.ref_dato} pasó a {formato(x.disparo)}'
                        afectados = [apuntado] if apuntado is not None and apuntado._tipo == x.tipo else []
                    else:
                        motivo = f'porque su {x.ref} {n}.{x.ref_dato} pasó a {formato(x.disparo)}'
                        afectados = [h for h in self.instancias(x.tipo)  # quién apunta a él: se recorren todos
                                     if h._campos.get(x.ref) is apuntado]
                    for h in afectados:
                        local = {x.tipo: h}
                        if x.condicion is not None and not self.evaluar(x.condicion, x.linea, local):
                            continue  # "solo si": este hecho se deja como está
                        valor = x.valor if x.expresion is None else self.evaluar(x.expresion, x.linea, local)
                        if _mismo_valor(h._campos.get(x.dato, _FALTA), valor):
                            continue
                        previo = h._campos.get(x.dato)
                        setattr(h, x.dato, valor)
                        hechas[(h._nombre, x.dato)] = f'es una consecuencia: {motivo}'
                        info = {"tipo": "consecuencia", "acuerdo": x.acuerdo, "linea": int(x.linea),
                                "archivo": getattr(x.linea, "archivo", None), "antes": previo,
                                "por": [n, x.ref_dato], "disparo": x.disparo, "llamada": llamada,
                                "mismo": x.ref is None}
                        if getattr(self, "actor", None):
                            info["quien"], info["cuando"] = self.actor, _ahora()
                        self._poner_origen((h._nombre, x.dato), info)
            finally:
                Objeto.al_tocar = None
            self.aplicar_derivados()
        raise ErrorPacto(f"las consecuencias no terminan: después de {self.LIMITE_CONSECUENCIAS} vueltas "
                         f"siguen provocando cambios")

    def _estados_iniciales(self, tipo, dato):
        """Con qué valor puede empezar un dato con transiciones: lo de "empieza en"; si no, su
        valor por defecto; si no tiene, cualquier estado de las transiciones."""
        if (tipo, dato) in self._iniciales:
            return self._iniciales[(tipo, dato)]
        defectos = self.tipos[tipo]["defectos"]
        if dato in defectos:
            return [defectos[dato]]
        return [v for x in self.transiciones if (x.tipo, x.dato) == (tipo, dato) for v in (x.desde, x.hacia)]

    def _transicion_rota(self, antes):
        """Compara cada dato con transiciones antes y después de la orden. Devuelve
        (transición, hecho) si hubo un salto que no está permitido, o None."""
        if not self.transiciones:
            return None
        con_transiciones = {(x.tipo, x.dato) for x in self.transiciones}
        for f in self.cambios(antes):
            if f[0] == "creado" and f[2]:
                obj = self.hechos[f[1]]
                for tipo, dato in con_transiciones:
                    if tipo == obj._tipo and dato in obj._campos:
                        iniciales = self._estados_iniciales(tipo, dato)
                        if not any(_mismo_valor(obj._campos[dato], v) for v in iniciales):
                            x = next(x for x in self.transiciones if (x.tipo, x.dato) == (tipo, dato))
                            mal = Transicion(x.acuerdo, tipo, dato, None, obj._campos[dato], None, x.linea, False)
                            mal.mensaje = (f"{f[1]}.{dato} no puede empezar en {formato(obj._campos[dato])} "
                                           f"(puede empezar en {', '.join(formato(v) for v in iniciales)})")
                            return mal, f[1]
            elif f[0] == "campo" and not f[5]:
                _, n, dato, previo, ahora, _ = f
                obj = self.hechos.get(n)
                if obj is None or (obj._tipo, dato) not in con_transiciones or _mismo_valor(previo, ahora):
                    continue
                posibles = [x for x in self.transiciones if (x.tipo, x.dato) == (obj._tipo, dato)
                            and _mismo_valor(x.desde, previo) and _mismo_valor(x.hacia, ahora)]
                if not posibles:
                    x = next(x for x in self.transiciones if (x.tipo, x.dato) == (obj._tipo, dato))
                    mal = Transicion(x.acuerdo, obj._tipo, dato, previo, ahora, None, x.linea, False)
                    return mal, n
                fallo = None
                for x in posibles:
                    if x.condicion is None or self._cumple_condicion_de_salto(x, obj):
                        fallo = None
                        break
                    fallo = x
                if fallo:
                    return fallo, n
        return None

    def _cumple_condicion_de_salto(self, x, obj):
        actor = getattr(self, "actor", None)
        if actor is None and re.search(r"\bactor\b", x.condicion):
            return True  # sin usuario (la terminal es el dueño): no se revisa lo que pide de "actor"
        locales = {x.tipo: obj}
        if actor is not None:
            locales["actor"] = self.hechos.get(actor)
        return self.evaluar(x.condicion, x.linea, locales)

    def _revisar_errores(self, d):
        """Un hecho que una cuenta o un índice no pudo revisar (ej. le faltaba un dato que se
        calcula después) se reintenta ahora, con todo calculado. Si sigue fallando, la orden
        falla: el resultado de esa cuenta no sería confiable."""
        for clase, clave, n in list(d.errores):
            if clase == "cuenta" and clave in self._cuentas:
                self._reevaluar(clave, n)
                error = self._cuentas[clave]["errores"].get(n)
            elif clase == "grupo" and clave in self._grupos:
                self._poner_grupo(clave, n, self._miembro(clave, n))
                error = self._grupos[clave]["errores"].get(n)
            elif clase == "rango" and clave in self._rangos:
                self._poner_rango(clave, n, self._miembro_rango(clave, n))
                error = self._rangos[clave]["errores"].get(n)
            else:
                continue
            if error is not None:
                raise error

    def _sin_permiso(self, hacer):
        """Si quien da la orden no tiene permiso, devuelve (permiso, None). Sin "actor" (la
        terminal sin "entrar") no se revisan: es el dueño de la máquina."""
        actor = getattr(self, "actor", None)
        if getattr(hacer, "permiso", None) is None or (not self.permisos and actor is None):
            return None
        # Una orden puede tener varias acciones (cambiar a.x = 1, a.y = 2): todas deben poder
        for accion in getattr(hacer, "permisos", None) or [hacer.permiso]:
            if actor is not None and getattr(self, "_desde_web", False):
                self._no_ve(accion, actor)
            # Sin usuario (la terminal es el dueño) solo se revisan las condiciones sin "actor"
            aplicables = [x for x in self.permisos if x.aplica(accion[0]) and (actor is not None or not x.usa_actor)]
            if not aplicables:
                continue
            locales = accion[1]()
            if actor is not None:
                quien = self.hechos.get(actor)
                if quien is None:
                    raise ErrorPacto(f'el usuario "{actor}" ya no existe: sal de la sesión y entra con otro')
                locales = {**locales, "actor": quien}
                if (x := self.regla_que_impide_entrar(actor)) is not None:
                    # Ya no puede entrar (ej. lo desactivaron): tampoco puede seguir dando órdenes
                    hacer.permiso = (("entrar", None), lambda: {quien._tipo: quien})
                    return x, None
            for x in aplicables:
                if not self.evaluar(x.condicion, x.linea, locales):
                    hacer.permiso = accion  # "por qué se rechazó" muestra los datos de esta acción
                    return x, None
        # Lo que no se declara, no se permite (después de las condiciones, que explican más)
        if actor is not None:
            for accion in getattr(hacer, "permisos", None) or [hacer.permiso]:
                if motivo := self._sin_regla(accion[0]):
                    raise ErrorPacto(motivo)
        return None

    def _sin_regla(self, accion):
        """Con alguien dentro, crear, cambiar y eliminar están prohibidos si ninguna regla con
        "actor" los permite: lo que no se declara, no se permite. None si es otra acción o hay regla."""
        if accion[0] not in ("crear", "cambiar", "eliminar"):
            return None
        if any(x.usa_actor and x.aplica(accion) for x in self.permisos):
            return None
        texto = Permiso(None, accion, "", 0).texto_accion()
        return (f'nadie puede {texto} al entrar con un usuario: falta una regla como '
                f'«siempre {texto} solo si actor.rol == "admin"»')

    def sin_regla_al_entrar(self):
        """Con usuarios con clave: lo que nadie que entró puede crear, cambiar o eliminar porque
        ninguna regla lo permite (_sin_regla), como [(tipo o hecho, ["crear", "nombre", ...])]."""
        if not self.hay_claves():
            return []
        calculados = {}
        for d in self.derivados:
            calculados.setdefault(d.objetivo[0], set()).add(d.objetivo[1])
        filas = []
        for tipo, t in self.tipos.items():
            acciones = [a for a in ("crear", "eliminar") if self._sin_regla((a, tipo))]
            acciones += [f"cambiar {c}" for c in t["campos"] if c not in t["al_crear"]
                         and c not in calculados.get(tipo, ()) and self._sin_regla(("cambiar", tipo, c))]
            if acciones:
                filas.append((tipo, acciones))
        for o in self.hechos.values():
            if o._tipo is None:
                acciones = [f"cambiar {c}" for c in o._campos if c not in calculados.get(o._nombre, ())
                            and self._sin_regla(("cambiar", o._nombre, c))]
                if acciones:
                    filas.append((o._nombre, acciones))
        return filas

    def _no_ve(self, accion, actor):
        """Una orden de la web no cambia ni elimina lo que quien la da no puede ver: se le dice lo
        mismo que si no existiera, como en /api/hechos. (La terminal no filtra: es el dueño.)"""
        if accion[0][0] in ("cambiar", "eliminar"):
            obj = next(iter(accion[1]().values()), None)
            dato = accion[0][2] if accion[0][0] == "cambiar" else None
            if obj is not None and not self.puede_ver(obj, actor):
                raise ErrorPacto(f'no existe "{obj._nombre}"')
            if obj is not None and dato and not self.puede_ver(obj, actor, dato):
                raise ErrorPacto(f'no existe "{obj._nombre}.{dato}"')

    def _motivo(self, roto):
        r, en = roto
        if isinstance(r, Transicion):
            if r.mensaje:
                return r.mensaje
            if r.declarada:
                return f"{en}.{r.dato} pasa de {formato(r.desde)} a {formato(r.hacia)} solo si {r.condicion}"
            return f"{en}.{r.dato} no puede pasar de {formato(r.desde)} a {formato(r.hacia)}"
        if isinstance(r, Permiso) and not r.usa_actor:
            return r.mensaje or f"no se puede {r.texto_accion()}: no se cumple {r.condicion}"
        if isinstance(r, Permiso):
            return r.mensaje or f'{getattr(self, "actor", None)} no tiene permiso: {r.texto_accion()} solo si {r.condicion}'
        return r.mensaje or f"no se cumple «{getattr(r, 'texto', r.condicion)}»"

    # ---------- "por qué se rechazó" ----------
    def _explicar_rechazo(self, llamada, detalle, hacer, d, simular):
        """Las líneas de "por qué se rechazó": la regla con los valores de ese momento (se arma
        antes de deshacer la orden) y de dónde salen los datos que cambió la orden."""
        r, en = detalle
        verbo = "se rechazaría" if simular else "se rechazó"
        lineas = [f'{llamada} {verbo} por el acuerdo "{r.acuerdo}" (línea {r.linea}){f" en {en}" if en else ""}:']
        self._sin_cache = True  # contar recorre todo: no toca las cuentas guardadas de la orden
        self._tapado = False
        try:
            lineas += self._lineas_de_rechazo(r, en, hacer, d)
        except ErrorPacto as e:
            lineas.append(f"    (no pude mostrar los valores: {e})")
        finally:
            self._sin_cache = False
        return lineas

    def _lineas_de_rechazo(self, r, en, hacer, d):
        actor = self.hechos.get(getattr(self, "actor", None) or "")
        con_actor = {"actor": actor} if actor is not None else {}
        if isinstance(r, Permiso):
            locales = {**hacer.permiso[1](), **con_actor}
            nombres = {k: v._nombre for k, v in locales.items() if isinstance(v, Objeto) and k != "actor"}
            lineas = [f"    {r.texto_accion()} solo si {r.condicion}"]
            if actor is not None and r.usa_actor:
                lineas.append(f"    (actor es {actor._nombre}, quien dio la orden)")
            return lineas + self._desglose(r.condicion, locales, r.linea, nombres, "    ")

        if isinstance(r, Transicion):
            obj = self.hechos[en]
            if r.desde is None and not r.declarada:
                lineas = [f"    {r.mensaje}"]
            elif not r.declarada:
                destinos = [formato(x.hacia) for x in self.transiciones if (x.tipo, x.dato) == (r.tipo, r.dato)
                            and _mismo_valor(x.desde, r.desde)]
                lineas = [f"    {en}.{r.dato} pasó de {formato(r.desde)} a {formato(r.hacia)}, "
                          "y ese salto no está declarado.",
                          f"    Desde {formato(r.desde)} puede pasar a: {', '.join(destinos)}." if destinos else
                          f"    Desde {formato(r.desde)} no puede pasar a ningún otro estado."]
            else:
                lineas = [f"    {r.tipo}.{r.dato} pasa de {formato(r.desde)} a {formato(r.hacia)} solo si {r.condicion}"]
                lineas += self._desglose(r.condicion, {r.tipo: obj, **con_actor}, r.linea, {r.tipo: en}, "    ")
            return lineas + self._cambiado_en_la_orden([(en, r.dato)], d)

        lineas = [f"    siempre {r.texto}"]
        if r.cruce:
            tipo, inicio, fin, grupo = r.cruce
            obj = self.hechos[en]
            otro = self._cruza_con(obj, r)
            def tramo(o):
                return f"de {formato(o._campos[inicio])} a {formato(o._campos[fin])}"
            de_grupo = "".join(f", {c} = {formato(obj._campos[c])}" for c in grupo)
            lineas.append(f"    {en} va {tramo(obj)}{de_grupo}")
            if otro is not None:
                lineas.append(f"    y se cruza con {'otro que no ves' if self._oculto(otro._nombre) else otro._nombre}, "
                              f"que va {tramo(otro)}")
            return lineas + self._cambiado_en_la_orden([(en, c) for c in (inicio, fin, *grupo)], d)
        if r.unico:
            tipo, campos = r.unico
            obj = self.hechos[en]
            clave = self._clave_unica(obj, campos, r)
            otros = [i._nombre for i in self.instancias(tipo) if i is not obj and self._clave_unica(i, campos, r) == clave]
            otros = ["otro que no ves" if self._oculto(n) else n for n in otros]
            valores = ", ".join(f"{c} = {Secreto.TAPADO if self._oculto(en, c) else formato(obj._campos[c])}"
                                for c in campos)
            lineas.append(f"    {en} tiene {valores}, igual que {', '.join(otros)}")
            return lineas + self._cambiado_en_la_orden([(en, c) for c in campos], d)

        tipo = self.tipo_de_regla(r.condicion)
        locales = {tipo: self.hechos[en]} if en else None
        nombres = {tipo: en} if en else {}
        partes = _separar(r.texto, "cuando")
        if len(partes) == 2:
            lineas.append("    cuando:")
            lineas += self._desglose(partes[1], locales, r.linea, nombres, "        ")
            lineas.append("    debe cumplirse:")
            lineas += self._desglose(partes[0], locales, r.linea, nombres, "        ")
        else:
            lineas += self._desglose(r.condicion, locales, r.linea, nombres, "    ")
        _, _, leidos = self._leyendo(lambda: self.evaluar(r.condicion, r.linea, locales))
        return lineas + self._cambiado_en_la_orden(leidos, d)

    def _desglose(self, texto, locales, linea, nombres, sangria):
        """Cada parte de una condición con su valor: ✔ o ✘, y los dos lados de una comparación."""
        texto = _quitar_parentesis(texto)
        for palabra, titulo in (("o", "basta con que se cumpla una:"), ("y", None)):
            partes = _separar(texto, palabra)
            if len(partes) > 1:
                lineas = [f"{sangria}{titulo}"] if titulo else []
                for p in partes:
                    lineas += self._desglose(p, locales, linea, nombres, sangria + ("    " if titulo else ""))
                return lineas
        escrito = _con_nombres(texto, nombres)
        try:
            ok, _, leidos = self._leyendo(lambda: self.evaluar(texto, linea, locales))
        except ErrorPacto as e:
            leidos = {(x[1], x[2]) for x in self._ultimo_leido if x[0] == "c"}
            if any([self._oculto(h, c) for h, c in leidos]):
                e = "usa datos que no ves"
            return [f"{sangria}? {escrito}   (no se pudo calcular: {e})"]
        resultado = f"{sangria}{'✔' if ok else '✘'} {escrito}"
        if any([self._oculto(h, c) for h, c in leidos]):  # quien pregunta no ve algún valor
            return [f"{resultado}   →   {Secreto.TAPADO}"]
        comp = _comparacion(texto)
        try:
            if comp:
                valores = (f"{formato(self.evaluar(comp[0], linea, locales))} {comp[1]} "
                           f"{formato(self.evaluar(comp[2], linea, locales))}")
                if valores != escrito:
                    resultado += f"   →   {valores}"
            elif not isinstance(ok, bool):
                resultado += f"   →   {formato(ok)}"
        except ErrorPacto:
            pass
        return [resultado]

    def _cambiado_en_la_orden(self, leidos, d):
        """De lo que leyó la regla, lo que cambió esta orden, con su "por qué"."""
        cambiados = {(f[1], f[2]) for f in self.cambios(d) if f[0] == "campo"}
        datos = [(h, c) for h, c in leidos if (h, c) in cambiados and not self._oculto(h, c)]
        if not datos:
            return []
        datos.sort(key=lambda x: (self.hechos[x[0]]._orden, x[1]))
        lineas, vistos = ["  Lo que cambió la orden (antes de deshacerla):"], set()
        for h, c in datos[:8]:
            if (h, c) not in vistos:
                lineas += self._explicar(h, c, 1, vistos)
        if len(datos) > 8:
            lineas.append(f"    (y {len(datos) - 8} datos más)")
        return lineas

    def por_que_se_rechazo(self):
        if not getattr(self, "_rechazo", None):
            print("Todavía no se rechazó ninguna orden.")
            return
        print("\n".join(self._rechazo))

    def ejecutar_accion(self, llamada, hacer, simular=False):
        if any(x.usa_actor for x in self.permisos) and getattr(self, "actor", None) is None \
                and not getattr(self, "_avisado", False):
            self._avisado = True
            print('(Aviso: no entraste con ningún usuario, así que no se revisan los permisos de usuario: la '
                  'terminal es el dueño. Para usar los permisos de alguien, escribe "entrar nombre".)')
        estado, detalle, lista = self.probar_accion(llamada, hacer, simular)
        self._imprimir_resultado(llamada, estado, detalle, lista, simular)

    def probar_accion(self, llamada, hacer, simular=False, proponer=True):
        """Ejecuta una orden. Si se rompe un acuerdo o es una simulación, la deshace.
        Devuelve (estado, detalle, cambios): estado es "ok", "roto" (detalle = (regla, hecho))
        o "error" (detalle = mensaje). Con proponer, un suceso rechazado deja en _propuestas
        formas parecidas que sí se pueden."""
        self.al_reloj()
        d = self._diario = Diario(completo=self._completo)
        try:
            estado, detalle = self._intentar(hacer, llamada, d)
            por_permiso = estado == "roto" and isinstance(detalle[0], (Permiso, Transicion))
            if estado in ("ok", "roto") and not por_permiso and not d.completo and os.environ.get("PACTO_VERIFICAR"):
                fallo = self._verificar(estado, detalle)
                if fallo:
                    estado, detalle = "error", fallo
            if estado == "roto":  # los valores de ese momento, antes de deshacer la orden
                self._rechazo = self._explicar_rechazo(llamada, detalle, hacer, d, simular)
            lista = self._ordenar(self.cambios(d)) if estado == "ok" else []
        finally:
            self._diario = None
        # Los avisos se arman con el mundo ya cambiado (también al simular: "avisaría a ...")
        self._avisos_ultimos = self._armar_avisos(lista) if estado == "ok" else []

        if simular or estado != "ok":
            self._deshacer(d)
        else:
            self._completo = False
            quien = "(reloj)" if self._origen_reloj else getattr(self, "actor", None)
            entrada = {"cuando": _ahora(), "quien": quien, "orden": llamada, "cambios": self.cambios_json(lista)}
            self._historial.append(entrada)
            del self._historial[:-1000]  # en memoria quedan las últimas 1000 (en la base, todas)
            for a in self._avisos_ultimos:
                self._n_aviso += 1
                a["n"] = self._n_aviso
                if self.envios and not a.get("error") and a.get("tipo") in self.envios:
                    self._encolar_envio(a)
            self.buzon.extend(self._avisos_ultimos)
            del self.buzon[:-1000]
            self.guardar({f[1] for f in lista}, d.origen, entrada)
        if proponer:  # con el mundo ya como estaba antes de la orden
            self._propuestas = self._buscar_propuestas(hacer, detalle) if estado == "roto" else []
            if not simular and estado in ("ok", "roto"):  # una orden de verdad (no el reloj): aprender
                self._aprender(llamada, hacer, estado, detalle)
        return estado, detalle, lista

    # ---------- envíos de avisos ("enviar avisos de tipo a VARIABLE") ----------
    # Cada aviso para un hecho de ese tipo se guarda en la bandeja de salida (_pacto_salidas) en la
    # misma transacción que la orden, y el servidor lo manda (servir: enviador) con reintentos.
    ESPERAS_DE_ENVIO = (10, 60, 300, 900, 1800, 3600, 7200, 14400, 28800, 43200, 86400, 86400)

    def _encolar_envio(self, aviso):
        variable = self.envios[aviso["tipo"]][0]
        ident = uuid.uuid4().hex
        self._n_salida = max(getattr(self, "_n_salida", 0) + 1, time.time_ns() // 1000)
        para = self.hecho_json(aviso["para"]) if aviso["para"] in self.hechos else None
        cuerpo = json.dumps({"id": ident, "aviso": aviso, "para": para}, ensure_ascii=False, default=str)
        envio = {"id": ident, "orden": self._n_salida, "variable": variable, "cuerpo": cuerpo, "intentos": 0,
                 "proximo": time.time(), "estado": "pendiente", "error": None, "creado": _ahora()}
        self._salidas.append(envio)
        self._salidas_nuevas.append(envio)

    def cargar_salidas(self):
        """Al arrancar el servidor: los envíos pendientes guardados (y se olvidan los enviados viejos)."""
        if not self.memoria:
            return
        limite = (dt.datetime.now() - dt.timedelta(days=7)).isoformat(timespec="seconds")
        self._en_memoria([("DELETE FROM _pacto_salidas WHERE estado = 'enviado' AND creado < ?", (limite,))])
        columnas = ("id", "orden", "variable", "cuerpo", "intentos", "proximo", "estado", "error", "creado")
        try:
            filas = self._conexion().execute(
                "SELECT id, orden, variable, cuerpo, intentos, proximo, estado, error, creado FROM _pacto_salidas "
                "WHERE estado = 'pendiente' ORDER BY orden").fetchall()
        except ERRORES_BD:
            return
        guardados = [dict(zip(columnas, f)) for f in filas]
        ids = {g["id"] for g in guardados}
        self._salidas = guardados + [e for e in self._salidas if e["id"] not in ids]

    def resultado_de_envio(self, envio, ok, error, escala=1.0):
        """Anota cómo salió un envío: enviado, o un reintento más tarde, o fallido tras muchos."""
        if ok:
            envio["estado"], envio["error"] = "enviado", None
        else:
            envio["intentos"] += 1
            envio["error"] = error
            if envio["intentos"] > len(self.ESPERAS_DE_ENVIO):
                envio["estado"] = "fallido"
                print(f"Aviso: el envío {envio['id'][:8]} a {envio['variable']} falló {envio['intentos']} veces y "
                      f"se dejó de intentar ({error}). Escribe \"salidas\" para verlo.", flush=True)
            else:
                envio["proximo"] = time.time() + self.ESPERAS_DE_ENVIO[envio["intentos"] - 1] * escala
                if envio["intentos"] == 1:
                    print(f"Aviso: no pude enviar a {envio['variable']} ({error}); lo reintento solo.", flush=True)
        if envio["estado"] != "pendiente" and envio in self._salidas:
            self._salidas.remove(envio)
        self._en_memoria([("UPDATE _pacto_salidas SET intentos = ?, proximo = ?, estado = ?, error = ? WHERE id = ?",
                           (envio["intentos"], envio["proximo"], envio["estado"], envio["error"], envio["id"]))])

    def mostrar_salidas(self):
        """La orden "salidas": lo pendiente y lo que falló."""
        if self.memoria:
            try:
                filas = self._conexion().execute(
                    "SELECT id, variable, estado, intentos, error, creado, cuerpo FROM _pacto_salidas "
                    "WHERE estado != 'enviado' ORDER BY orden").fetchall()
            except ERRORES_BD:
                filas = []
        else:
            filas = [(e["id"], e["variable"], e["estado"], e["intentos"], e["error"], e["creado"], e["cuerpo"])
                     for e in self._salidas if "vence" not in e]  # los códigos de entrada no se muestran
        if not filas:
            print("No hay envíos pendientes ni fallidos.")
            return
        print(f"Envíos pendientes o fallidos: {len(filas)}")
        print(tabla([("", "a", "estado", "intentos", "aviso", "error")] +
                     [(i[:8], v, e, str(n), f'{json.loads(c)["aviso"].get("para")}: {json.loads(c)["aviso"].get("texto")}',
                       err or "") for i, v, e, n, err, _, c in filas]))

    def reintentar_salidas(self):
        """La orden "reintentar salidas": los fallidos vuelven a la bandeja."""
        self._en_memoria([("UPDATE _pacto_salidas SET estado = 'pendiente', intentos = 0, proximo = ? "
                           "WHERE estado = 'fallido'", (time.time(),))])
        print("Los envíos fallidos vuelven a intentarse cuando el servidor esté en marcha.")

    # ---------- "cuando llega": lo que aplica el reloj ----------
    def _llegadas(self):
        """(lo que ya llegó [(momento, n° de regla, hecho)], el próximo momento que falta o None)."""
        ahora = self.entorno["ahora"]
        vencidas, proxima = [], None
        for xi, x in enumerate(self.al_llegar):
            for o in self.instancias(x.tipo):
                local = {x.tipo: o}
                try:
                    momento = self.evaluar(x.momento, x.linea, local)
                    if isinstance(momento, dt.date) and not isinstance(momento, dt.datetime):
                        momento = dt.datetime.combine(momento, dt.time())
                    if not isinstance(momento, dt.datetime):
                        continue  # vacío (""): todavía no tiene hora
                    rastro = self.origen.get((o._nombre, x.dato), {})
                    if rastro.get("tipo") == "reloj" and rastro.get("linea") == int(x.linea) \
                            and rastro.get("momento") == momento.isoformat():
                        continue  # ya lo puso el reloj con este momento
                    if x.expresion is None and _mismo_valor(o._campos.get(x.dato), x.valor):
                        continue
                    if (xi, o._nombre, momento) in self._llegadas_fallidas:
                        continue
                    if x.condicion is not None and not self.evaluar(x.condicion, x.linea, local):
                        continue
                except ErrorPacto:
                    continue  # algo no se puede calcular todavía: se mira en la próxima vuelta
                if momento <= ahora:
                    vencidas.append((momento, xi, o._nombre))
                elif proxima is None or momento < proxima:
                    proxima = momento
        return sorted(vencidas), proxima

    def proxima_llegada(self):
        """El próximo momento en que el reloj tiene algo que hacer (o None)."""
        return self._llegadas()[1] if self.al_llegar else None

    def aplicar_llegadas(self):
        """Aplica, una por una y como órdenes, las reglas "cuando llega" cuyo momento ya pasó. Lo
        aplicado queda en _llegadas_hechas (para las novedades del servidor)."""
        self._en_reloj = True
        try:
            for _ in range(self.LIMITE_CONSECUENCIAS * 20):
                vencidas, _ = self._llegadas()
                if not vencidas:
                    return
                momento, xi, nombre = vencidas[0]
                self._aplicar_llegada(self.al_llegar[xi], xi, self.hechos[nombre], momento)
        finally:
            self._en_reloj = False

    def _aplicar_llegada(self, x, xi, o, momento):
        cual = _con_nombres(x.momento, {x.tipo: o._nombre})
        llamada = f"llegó {cual} ({formato(momento)})"

        def hacer():
            valor = x.valor if x.expresion is None else self.evaluar(x.expresion, x.linea, {x.tipo: o})
            setattr(o, x.dato, valor)
        self._origen_reloj = {"dato": (o._nombre, x.dato), "info": {
            "tipo": "reloj", "acuerdo": x.acuerdo, "linea": int(x.linea), "archivo": getattr(x.linea, "archivo", None),
            "llega": cual, "momento": momento.isoformat(), "cuando": _ahora()}}
        actor, self.actor = getattr(self, "actor", None), None
        try:
            estado, detalle, lista = self.probar_accion(llamada, hacer, proponer=False)
        finally:
            self.actor, self._origen_reloj = actor, None
        rastro = self.origen.get((o._nombre, x.dato), {})
        if estado == "ok" and rastro.get("momento") != momento.isoformat():
            self._llegadas_fallidas.add((xi, o._nombre, momento))  # el valor ya era ese: no se repite
        if estado == "ok":
            print(f'(Reloj: {llamada}: {o._nombre}.{x.dato} pasó a {formato(o._campos.get(x.dato))}.)')
            self._imprimir_avisos("    ", "Aviso para")
            self._llegadas_hechas.append({"orden": llamada, "cambios": self.cambios_json(lista),
                                          "avisos": list(self._avisos_ultimos)})
        else:
            self._llegadas_fallidas.add((xi, o._nombre, momento))
            motivo = self._motivo(detalle) if estado == "roto" else detalle
            print(f'Aviso: el reloj no pudo aplicar «{x.texto()}» a {o._nombre} ({llamada}): {motivo}.')

    def _armar_avisos(self, lista):
        """Los avisos que provoca una orden aceptada: [{para, tipo, sobre, texto, acuerdo, linea}].
        Un aviso que no se puede armar (ej. un dato que falta) no deshace la orden: va con "error"."""
        salida = []
        if not self.reglas_de_aviso:
            return salida
        for f in lista:
            for a in self.reglas_de_aviso:
                obj = self.hechos.get(f[1])
                if obj is None or obj._tipo != a.tipo:
                    continue
                if a.disparo[0] == "crea":
                    if f[0] != "creado":
                        continue
                elif not (f[0] == "campo" and not f[5] and f[2] == a.disparo[1]
                          and _mismo_valor(f[4], a.disparo[2]) and not _mismo_valor(f[3], a.disparo[2])):
                    continue
                salida += self._avisos_de(a, obj)
        return salida

    def _avisos_de(self, a, obj):
        base = {"acuerdo": a.acuerdo, "linea": int(a.linea), "archivo": getattr(a.linea, "archivo", None),
                "sobre": obj._nombre, "cuando": _ahora()}
        local = {a.tipo: obj}
        try:
            if a.cada:
                destinos = [c for c in self.instancias(a.cada)
                            if a.cada_donde is None or self.evaluar(a.cada_donde, a.linea, {**local, a.cada: c})]
            else:
                quien = self.evaluar(a.destino, a.linea, local)
                destinos = [quien] if isinstance(quien, Objeto) else []  # sin destinatario (ej. ""): nadie
            avisos = []
            for d in destinos:
                texto = self.evaluar(a.texto, a.linea, {**local, **({a.cada: d} if a.cada else {})})
                avisos.append({**base, "para": d._nombre, "tipo": d._tipo,
                               "texto": texto if isinstance(texto, str) else formato(texto)})
            return avisos
        except ErrorPacto as e:
            return [{**base, "para": None, "tipo": None, "texto": None, "error": str(e)}]

    def cambios_json(self, lista):
        """Las filas de cambios() en JSON (las claves, tapadas)."""
        cambios = []
        for f in lista:
            if f[0] in ("creado", "eliminado"):
                cambios.append({"hecho": f[1], "cambio": f[0], "tipo": f[2]})
            else:
                _, n, k, previo, v, nuevo = f
                cambios.append({"hecho": n, "cambio": "dato", "dato": k, "nuevo": nuevo,
                                "antes": None if nuevo else self.a_json(previo), "ahora": self.a_json(v)})
        return cambios

    def historial_para(self, cuantas, actor=None):
        """El historial que ve ese usuario: sin los cambios de lo que no puede ver, y sin las
        órdenes que solo cambiaron eso (salvo las suyas)."""
        ordenes = self.historial(cuantas)
        if not any(x.accion[0] == "ver" for x in self.permisos):
            return ordenes
        salida = []
        for o in ordenes:
            cambios = self.cambios_para(o["cambios"], actor)
            if cambios or (actor and o["quien"] == actor):
                # Los datos que no ve tampoco se leen en el texto de la orden (costo=24500 →
                # costo=••••), salvo en sus propias órdenes
                ocultos = {c["dato"] for c in o["cambios"] if c.get("dato") and c not in cambios}
                orden = o["orden"] if actor and o["quien"] == actor else self._tapar(o["orden"], ocultos)
                salida.append({**o, "orden": orden, "cambios": cambios})
        return salida

    def historial(self, cuantas=20):
        """Las últimas órdenes aceptadas, la más nueva primero."""
        if self.memoria:
            try:
                filas = self._conexion().execute(
                    "SELECT cuando, quien, orden, cambios FROM _pacto_historial ORDER BY id DESC LIMIT ?", (cuantas,))
                return [{"cuando": c, "quien": q, "orden": o, "cambios": json.loads(x)} for c, q, o, x in filas]
            except ERRORES_BD as e:
                raise ErrorPacto(f"no pude leer el historial ({e})") from None
        return list(reversed(self._historial[-cuantas:]))

    def mostrar_historial(self, cuantas):
        ordenes = self.historial(cuantas)
        if not ordenes:
            print("Todavía no hay órdenes en el historial.")
            return
        print(f"Historial (las últimas {len(ordenes)}, la más nueva primero):")
        print(tabla([(_fecha(o["cuando"]), o["quien"] or "(terminal)", o["orden"]) for o in ordenes]))

    def _imprimir_avisos(self, sangria, palabra):
        for a in self._avisos_ultimos:
            if a.get("error"):
                print(f'{sangria}Un aviso del acuerdo "{a["acuerdo"]}" no se pudo armar: {a["error"]}')
            else:
                print(f'{sangria}{palabra} {a["para"]}: {a["texto"]}')

    def _imprimir_resultado(self, llamada, estado, detalle, lista, simular):
        donde = f" en {detalle[1]}" if estado == "roto" and detalle[1] else ""
        if estado == "roto":
            donde += lugar(detalle[0].linea)
        if simular:
            print(f"? Si ocurriera {llamada}:")
            if estado == "ok":
                print("    ✔ Funcionaría. Esto cambiaría:")
                print(self.tabla_cambios(lista, "        "))
                self._imprimir_avisos("        ", "Avisaría a")
            elif estado == "roto" and isinstance(detalle[0], Permiso):
                razon = "no hay permiso" if detalle[0].usa_actor else "no se puede"
                print(f'    ✘ Se rechazaría: {razon}. Lo pide el acuerdo "{detalle[0].acuerdo}"{donde}:')
                print(f"      {self._motivo(detalle)}.")
            elif estado == "roto":
                print(f'    ✘ Se rechazaría. Rompe el acuerdo "{detalle[0].acuerdo}"{donde}:')
                print(f"      {self._motivo(detalle)}.")
            else:
                print(f"    ✘ Daría un error: {detalle}")
            if estado == "roto":
                self._imprimir_propuestas("      ")
                print('      (escribe "por qué se rechazó" para ver los valores)')
            print("    (Es una simulación: no se cambió nada.)")
            return

        if estado == "ok":
            print(f"✔ {llamada}")
            print(self.tabla_cambios(lista))
            self._imprimir_avisos("    ", "Aviso para")
        elif estado == "roto" and isinstance(detalle[0], Permiso):
            print(f"✘ {llamada} — {'sin permiso' if detalle[0].usa_actor else 'no se puede'}")
            print(f'    Lo pide el acuerdo "{detalle[0].acuerdo}"{donde}:')
            print(f"    {self._motivo(detalle)}.")
            self._imprimir_propuestas("    ")
            print('    (escribe "por qué se rechazó" para ver los valores)')
        elif estado == "roto":
            print(f"✘ {llamada} — rechazado")
            print(f'    Rompe el acuerdo "{detalle[0].acuerdo}"{donde}:')
            print(f"    {self._motivo(detalle)}.")
            self._imprimir_propuestas("    ")
            print('    (escribe "por qué se rechazó" para ver los valores)')
        else:
            print(f"✘ {llamada} — error")
            print(f"    {detalle}")

    # ---------- órdenes que llegan de afuera (servidor web) ----------
    # Aquí no se usa evaluar(): los datos de una orden solo pueden ser números, textos,
    # verdadero/falso, listas de eso o nombres de hechos. Así nadie puede mandar una
    # expresión de Python que salga del entorno restringido.
    def _valor_seguro(self, texto):
        texto = texto.strip()
        if re.fullmatch(r"-?\d+", texto):
            return int(texto)
        if re.fullmatch(r"-?\d+\.\d+", texto):
            return float(texto)
        # con \" \\ \n \r \t dentro (como los escribe _texto_seguro): sigue siendo solo un texto
        if re.fullmatch(r'"(?:[^"\\]|\\["\\nrt])*"', texto):
            return _leer_texto(texto)
        if texto in ("verdadero", "falso"):
            return texto == "verdadero"
        if m := re.fullmatch(r'fecha\("([0-9T: -]+)"\)', texto):
            return _a_fecha(m.group(1))
        if texto in ("hoy", "ahora"):
            return self.entorno[texto]
        if texto.startswith("[") and texto.endswith("]"):
            dentro = texto[1:-1].strip()
            return [self._valor_seguro(x) for x in _separar_comas(dentro)] if dentro else []
        if re.fullmatch(r"[^\W\d_]\w*", texto) and texto in self.hechos:
            actor = getattr(self, "actor", None)
            # un hecho que quien da la orden no ve se trata como si no existiera
            if not actor or self.puede_ver(self.hechos[texto], actor):
                return self.hechos[texto]
        raise ErrorPacto(f"no entiendo el dato {texto or '(vacío)'}: se aceptan números, textos entre "
                         f'comillas, verdadero, falso, fecha("2026-11-20"), hoy, ahora, listas [ ] o nombres de hechos')

    def accion_segura(self, texto):
        """Como _accion(), pero para órdenes que llegan de afuera. Solo suceso, crear,
        cambiar y eliminar. Devuelve (descripción, función) o lanza ErrorPacto."""
        t = texto.strip()
        nombre = r"[^\W\d_]\w*"
        if m := re.fullmatch(rf"crear\s+({nombre})\s+({nombre})\s*\((.*)\)", t, re.S):
            tipo, n, args = m.groups()
            if tipo not in self.tipos:
                raise ErrorPacto(f'no existe el tipo "{tipo}"')
            datos = {}
            for parte in _separar_comas(args) if args.strip() else []:
                mp = re.fullmatch(rf"\s*({nombre})\s*=(.*)", parte, re.S)
                if not mp:
                    raise ErrorPacto('en crear, cada dato se escribe dato=valor')
                datos[mp.group(1)] = self._valor_seguro(mp.group(2))
            return self.accion_crear(tipo, n, datos, t)
        if m := re.fullmatch(rf"cambiar\s+({nombre}\s*\..*)", t, re.S):
            return self.accion_cambiar_varios(self._partes_de_cambiar(m.group(1), self._valor_seguro), t)
        if m := re.fullmatch(rf"eliminar\s+({nombre})", t):
            return self.accion_eliminar(m.group(1), t)
        if m := re.fullmatch(rf"({nombre})\s*\((.*)\)", t, re.S):
            if m.group(1) not in self.sucesos:
                raise ErrorPacto(f'no existe el suceso "{m.group(1)}"')
            args = [self._valor_seguro(x) for x in _separar_comas(m.group(2))] if m.group(2).strip() else []
            return self.accion_suceso(m.group(1), args)
        raise ErrorPacto("se esperaba un suceso(...), crear, cambiar o eliminar")

    @staticmethod
    def a_json(v):
        """Un valor de Pacto en JSON. Un hecho se manda como {"hecho": nombre}; una clave, tapada."""
        if isinstance(v, Secreto):
            return Secreto.TAPADO
        if isinstance(v, Objeto):
            return {"hecho": v._nombre}
        if isinstance(v, dt.datetime):
            return {"momento": v.isoformat()}
        if isinstance(v, dt.date):
            return {"fecha": v.isoformat()}
        if isinstance(v, dt.timedelta):
            return {"dias": v.days}
        if isinstance(v, (list, tuple)):
            return [Pacto.a_json(x) for x in v]
        if isinstance(v, dict):
            return {str(k): Pacto.a_json(x) for k, x in v.items()}
        if v is None or isinstance(v, (bool, int, float, str)):
            return v
        return str(v)

    def orden_web(self, texto, simular=False):
        """Ejecuta (o simula) una orden que llega de afuera y devuelve el resultado en JSON."""
        try:
            llamada, hacer = self.accion_segura(texto)
        except ErrorPacto as e:
            return {"estado": "error", "orden": texto, "simulacion": simular, "error": str(e), "cambios": []}
        actor = getattr(self, "actor", None)
        self._desde_web = True  # _no_ve: no se toca lo que quien la da no puede ver
        try:
            # al simular no se buscan propuestas: una página puede simular muchos botones seguidos
            with self._explicando_a(actor):  # el "por qué" y las propuestas, sin lo que no ve
                estado, detalle, lista = self.probar_accion(llamada, hacer, simular, proponer=not simular)
        finally:
            self._desde_web = False
        self._cambios_ultimos = self.cambios_json(lista)  # todos: el servidor los reparte según quién ve
        resultado = {"estado": {"ok": "aceptado", "roto": "rechazado", "error": "error"}[estado],
                     "orden": llamada, "simulacion": simular,
                     "cambios": self.cambios_para(self._cambios_ultimos, actor)}
        if self.reglas_de_aviso:
            resultado["avisos"] = [a for a in self._avisos_ultimos if self.puede_recibir(a, actor)]
        if estado == "roto":
            regla, en = detalle
            resultado["acuerdo"] = {"nombre": regla.acuerdo, "mensaje": self._motivo(detalle), "hecho": en,
                                    "transicion": isinstance(regla, Transicion),
                                    "permiso": isinstance(regla, Permiso) and regla.usa_actor,
                                    "archivo": getattr(regla.linea, "archivo", None), "linea": int(regla.linea)}
            ocultos = self.datos_que_no_ve(actor) if any(x.accion[0] == "ver" for x in self.permisos) else set()
            resultado["por_que"] = [{"nivel": (len(l) - len(l.lstrip())) // 4,
                                     "texto": self._tapar(l, ocultos).strip()} for l in self._rechazo]
            if not simular:
                resultado["propuestas"] = self.propuestas_json()
        elif estado == "error":
            resultado["error"] = detalle
        return resultado

    def esquema(self, archivo=None, actor=None):
        """Lo que tiene el programa: tipos, hechos, sucesos y acuerdos (para armar pantallas)."""
        calculados = {}
        for der in self.derivados:
            calculados.setdefault(der.objetivo[0], []).append(der.objetivo[1])
        acuerdos = {}
        for r in self.restricciones:
            acuerdos.setdefault(r.acuerdo, {"nombre": r.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"condicion": r.texto, "mensaje": r.mensaje,
                 "archivo": getattr(r.linea, "archivo", None), "linea": int(r.linea)})
        for x in self.permisos:
            acuerdos.setdefault(x.acuerdo, {"nombre": x.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"permiso" if x.usa_actor else "condicion_de": x.texto_accion(), "condicion": x.condicion,
                 "mensaje": x.mensaje, "archivo": getattr(x.linea, "archivo", None), "linea": int(x.linea)})
        for x in self.consecuencias:
            acuerdos.setdefault(x.acuerdo, {"nombre": x.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"consecuencia": f"{x.tipo}.{x.dato}",
                 "a": self.a_json(x.valor) if x.expresion is None else {"expresion": x.expresion},
                 "cuando": f"{x.ref or x.tipo}.{x.ref_dato}", "mismo_hecho": x.ref is None,
                 "pasa_a": self.a_json(x.disparo), "solo_si": x.condicion, "condicion": x.texto(),
                 "archivo": getattr(x.linea, "archivo", None), "linea": int(x.linea)})
        for x in self.al_llegar:
            acuerdos.setdefault(x.acuerdo, {"nombre": x.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"al_llegar": f"{x.tipo}.{x.dato}",
                 "a": self.a_json(x.valor) if x.expresion is None else {"expresion": x.expresion},
                 "llega": x.momento, "solo_si": x.condicion, "condicion": x.texto(),
                 "archivo": getattr(x.linea, "archivo", None), "linea": int(x.linea)})
        for a in self.reglas_de_aviso:
            acuerdos.setdefault(a.acuerdo, {"nombre": a.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"aviso": a.tipo, "cuando": a.disparo[1] if a.disparo[0] == "pasa" else None,
                 "pasa_a": self.a_json(a.disparo[2]) if a.disparo[0] == "pasa" else None,
                 "se_crea": a.disparo[0] == "crea", "a": a.texto_destino(), "texto": a.texto,
                 "condicion": "avisar " + a.escrito,
                 "archivo": getattr(a.linea, "archivo", None), "linea": int(a.linea)})
        for (tipo, dato), (efecto, linea, acuerdo) in self._al_eliminar.items():
            acuerdos.setdefault(acuerdo, {"nombre": acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"al_eliminar": f"{tipo}.{dato}", "efecto": efecto,
                 "archivo": getattr(linea, "archivo", None), "linea": int(linea)})
        for x in self.transiciones:
            acuerdos.setdefault(x.acuerdo, {"nombre": x.acuerdo, "reglas": [], "calcula": []})["reglas"].append(
                {"transicion": f"{x.tipo}.{x.dato}", "de": self.a_json(x.desde), "a": self.a_json(x.hacia),
                 "condicion": x.condicion, "mensaje": x.mensaje,
                 "archivo": getattr(x.linea, "archivo", None), "linea": int(x.linea)})
        for der in self.derivados:
            acuerdos.setdefault(der.acuerdo, {"nombre": der.acuerdo, "reglas": [], "calcula": []})["calcula"].append(
                ".".join(der.objetivo))
        return {
            "programa": archivo,
            "version_de_pacto": VERSION,
            "tipos": {n: {"datos": [{"nombre": c, "obligatorio": c not in t["defectos"],
                                     "defecto": None if c in t["al_crear"] else self.a_json(t["defectos"].get(c)),
                                     **({"al_crear": t["al_crear"][c][0]} if c in t["al_crear"] else {}),
                                     # se puede escribir con "cambiar" (no la clave, ni lo que pone Pacto)
                                     "editable": c not in t["secretos"] and c not in t["al_crear"]
                                     and c not in calculados.get(n, []),
                                     **self._clase_de_dato(n, c),
                                     **self._estados_json(n, c)}
                                    for c in t["campos"]],
                          "calculados": calculados.get(n, [])} for n, t in self.tipos.items()},
            "hechos": {o._nombre: {"datos": self.hecho_para(o._nombre, actor)["datos"],
                                   "calculados": calculados.get(o._nombre, [])}
                       for o in self.hechos.values() if o._tipo is None and self.puede_ver(o, actor)},
            "sucesos": {n: {"datos": [{"nombre": p, "tipo": tp} for p, tp in zip(params, tipos)]}
                        for n, (_, params, tipos) in self.sucesos.items()},
            "acuerdos": list(acuerdos.values()),
            "funciones": [{"nombre": x.nombre, "datos": x.datos, "ayuda": x.ayuda, "archivo": x.archivo}
                          for x in self.extensiones.values()],
            "avisos": [{"aviso": texto, "archivo": getattr(linea, "archivo", None), "linea": int(linea)}
                       for linea, texto in self.avisos],
            "envios": {t: v for t, (v, _, _) in self.envios.items()},
            "codigo_de_entrada": {"minutos": self.codigo_minutos} if self.codigo_entrada else None,
        }

    def esquema_editor(self):
        """El esquema más dónde está escrito cada cosa (archivo y línea), para el editor de código."""
        def donde(linea):
            return {"archivo": getattr(linea, "archivo", None), "linea": int(linea)}
        e = self.esquema()
        e["definiciones"] = {nombre: {"clase": clase, **donde(linea)}
                             for (espacio, nombre), (clase, linea) in self._definidos.items()
                             if espacio == "nombre"}
        e["definiciones_acuerdos"] = {nombre: donde(linea)
                                      for (espacio, nombre), (_, linea) in self._definidos.items()
                                      if espacio == "acuerdo"}
        e["lineas_datos"] = {f"{t}.{d}": donde(linea) for (t, d), linea in self._lineas_datos.items()}
        e["lineas_datos"].update({f"{h}.{d}": {"archivo": o.get("archivo"), "linea": o["linea"]}
                                  for (h, d), o in self.origen.items()
                                  if o.get("tipo") == "inicial" and "linea" in o})
        e["calculos"] = [{"dato": ".".join(der.objetivo), "expresion": der.expresion,
                          "acuerdo": der.acuerdo, **donde(der.linea)} for der in self.derivados]
        return e

    def _estados_json(self, tipo, dato):
        """Si el dato tiene transiciones: sus estados y con cuáles puede empezar."""
        saltos = [x for x in self.transiciones if (x.tipo, x.dato) == (tipo, dato)]
        if not saltos:
            return {}
        estados = []
        for x in saltos:
            for v in (x.desde, x.hacia):
                if not any(_mismo_valor(v, e) for e in estados):
                    estados.append(v)
        return {"estados": [self.a_json(e) for e in estados],
                "empieza_en": [self.a_json(e) for e in self._estados_iniciales(tipo, dato)]}

    @staticmethod
    def _clase_de_valor(v):
        if isinstance(v, bool):
            return {"clase": "sino"}
        if _es_numero(v):
            return {"clase": "numero"}
        if isinstance(v, str):
            return {"clase": "texto"}
        if isinstance(v, Objeto):
            return {"clase": "hecho", "de_tipo": v._tipo}
        if isinstance(v, list):
            return {"clase": "lista"}
        if isinstance(v, dt.datetime):
            return {"clase": "momento"}
        if isinstance(v, dt.date):
            return {"clase": "fecha"}
        return {}

    def _clase_de_dato(self, tipo, dato):
        """Pista para una pantalla: qué clase de valor lleva un dato. Se deduce, en este orden:
        si el dato se llama como un tipo (reserva.socio), por su valor por defecto, o por los
        valores que ya tienen los hechos. Si no hay cómo saberlo, no se dice nada."""
        if dato in self.tipos[tipo]["secretos"]:
            return {"clase": "secreta"}
        if dato in self.tipos:
            return {"clase": "hecho", "de_tipo": dato}
        defectos = self.tipos[tipo]["defectos"]
        if dato in defectos and (clase := self._clase_de_valor(defectos[dato])):
            if not (clase["clase"] == "texto" and defectos[dato] == ""):  # "" suele ser "vacío"
                return clase
        for i in self.instancias(tipo):
            v = i._campos.get(dato)
            if v is not None and not (isinstance(v, str) and v == "") and (clase := self._clase_de_valor(v)):
                return clase
        return {}

    # ---------- quién ve qué ("siempre ver tipo[.dato] solo si ...") ----------
    def _cumple_reglas(self, clase, obj, actor, dato=None):
        """¿Cumple todas las reglas "ver"/"recibir" de ese hecho (o de ese dato)? Sin usuario
        (terminal, o servidor sin claves) solo cuentan las que no mencionan a "actor". Una regla
        que no se puede evaluar (ej. un viaje sin conductor) cuenta como no cumplida."""
        molde = obj._tipo or obj._nombre
        reglas = [x for x in self.permisos if x.accion[0] == clase and x.accion[1] == molde
                  and (clase == "recibir" or x.accion[2] == dato) and (actor or not x.usa_actor)]
        if not reglas:
            return None
        locales = {obj._tipo: obj} if obj._tipo else {}
        if actor:
            quien = self.hechos.get(actor)
            if quien is None:
                return False
            locales["actor"] = quien
        for x in reglas:
            try:
                if not self.evaluar(x.condicion, x.linea, locales):
                    return False
            except ErrorPacto:
                return False
        return True

    def puede_ver(self, obj, actor=None, dato=None):
        return self._cumple_reglas("ver", obj, actor, dato) is not False

    def _datos_ocultos(self, obj, actor):
        return {k for k in obj._campos
                if any(x.accion[0] == "ver" and x.accion[2] == k for x in self.permisos)
                and not self.puede_ver(obj, actor, k)}

    def lista_para(self, tipo, actor=None, buscar="", orden="", pagina=1, por_pagina=None, filtros=()):
        """Los hechos de un tipo que ese usuario ve, filtrados, buscados, ordenados y en páginas
        (para que la página no tenga que pedirlos todos). Devuelve (los de esta página, cuántos hay
        en total, los hechos a los que apuntan los de esta página: {nombre: como los ve}).
        "filtros": [(dato, valores, igual)]: el dato es (o no es) alguno de esos valores (un hecho se
        compara por su nombre, un número como número, sí/no como verdadero/falso).
        "buscar": cada palabra debe estar en algún dato que ve, o en el nombre del hecho, o en un dato
        que ve de un hecho al que apunta; sin tildes ni mayúsculas. "orden": un dato que ve, con "-"
        delante para ir de mayor a menor (los que no lo tienen van al final); "nuevos" (o "-nuevos")
        pone primero los creados al último."""
        hechos = [j for i in self.instancias(tipo) if (j := self.hecho_para(i._nombre, actor))]
        vistos = {}

        def visto(n):  # un hecho al que se apunta, como lo ve ese usuario (o None)
            if n not in vistos:
                vistos[n] = self.hecho_para(n, actor)
            return vistos[n]

        def nombre_de(n):  # el nombre que se ve de un hecho al que se apunta (si lo puede ver)
            valor = (visto(n) or {}).get("datos", {}).get("nombre")
            return valor if isinstance(valor, str) else n

        if filtros:
            datos_del_tipo = self._datos_que_se_ven(tipo)

            def como_texto(v):
                if isinstance(v, bool):
                    return "verdadero" if v else "falso"
                if isinstance(v, dict) and "hecho" in v:
                    return v["hecho"]
                return v

            def es(v, valores):
                v = como_texto(v)
                for x in valores:
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        try:
                            if float(x) == v:
                                return True
                        except ValueError:
                            pass
                    elif v == x:
                        return True
                return False
            for dato, valores, igual in filtros:
                if dato not in datos_del_tipo:
                    raise ErrorPacto(f'no se puede filtrar por "{dato}": {tipo} no tiene ese dato')
                hechos = [j for j in hechos if dato in j["datos"] and es(j["datos"][dato], valores) == igual]

        def textos(v, hondo=True):
            if isinstance(v, dict):
                if "hecho" in v:
                    if not hondo:
                        return [v["hecho"]]
                    otro = visto(v["hecho"])  # sus datos (sin seguir más allá)
                    return [v["hecho"], *(t for x in (otro or {}).get("datos", {}).values() for t in textos(x, False))]
                if "fecha" in v or "momento" in v:
                    iso = v.get("fecha") or v.get("momento")
                    return [iso, formato(_a_fecha(iso))]
                return [str(x) for x in v.values()]
            if isinstance(v, list):
                return [t for x in v for t in textos(x, hondo)]
            if isinstance(v, bool):
                return []
            return [str(v)]
        if buscar and (palabras := _normal(buscar).split()):
            def coincide(j):
                todo = [_normal(t) for t in [j["nombre"], *(t for v in j["datos"].values() for t in textos(v))]]
                return all(any(pal in t for t in todo) for pal in palabras)
            hechos = [j for j in hechos if coincide(j)]
        if orden.lstrip("-+") == "nuevos" and "nuevos" not in self._datos_que_se_ven(tipo):
            hechos.reverse()
        elif orden:
            dato = orden.lstrip("-+")
            datos = self._datos_que_se_ven(tipo)
            if dato not in datos:
                cerca = difflib.get_close_matches(dato, sorted(datos), n=1, cutoff=0.6)
                pista = f' ¿Quisiste decir "{cerca[0]}"?' if cerca else ""
                raise ErrorPacto(f'no se puede ordenar por "{dato}": {tipo} no tiene ese dato.{pista}')
            con = [j for j in hechos if dato in j["datos"] and j["datos"][dato] not in (None, "")]
            sin = [j for j in hechos if not (dato in j["datos"] and j["datos"][dato] not in (None, ""))]
            con.sort(key=lambda j: _clave_de_orden(j["datos"][dato], nombre_de), reverse=orden.startswith("-"))
            hechos = con + sin
        total = len(hechos)
        if por_pagina:
            inicio = (max(pagina, 1) - 1) * por_pagina
            hechos = hechos[inicio:inicio + por_pagina]
        apuntados = {}
        for j in hechos:
            for v in j["datos"].values():
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, dict) and "hecho" in x and x["hecho"] not in apuntados and visto(x["hecho"]):
                        apuntados[x["hecho"]] = visto(x["hecho"])
        return hechos, total, apuntados

    def _datos_que_se_ven(self, tipo):
        """Los datos de un tipo por los que se puede filtrar u ordenar (sin la clave)."""
        datos = set(self.tipos[tipo]["permitidos"]) | {d.objetivo[1] for d in self.derivados if d.objetivo[0] == tipo}
        return datos - set(self.tipos[tipo]["secretos"])

    def hecho_para(self, nombre, actor=None):
        """El hecho en JSON tal como lo puede ver ese usuario (sin los datos que no ve), o None."""
        o = self.hechos.get(nombre)
        if o is None or not self.puede_ver(o, actor):
            return None
        ocultos = self._datos_ocultos(o, actor)
        return {"nombre": o._nombre, "tipo": o._tipo,
                "datos": self.a_json({k: v for k, v in o._campos.items() if k not in ocultos})}

    def _se_cumple_para_botones(self, condicion, linea, locales, actor, faltan=()):
        """¿Se cumple esta condición ahora? Si depende de algo que solo trae la orden (faltan) o
        no se puede evaluar, se da por cumplida: se sabrá al ejecutar."""
        quien = self.hechos.get(actor) if actor else None
        codigo = self._codigo(condicion)
        if codigo is None or set(faltan) & _nombres_usados(codigo):
            return True  # depende de otro dato de la orden: se sabrá al ejecutarla
        if quien is None and re.search(r"\bactor\b", re.sub(_TEXTO, '""', condicion)):
            return True  # sin usuario no se revisa lo que pide de "actor" (igual que al ejecutar)
        try:
            return bool(self.evaluar(condicion, linea, {**locales, **({"actor": quien} if quien else {})}))
        except ErrorPacto:
            return True  # no se puede saber ahora: que decida la orden

    def _deja_para_botones(self, accion, locales, actor, faltan=()):
        if actor and self._sin_regla(accion):
            return False  # sin una regla que lo permita, nadie que entró puede (_sin_regla)
        return all(self._se_cumple_para_botones(x.condicion, x.linea, locales, actor, faltan)
                   for x in self.permisos if x.aplica(accion))

    def puede_crear(self, tipo, actor=None):
        """¿Ese usuario puede crear un hecho del tipo? Los permisos de "crear tipo" que no
        dependen de los datos del hecho nuevo (ej. actor.rol == "admin"); los que sí, al crear."""
        return self._deja_para_botones(("crear", tipo), {}, actor, [tipo])

    def que_puede(self, o, actor=None, usos=None):
        """Lo que ese usuario puede hacer ahora con el hecho o, para mostrar solo los botones que
        sirven: "eliminar", los sucesos que lo reciben como dato de su tipo y "cambiar.<dato>" por
        cada dato que puede cambiar a mano. Lo deciden las reglas, sin ejecutar nada: los permisos
        y condiciones de acción que se pueden evaluar con este hecho, y si el suceso pondría un
        estado al que no se puede pasar desde el actual.
        Es una guía: la orden se revisa entera al ejecutarla (un acuerdo todavía puede rechazarla).
        "usos": un diccionario que comparten varias llamadas seguidas (una página): guarda
        mapa_de_usos() la primera vez que hace falta, así los hechos se recorren una sola vez."""
        def se_cumple(condicion, linea, locales, faltan=()):
            return self._se_cumple_para_botones(condicion, linea, locales, actor, faltan)

        def deja(accion, locales, faltan=()):
            return self._deja_para_botones(accion, locales, actor, faltan)

        def salto_posible(suceso, param):
            for p_, dato, valor in self._saltos.get(suceso, ()):
                antes = o._campos.get(dato)
                if p_ != param or antes == valor:
                    continue  # el mismo estado no es un salto: Pacto lo acepta
                saltos = [x for x in self.transiciones if (x.tipo, x.dato, x.desde, x.hacia) == (o._tipo, dato, antes, valor)]
                if not any(x.condicion is None or se_cumple(x.condicion, x.linea, {x.tipo: o}) for x in saltos):
                    return False
            return True

        puede = []
        if deja(("eliminar", o._tipo), {o._tipo: o}) \
                and self._se_puede_eliminar(o, self._usos_de(usos)):
            puede.append("eliminar")
        for nombre, (_, params, tipos) in self.sucesos.items():
            for param, tipo in zip(params, tipos):
                if tipo == o._tipo and deja(("suceso", nombre), {param: o}, [q for q in params if q != param]) \
                        and salto_posible(nombre, param):
                    puede.append(nombre)
                    break
        # Los datos que se pueden cambiar a mano (los mismos que el esquema marca "editable")
        molde = self.tipos.get(o._tipo)
        if molde is not None:
            for dato in molde["campos"]:
                if dato in molde["secretos"] or dato in molde["al_crear"] or self._es_derivado(o._nombre, dato):
                    continue
                if actor and not self.puede_ver(o, actor, dato):
                    continue  # lo que no ve, tampoco lo cambia
                if deja(("cambiar", o._tipo, dato), {o._tipo: o}):
                    puede.append(f"cambiar.{dato}")
        return puede

    def cambios_para(self, cambios, actor=None):
        """De una lista de cambios_json, solo lo que ese usuario puede ver."""
        if not any(x.accion[0] == "ver" for x in self.permisos):
            return cambios
        salida, vistos = [], {}
        for c in cambios:
            o = self.hechos.get(c["hecho"])
            if o is None:  # ya no existe (eliminado): solo su nombre
                if c["cambio"] == "eliminado":
                    salida.append(c)
                continue
            if c["hecho"] not in vistos:
                vistos[c["hecho"]] = self._datos_ocultos(o, actor) if self.puede_ver(o, actor) else None
            ocultos = vistos[c["hecho"]]
            if ocultos is not None and c.get("dato") not in ocultos:
                salida.append(c)
        return salida

    def puede_recibir(self, aviso, actor=None):
        """¿Le llega este aviso a ese usuario? Si es para él, si es para algo que apunta a él
        (conductor.usuario), o si cumple "siempre recibir avisos de <tipo> solo si ..."."""
        if not actor:
            return True  # sin usuarios (servidor sin claves), todo para todos
        para, quien = self.hechos.get(aviso.get("para") or ""), self.hechos.get(actor)
        if para is None or quien is None:
            return False
        if para is quien or any(v is quien for v in para._campos.values()):
            return True
        return bool(self._cumple_reglas("recibir", para, actor))

    def hecho_json(self, nombre):
        o = self.hechos.get(nombre)
        if o is None:
            raise ErrorPacto(f'no existe "{nombre}"')
        return {"nombre": o._nombre, "tipo": o._tipo, "datos": self.a_json(o._campos)}

    def datos_que_no_ve(self, actor):
        """Los nombres de dato que ese usuario no puede ver en algún hecho (reglas "ver tipo.dato").
        Sirve para tapar sus valores en textos (órdenes, explicaciones de "por qué")."""
        nombres = set()
        for x in self.permisos:
            if x.accion[0] != "ver" or not x.accion[2] or x.accion[2] in nombres:
                continue
            molde = x.accion[1]
            objetos = self.instancias(molde) if molde in self.tipos else [self.hechos[molde]]
            if any(not self.puede_ver(o, actor, x.accion[2]) for o in objetos):
                nombres.add(x.accion[2])
        return nombres

    @contextlib.contextmanager
    def _explicando_a(self, actor):
        """Mientras dura, las explicaciones (por qué, por qué se rechazó, propuestas) son para ese
        usuario de la API: los valores que una regla "ver" le oculta salen como ••••. La terminal
        no lo usa (es el dueño)."""
        previo = getattr(self, "_explicando_para", None)
        hay_ver = any(x.accion[0] == "ver" for x in self.permisos)
        self._explicando_para = (actor,) if hay_ver else None
        try:
            yield
        finally:
            self._explicando_para = previo

    def _oculto(self, h, c=None):
        """¿Quien recibe la explicación no ve h (o h.c)? Si es así, lo anota en _tapado."""
        para = getattr(self, "_explicando_para", None)
        obj = self.hechos.get(h)
        if para is None or obj is None:
            return False
        if self.puede_ver(obj, para[0]) and (c is None or self.puede_ver(obj, para[0], c)):
            return False
        self._tapado = True
        return True

    def por_que_json(self, nombre, dato, actor=None):
        if nombre not in self.hechos:
            raise ErrorPacto(f'no existe "{nombre}"')
        with self._explicando_a(actor):
            lineas = self._explicar(nombre, dato, 0, set())
        # Una explicación cita órdenes y otros datos: lo que ese usuario no ve se tapa (costo=••••)
        ocultos = self.datos_que_no_ve(actor) if any(x.accion[0] == "ver" for x in self.permisos) else set()
        if ocultos:
            lineas = [self._tapar(l, ocultos) for l in lineas]
        return {"hecho": nombre, "dato": dato, "valor": self.a_json(self.hechos[nombre]._campos[dato]),
                "explicacion": [{"nivel": (len(l) - len(l.lstrip())) // 4, "texto": l.strip()} for l in lineas]}

    # ---------- claves y sesiones ----------
    def hay_claves(self):
        """¿Algún tipo tiene un dato secreto? Entonces el servidor pide entrar."""
        return any(t["secretos"] for t in self.tipos.values())

    def _dato_clave(self, nombre):
        o = self.hechos.get(nombre)
        if o is None or not o._secretos:
            return None, None
        dato = next(c for c in self.tipos[o._tipo]["campos"] if c in o._secretos)
        return o, dato

    def huella_de(self, nombre):
        o, dato = self._dato_clave(nombre)
        valor = o._campos.get(dato) if o is not None else None
        return valor.huella if isinstance(valor, Secreto) else None

    # Pases y avisos guardados en la memoria, para que reiniciar el servidor no saque a nadie ni
    # pierda avisos. Se guarda la llave del pase (su sha256), nunca el pase: quien lea la base no
    # puede usarlos.
    @staticmethod
    def llave_de_pase(pase):
        return hashlib.sha256(pase.encode("utf-8")).hexdigest()

    def _en_memoria(self, pasos, leer=None):
        """Escribe (una transacción con los (sql, valores) de "pasos") o lee (todas las filas de
        "leer") en las tablas de pases y avisos. Sin memoria, o si la base falla, todo vive solo en
        memoria, como antes: no se impide entrar ni avisar por eso."""
        if not self.memoria:
            return []
        try:
            con = self._conexion()
            if leer:
                return [tuple(f) for f in con.execute(*leer).fetchall()]
            with con:
                for sql, valores in pasos:
                    con.execute(sql, valores)
        except ERRORES_BD:
            pass
        return []

    def guardar_pase(self, llave, usuario, huella, vence):
        self._en_memoria([("INSERT INTO _pacto_pases VALUES (?, ?, ?, ?)", (llave, usuario, huella, vence))])

    def borrar_pase(self, llave):
        self._en_memoria([("DELETE FROM _pacto_pases WHERE llave = ?", (llave,)),
                          ("DELETE FROM _pacto_avisos WHERE llave = ?", (llave,))])

    def borrar_pases_vencidos(self, ahora):
        self._en_memoria([("DELETE FROM _pacto_pases WHERE vence < ?", (ahora,)),
                          ("DELETE FROM _pacto_avisos WHERE llave NOT IN (SELECT llave FROM _pacto_pases)", ())])

    def pases_guardados(self, ahora):
        """[(llave, usuario, huella de su clave al entrar, vence)] de los pases que aún valen."""
        return self._en_memoria(None, ("SELECT llave, usuario, huella, vence FROM _pacto_pases WHERE vence >= ?", (ahora,)))

    def guardar_avisos(self, filas, desde):
        """Guarda los avisos repartidos [(llave, n°, aviso)] y borra los que ya no caben en el
        buzón de su pase ("desde": llave -> n° del aviso más viejo que se conserva)."""
        self._en_memoria([("INSERT INTO _pacto_avisos VALUES (?, ?, ?)", (llave, n, json.dumps(a, ensure_ascii=False)))
                          for llave, n, a in filas] +
                         [("DELETE FROM _pacto_avisos WHERE llave = ? AND n < ?", (llave, n)) for llave, n in desde.items()])

    def avisos_guardados(self):
        """[(llave, n°, aviso)], del más viejo al más nuevo."""
        return [(llave, n, json.loads(a)) for llave, n, a in
                self._en_memoria(None, ("SELECT llave, n, datos FROM _pacto_avisos ORDER BY llave, n", ()))]

    def datos_para_entrar(self):
        """Los (tipo, dato) con los que se puede entrar además del nombre: datos "es único"
        (sin "cuando", no secretos) de un tipo que tiene clave."""
        datos = []
        for r in self.restricciones:
            if not r.unico or len(r.unico[1]) != 1 or r.unico_cuando:
                continue
            tipo, (dato,) = r.unico
            secretos = self.tipos.get(tipo, {}).get("secretos")
            if secretos and dato not in secretos and (tipo, dato) not in datos:
                datos.append((tipo, dato))
        return datos

    def quien_entra(self, texto):
        """El hecho con el que entra quien escribe "texto": su nombre, o el valor de un dato
        declarado "es único" (sin "cuando") en un tipo con clave, como el correo. Ese acuerdo
        es lo que garantiza que el valor señala a una sola persona. None si no hay nadie."""
        if not isinstance(texto, str) or not texto.strip():
            return None
        if self._dato_clave(texto)[0] is not None:
            return texto
        buscado, hallados = self._valor_unico(texto), set()
        for tipo, dato in self.datos_para_entrar():
            for i in self.instancias(tipo):
                v = i._campos.get(dato)
                if isinstance(v, str) and self._valor_unico(v) == buscado:
                    hallados.add(i._nombre)
        return hallados.pop() if len(hallados) == 1 else None

    def regla_que_impide_entrar(self, nombre):
        """La regla "siempre entrar solo si ..." que ese usuario no cumple, o None si puede
        entrar. Se revisa al entrar y en cada pedido de quien ya entró. Una condición que no
        se puede evaluar cuenta como no cumplida (igual que "ver")."""
        o = self.hechos.get(nombre)
        if o is None:
            return None
        for x in self.permisos:
            if x.accion[0] == "entrar" and o._tipo in x.tipos_entrar:
                try:
                    if not self.evaluar(x.condicion, x.linea, {o._tipo: o, "actor": o}):
                        return x
                except ErrorPacto:
                    return x
        return None

    def pide_codigo(self, nombre):
        """Si ese usuario, con la clave buena, todavía necesita el código de entrada
        ("entrar pide código cuando ..."). Una condición que no se puede evaluar pide el código."""
        o = self.hechos.get(nombre)
        if not self.codigo_entrada or o is None:
            return False
        condicion, linea, _ = self.codigo_entrada
        if condicion is None:
            return True
        try:
            return bool(self.evaluar(condicion, linea, {o._tipo: o, "actor": o}))
        except ErrorPacto:
            return True

    def enviar_codigo_de_entrada(self, nombre, codigo, vence):
        """Pone el código en la bandeja de salida, hacia "enviar códigos de entrada a VARIABLE".
        Solo en este proceso: el código nunca se guarda en la base, y si no sale antes de vencer
        se descarta (el enviador del servidor)."""
        ident = uuid.uuid4().hex
        self._n_salida = max(getattr(self, "_n_salida", 0) + 1, time.time_ns() // 1000)
        momento = dt.datetime.fromtimestamp(vence).isoformat(timespec="seconds")
        cuerpo = json.dumps({"id": ident, "codigo_de_entrada": {"codigo": codigo, "minutos": self.codigo_minutos,
                                                                  "vence": momento},
                             "para": self.hecho_json(nombre)}, ensure_ascii=False, default=str)
        self._salidas.append({"id": ident, "orden": self._n_salida, "variable": self.codigo_envio[0],
                              "cuerpo": cuerpo, "intentos": 0, "proximo": time.time(), "estado": "pendiente",
                              "error": None, "creado": _ahora(), "vence": vence})

    def no_puede_entrar(self, nombre):
        """El mensaje de por qué ese usuario no puede entrar, o None."""
        x = self.regla_que_impide_entrar(nombre)
        if x is None:
            return None
        return f'{x.mensaje or "no se cumple " + x.condicion} (acuerdo "{x.acuerdo}", línea {x.linea})'

    def comprobar_clave(self, nombre, clave):
        """¿Es la clave de ese usuario? Tarda lo mismo aunque el usuario no exista."""
        o, dato = self._dato_clave(nombre)
        guardada = o._campos.get(dato) if o is not None else None
        if not isinstance(guardada, Secreto) or not isinstance(clave, str):
            _HUELLA_FALSA.coincide(clave if isinstance(clave, str) else "")
            return False
        return guardada.coincide(clave)

    def hay_usuarios_con_clave(self):
        return any(isinstance(o._campos.get(c), Secreto) for o in self.hechos.values() for c in o._secretos)

    def _quienes_usan(self, obj):
        """Los (hecho, dato) que apuntan a obj, sin contar los datos calculados (se recalculan)."""
        calculados = {d.objetivo for d in self.derivados}
        usan = []
        for otro in self.hechos.values():
            if otro is obj:
                continue
            molde = otro._tipo or otro._nombre
            for dato, v in otro._campos.items():
                if (molde, dato) in calculados:
                    continue
                if v is obj or (isinstance(v, list) and any(x is obj for x in v)):
                    usan.append((otro, dato))
        return sorted(usan, key=lambda par: par[0]._orden)

    def mapa_de_usos(self):
        """Quién apunta a quién: {id(hecho): [(otro, dato), ...]}, sin los datos calculados, como
        _quienes_usan pero de una sola pasada por todos los hechos. Para que_puede: una página de
        botones recorre los hechos una vez, no una vez por cada fila. Vale mientras nada cambie."""
        calculados = {d.objetivo for d in self.derivados}
        usos = {}
        for otro in self.hechos.values():
            molde = otro._tipo or otro._nombre
            for dato, v in otro._campos.items():
                if (molde, dato) in calculados:
                    continue
                if isinstance(v, Objeto):
                    usos.setdefault(id(v), []).append((otro, dato))
                elif isinstance(v, list):
                    for x in {id(x): x for x in v if isinstance(x, Objeto)}.values():
                        usos.setdefault(id(x), []).append((otro, dato))
        return usos

    def _usos_de(self, cache):
        """mapa_de_usos(), guardado en cache (un diccionario) si quien pregunta lo comparte."""
        if cache is None:
            return self.mapa_de_usos()
        if "mapa" not in cache:
            cache["mapa"] = self.mapa_de_usos()
        return cache["mapa"]

    def _se_puede_eliminar(self, obj, usos, vistos=None):
        """¿Eliminar obj pasaría la integridad? Lo mismo que revisa _eliminar_con_relaciones,
        sin cambiar nada: cada hecho que lo usa debe tener "se elimina con" (y poder eliminarse
        también) o "se vacía al eliminar". Para que_puede: así no se ofrece un Eliminar que falla."""
        vistos = set() if vistos is None else vistos
        if obj._nombre in vistos:
            return True
        vistos.add(obj._nombre)
        for otro, dato in usos.get(id(obj), ()):
            if otro is obj or otro._nombre in vistos:
                continue
            regla = self._al_eliminar.get((otro._tipo or otro._nombre, dato))
            if regla is None:
                return False
            if regla[0] == "se elimina" and (otro._tipo is None or not self._se_puede_eliminar(otro, usos, vistos)):
                return False
        return True

    def _eliminar_con_relaciones(self, nombre, vistos):
        """Elimina un hecho. Lo que apunta a él sigue lo declarado en los acuerdos ("se elimina
        con", "se vacía al eliminar"); si nada lo declara, no se deja eliminar."""
        if nombre in vistos or nombre not in self.hechos:
            return
        vistos.add(nombre)
        obj = self.hechos[nombre]
        usan = [(otro, dato) for otro, dato in self._quienes_usan(obj) if otro._nombre not in vistos]
        sin_regla = [(otro, dato) for otro, dato in usan if (otro._tipo or otro._nombre, dato) not in self._al_eliminar]
        if sin_regla:
            otro, dato = sin_regla[0]
            molde = otro._tipo or otro._nombre
            nombres = [o._nombre for o, d in sin_regla if (o._tipo or o._nombre, d) == (molde, dato)]
            lista = ", ".join(nombres[:5]) + (f" y {len(nombres) - 5} más" if len(nombres) > 5 else "")
            raise ErrorPacto(
                f"no se puede eliminar {nombre}: lo usa{'n' if len(nombres) > 1 else ''} {lista} ({molde}.{dato}). "
                f'Si debe poder eliminarse, decláralo en un acuerdo: "{molde}.{dato} se elimina con su '
                f'{obj._tipo}" o "{molde}.{dato} se vacía al eliminar"')
        for otro, dato in usan:
            efecto = self._al_eliminar[(otro._tipo or otro._nombre, dato)][0]
            if efecto == "se elimina":
                if otro._tipo is None:
                    raise ErrorPacto(f'"{otro._nombre}" es un hecho fijo: no se puede eliminar con {nombre}')
                self._eliminar_con_relaciones(otro._nombre, vistos)
            else:  # se vacía
                v = otro._campos[dato]
                self._tocar(otro, dato)
                otro._campos[dato] = [x for x in v if x is not obj] if isinstance(v, list) else ""
        self._quitar_hecho(nombre)

    def _crear_en_suceso(self, tipo, /, **datos):
        """"crear linea(venta=v, ...)" dentro de un suceso. El hecho nuevo se llama como su tipo
        y un número (linea1, linea2...). Queda en el diario: si la orden falla, se deshace.
        El "/" deja que el hecho tenga un dato llamado "tipo" (o "self") sin chocar con estos."""
        molde = self.tipos[tipo]
        for k in datos:
            if k not in molde["campos"]:
                raise ErrorPacto(f'un {tipo} no tiene el dato "{k}"')
            if k in molde["secretos"]:
                raise ErrorPacto(f'"{k}" es secreta: no se puede poner desde un suceso')
        faltan = [c for c in molde["campos"]
                  if c not in datos and c not in molde["defectos"] and c not in molde["secretos"]]
        if faltan:
            raise ErrorPacto(f"para crear un {tipo} falta: {', '.join(faltan)}")
        obj = Objeto(self._nombre_nuevo(tipo), tipo, molde["permitidos"], molde["secretos"])
        for c in molde["campos"]:
            if c in datos or c in molde["defectos"]:
                obj._campos[c] = copy.deepcopy(datos[c]) if c in datos else self._defecto(tipo, c)
        self._poner_hecho(obj)
        return obj

    def _nombre_nuevo(self, tipo):
        siguiente = self._contadores.get(tipo)
        if siguiente is None:  # la primera vez: después del número más alto que ya exista
            numeros = [int(m.group(1)) for n in self._por_tipo.get(tipo, {})
                       if (m := re.fullmatch(rf"{tipo}(\d+)", n))]
            siguiente = max(numeros, default=0) + 1
        while f"{tipo}{siguiente}" in self.hechos or f"{tipo}{siguiente}" in self.entorno:
            siguiente += 1
        anterior = self._contadores.get(tipo, _FALTA)
        self._contadores[tipo] = siguiente + 1
        contadores = self._contadores
        self._anotar(lambda: self._poner_en(contadores, tipo, anterior))  # si se deshace, el número vuelve
        return f"{tipo}{siguiente}"

    def accion_poner_clave(self, nombre, clave):
        o, dato = self._dato_clave(nombre)
        if o is None:
            raise ErrorPacto(f'"{nombre}" no existe o su tipo no tiene un dato secreto')
        return self.accion_cambiar(nombre, dato, Secreto.de_clave(clave), f"poner clave {nombre}")

    # ---------- las órdenes como acciones ----------
    @staticmethod
    def _texto_llamada(nombre, args):
        return f"{nombre}({', '.join(formato(a) for a in args)})"

    def accion_suceso(self, nombre, args):
        funcion, params, tipos = self.sucesos[nombre]

        def revisar_datos():
            if len(args) != len(params):
                raise ErrorPacto(f"este suceso necesita {len(params)} dato(s): {', '.join(params) or 'ninguno'}")
            for p, t, a in zip(params, tipos, args):
                if t in self.tipos and not (isinstance(a, Objeto) and a._tipo == t):
                    raise ErrorPacto(f'"{p}" debe ser un {t}, y {formato(a)} no lo es')
                if t == "numero" and not _es_numero(a):
                    raise ErrorPacto(f'"{p}" debe ser un número')
                if t == "texto" and not isinstance(a, str):
                    raise ErrorPacto(f'"{p}" debe ser un texto')
                if t == "fecha" and not (isinstance(a, dt.date) and not isinstance(a, dt.datetime)):
                    raise ErrorPacto(f'"{p}" debe ser una fecha, como fecha("2026-12-01") u hoy')
                if t == "momento" and not isinstance(a, dt.datetime):
                    raise ErrorPacto(f'"{p}" debe ser una fecha con hora, como fecha("2026-12-01T09:30") o ahora')
                if t not in self.tipos and t not in ("numero", "texto", "hecho", "fecha", "momento"):
                    raise ErrorPacto(f'no existe el tipo "{t}"')

        def hacer():
            revisar_datos()
            funcion(*args)

        def datos_de_la_orden():  # los permisos se revisan antes: primero, que los datos sean del tipo correcto
            revisar_datos()
            return dict(zip(params, args))
        hacer.permiso = (("suceso", nombre), datos_de_la_orden)
        hacer.suceso = (nombre, list(args))  # si se rechaza, para buscar propuestas
        return self._texto_llamada(nombre, args), hacer

    @staticmethod
    def _tapar(texto, secretos):
        """Tapa los valores de los datos secretos en el texto de una orden (queda en "por qué")."""
        for s in secretos:
            texto = re.sub(rf'\b{s}\s*=\s*({_TEXTO}|[^,)]*)', f"{s}={Secreto.TAPADO}", texto)
        return texto

    def accion_crear(self, tipo, nombre, datos, texto):
        secretos = self.tipos[tipo]["secretos"] if tipo in self.tipos else frozenset()
        texto = self._tapar(texto, secretos)
        datos = {k: (v if isinstance(v, Secreto) else Secreto.de_clave(v)) if k in secretos else v
                 for k, v in datos.items()}

        def hacer():
            self._nombre_libre(nombre)
            if nombre in self.hechos:
                raise ErrorPacto(f'ya existe algo llamado "{nombre}"')
            t = self.tipos[tipo]
            for k in datos:
                if k not in t["campos"]:
                    raise ErrorPacto(f'un {tipo} no tiene el dato "{k}"')
                self._revisar_valor(tipo, nombre, k, datos[k])
            faltan = [c for c in t["campos"] if c not in datos and c not in t["defectos"] and c not in t["secretos"]]
            if faltan:
                raise ErrorPacto(f"falta: {', '.join(faltan)}")
            obj = Objeto(nombre, tipo, t["permitidos"], t["secretos"])
            for c in t["campos"]:
                if c in datos or c in t["defectos"]:  # una clave que no se dio queda sin poner
                    obj._campos[c] = copy.deepcopy(datos[c]) if c in datos else self._defecto(tipo, c)
            self._poner_hecho(obj)

        def propuesto():
            """El hecho como quedaría (sin crearlo), para revisar los permisos."""
            molde = self.tipos.get(tipo)
            if molde is None:
                return {}
            for k, v in datos.items():  # antes que los permisos: si no, fallarían al compararlo
                if k in molde["campos"]:
                    self._revisar_valor(tipo, nombre, k, v)
            obj = Objeto(nombre, tipo, molde["permitidos"], molde["secretos"])
            for c in molde["campos"]:
                if c in datos or c in molde["defectos"]:
                    obj._campos[c] = copy.deepcopy(datos[c]) if c in datos else self._defecto(tipo, c)
            return {tipo: obj}
        hacer.permiso = (("crear", tipo), propuesto)
        return texto, hacer

    def accion_cambiar(self, nombre, campo, valor, texto):
        return self.accion_cambiar_varios([(nombre, campo, valor)], texto)

    def accion_cambiar_varios(self, partes, texto):
        """cambiar a.x = 1, a.y = 2: todos los datos cambian en la misma orden, y los acuerdos se
        revisan al final, con todo ya cambiado. Si uno no se puede, no cambia ninguno.
        partes: [(hecho, dato, valor), ...]."""
        vistos, listas, tapar = set(), [], []
        for nombre, campo, valor in partes:
            if (nombre, campo) in vistos:
                raise ErrorPacto(f'"{nombre}.{campo}" está dos veces en la misma orden')
            vistos.add((nombre, campo))
            obj = self.hechos.get(nombre)
            secreto = obj is not None and campo in obj._secretos
            if secreto and not isinstance(valor, Secreto):
                valor = Secreto.de_clave(valor)
            tapar.append(secreto)
            listas.append((nombre, campo, valor))
        if any(tapar):
            if len(partes) == 1:
                texto = re.sub(r"=.*", f"= {Secreto.TAPADO}", texto, count=1, flags=re.S)
            else:
                trozos = _separar_comas(re.sub(r"^\s*cambiar\s+", "", texto))
                texto = "cambiar " + ", ".join(
                    re.sub(r"=.*", f"= {Secreto.TAPADO}", t, count=1, flags=re.S).strip() if s else t.strip()
                    for t, s in zip(trozos, tapar))

        def hacer():
            for nombre, campo, valor in listas:
                obj = self.hechos.get(nombre)
                if obj is None:
                    raise ErrorPacto(f'no existe "{nombre}"')
                if self._es_derivado(nombre, campo):
                    raise ErrorPacto(f'"{nombre}.{campo}" lo calcula un acuerdo; no se puede cambiar a mano')
                if obj._tipo is None and campo not in obj._campos:
                    raise ErrorPacto(f'"{nombre}" no tiene el dato "{campo}"')
                if obj._tipo:
                    self._revisar_valor(obj._tipo, nombre, campo, valor)
                setattr(obj, campo, valor)
        # Cada dato revisa su propio permiso ("cambiar zona.tarifa"); deben cumplirse todos
        permisos = []
        for nombre, campo, _ in listas:
            obj = self.hechos.get(nombre)
            if obj is not None:
                molde = obj._tipo or nombre
                permisos.append((("cambiar", molde, campo), lambda o=obj, m=molde: {m: o}))
        if permisos:
            hacer.permiso, hacer.permisos = permisos[0], permisos
        return texto, hacer

    def _partes_de_cambiar(self, resto, valor):
        """"a.x = 1, b.y = 2" → [(hecho, dato, valor), ...], con valor() para leer cada valor."""
        partes = []
        for trozo in _separar_comas(resto):
            m = re.fullmatch(r"\s*([^\W\d_]\w*)\.([^\W\d_]\w*)\s*=(.*)", trozo, re.S)
            if not m or not m.group(3).strip():
                raise ErrorPacto(f'en cambiar, cada dato se escribe hecho.dato = valor, separados por comas '
                                 f'(no entiendo «{trozo.strip()}»)')
            partes.append((m.group(1), m.group(2), valor(m.group(3))))
        return partes

    def accion_eliminar(self, nombre, texto):
        def hacer():
            obj = self.hechos.get(nombre)
            if obj is None:
                raise ErrorPacto(f'no existe "{nombre}"')
            if obj._tipo is None:
                raise ErrorPacto('solo se pueden eliminar hechos creados con "crear"')
            self._eliminar_con_relaciones(nombre, set())
        obj = self.hechos.get(nombre)
        if obj is not None and obj._tipo:
            hacer.permiso = (("eliminar", obj._tipo), lambda: {obj._tipo: obj})
        return texto, hacer

    def _accion(self, texto):
        """Convierte el texto de una orden en (descripción, función). None si no es una acción."""
        t = texto.strip()
        if m := re.fullmatch(r"crear\s+(\w+)\s+(\w+)\s*\((.*)\)", t):
            tipo, nombre, args = m.groups()
            if tipo not in self.tipos:
                raise ErrorPacto(f'no existe el tipo "{tipo}"')
            datos = self.evaluar(f"__kw({args})", None) if args.strip() else {}
            return self.accion_crear(tipo, nombre, datos, t)
        if m := re.fullmatch(r"cambiar\s+(\w+\s*\..+)", t, re.S):
            return self.accion_cambiar_varios(
                self._partes_de_cambiar(m.group(1), lambda v: self.evaluar(v.strip(), None)), t)
        if m := re.fullmatch(r"eliminar\s+(\w+)", t):
            return self.accion_eliminar(m.group(1), t)
        if m := re.fullmatch(r"(\w+)\s*\((.*)\)", t):
            nombre = m.group(1)
            if nombre not in self.sucesos:
                raise ErrorPacto(f'no existe el suceso "{nombre}"')
            args = self.evaluar(f"({m.group(2)},)", None) if m.group(2).strip() else ()
            return self.accion_suceso(nombre, list(args))
        return None

    # ---------- "por qué" ----------
    def _describir_cambio(self, previo, valor):
        if _es_numero(previo) and _es_numero(valor):
            verbo = "subió" if valor > previo else "bajó"
            return f"{verbo} de {formato(previo)} a {formato(valor)}"
        return f"cambió de {formato(previo)} a {formato(valor)}"

    def _explicar(self, obj, campo, nivel, vistos):
        sangria = "    " * nivel
        if obj not in self.hechos:
            raise ErrorPacto(f'no existe "{obj}"')
        if campo not in self.hechos[obj]._campos:
            raise ErrorPacto(f'"{obj}" no tiene el dato "{campo}"')
        valor = self.hechos[obj]._campos[campo]
        oculto = self._oculto(obj, campo)  # quien pregunta (en la API) no ve este dato: sin valores
        cambio = (lambda antes: "cambió") if oculto else (lambda antes: self._describir_cambio(antes, valor))
        lineas = [f"{sangria}{obj}.{campo} = {Secreto.TAPADO if oculto else formato(valor)}"]
        vistos.add((obj, campo))
        o = self.origen.get((obj, campo), {"tipo": "desconocido"})

        if o["tipo"] == "inicial":
            de = f" de {o['archivo']}" if o.get("archivo") else ""
            lineas.append(f"{sangria}    es su valor inicial (línea {o['linea']}{de})")
        elif o["tipo"] == "suceso":
            llamada = o["llamada"]
            if oculto and not llamada.startswith("crear "):  # sus datos pueden ser el valor oculto
                llamada = re.sub(r"\(.*", f"({Secreto.TAPADO})", llamada, flags=re.S)
            if o["nuevo"]:
                texto = f"se puso al hacer: {llamada}"
            else:
                texto = f"{cambio(o['antes'])} por {llamada}"
            if o["veces"] > 1:
                texto += f" (ha cambiado {o['veces']} veces)"
            if o.get("quien"):
                texto += f" — {o['quien']}, {_fecha(o['cuando'])}"
            lineas.append(f"{sangria}    {texto}")
        elif o["tipo"] == "reloj":
            de = f" de {o['archivo']}" if o.get("archivo") and Linea.con_archivo else ""
            lineas.append(f'{sangria}    {cambio(o["antes"])} porque llegó {o["llega"]} '
                          f'({_fecha(o["momento"])}), por el acuerdo "{o["acuerdo"]}" (línea {o["linea"]}{de})')
        elif o["tipo"] == "migracion":
            de = f" de {o['archivo']}" if o.get("archivo") and Linea.con_archivo else ""
            puesto = "se puso" if o.get("antes") is None else cambio(o["antes"])
            lineas.append(f'{sangria}    {puesto} por la migración "{o["migracion"]}" (línea {o["linea"]}{de}), '
                          f'el {_fecha(o["cuando"])}')
        elif o["tipo"] == "consecuencia":
            n, k = o["por"]
            de = f" de {o['archivo']}" if o.get("archivo") and Linea.con_archivo else ""
            texto = (f'{cambio(o["antes"])} por el acuerdo "{o["acuerdo"]}" '
                     f'(línea {o["linea"]}{de}), porque {n}.{k} pasó a {formato(o["disparo"])} en: {o["llamada"]}')
            if o.get("quien"):
                texto += f" — {o['quien']}, {_fecha(o['cuando'])}"
            lineas.append(f"{sangria}    {texto}")
            if n in self.hechos and k in self.hechos[n]._campos and (n, k) not in vistos:
                lineas += self._explicar(n, k, nivel + 1, vistos)
        elif o["tipo"] == "acuerdo":
            con_valores = o["expresion"]
            alias = o.get("alias")
            todas = o["deps"]
            # Lo que lee el cálculo se vuelve a mirar ahora: las cuentas guardadas no anotan
            # cada hecho que revisan, y "por qué" debe mostrarlos todos
            molde = alias[0] if alias else obj
            der = next((x for x in self.derivados if x.acuerdo == o["acuerdo"] and x.objetivo == (molde, campo)), None)
            if der is not None and self._diario is None:
                local = {molde: self.hechos[obj]} if alias else None
                _, _, leidos = self._leyendo(lambda: self.evaluar(der.expresion, der.linea, local))
                todas = sorted(leidos - {(obj, campo)})
            deps = [(h, c) for (h, c) in todas if h in self.hechos and c in self.hechos[h]._campos]
            for (h, c) in deps:
                actual = Secreto.TAPADO if self._oculto(h, c) else formato(self.hechos[h]._campos[c])
                con_valores = re.sub(rf"\b{h}\.{c}\b", lambda _: actual, con_valores)
                if alias and h == alias[1]:
                    con_valores = re.sub(rf"\b{alias[0]}\.{c}\b", lambda _: actual, con_valores)
            molde = alias[0] if alias else obj
            donde = next((lugar(d.linea) for d in self.derivados
                          if d.acuerdo == o["acuerdo"] and d.objetivo == (molde, campo)), "")
            lineas.append(f'{sangria}    lo calcula el acuerdo "{o["acuerdo"]}"{donde}: {o["expresion"]}')
            usadas = [x for n, x in self.extensiones.items() if re.search(rf"\b{n}\s*\(", o["expresion"])]
            if usadas:
                lineas.append(f"{sangria}    usa " + ", ".join(f"{x.nombre} (de {x.archivo})" for x in usadas))
            if con_valores != o["expresion"]:
                lineas.append(f"{sangria}    con los valores de ahora: {con_valores} → "
                              f"{Secreto.TAPADO if oculto else formato(valor)}")
            for (h, c) in deps:
                if (h, c) not in vistos:
                    lineas += self._explicar(h, c, nivel + 1, vistos)
        else:
            lineas.append(f"{sangria}    no tengo registro de su origen")
        return lineas

    def por_que(self, objetivo):
        m = re.fullmatch(r"(\w+)(?:\.(\w+))?", objetivo.strip())
        if not m:
            raise ErrorPacto('se escribe "por qué hecho.dato" o "por qué hecho"')
        obj, campo = m.group(1), m.group(2)
        if obj not in self.hechos:
            raise ErrorPacto(f'no existe "{obj}"')
        campos = [campo] if campo else list(self.hechos[obj]._campos)
        print("\n".join("\n".join(self._explicar(obj, c, 0, set())) for c in campos))

    # ---------- "lograr": buscar un plan ----------
    def _numeros_para_lograr(self, hechos_foto, meta):
        """Los números que "lograr" prueba en los datos de tipo número (se calculan una vez, al inicio)."""
        numeros = set(range(1, 21))
        valores = [int(v) for _, c in hechos_foto.values() for v in c.values()
                   if _es_numero(v) and v == int(v)]
        numeros.update(v for v in valores if 0 < v <= 100)
        # Números que aparecen en la meta y en los acuerdos, y lo que falta para llegar a ellos
        textos = [meta] + [d.expresion for d in self.derivados] + [r.condicion for r in self.restricciones]
        constantes = {int(x) for t in textos for x in re.findall(r"\b\d+\b", t)}
        for c in constantes:
            for v in valores:
                for d in (abs(c - v), abs(c - v) + 1):
                    if 0 < d <= 1000:
                        numeros.add(d)
        return sorted(numeros)

    def _acciones_posibles(self, numeros, excluidos):
        """Todas las formas de llamar a cada suceso con datos razonables, con los hechos que hay
        ahora (también los que creó un paso anterior del plan)."""
        hechos = list(self.hechos.values())
        acciones = []
        for nombre, (_, _, tipos) in self.sucesos.items():
            if nombre in excluidos:
                continue
            opciones = []
            for t in tipos:
                if t in self.tipos:
                    opciones.append(self.instancias(t))
                elif t == "hecho":
                    opciones.append(hechos)
                elif t == "numero":
                    opciones.append(numeros)
                else:
                    opciones.append([])  # textos: no se pueden adivinar
            for combo in itertools.product(*opciones):
                acciones.append((nombre, list(combo)))
        return acciones

    def _clave(self):
        return repr(sorted((n, sorted(o._campos.items(), key=lambda kv: kv[0]))
                           for n, o in self.hechos.items()))

    def lograr(self, meta, excluidos, max_pasos):
        for e in excluidos:
            if e not in self.sucesos:
                raise ErrorPacto(f'no existe el suceso "{e}"')
        inicio = self.foto()
        self._meta = meta
        try:
            if self.evaluar(meta, None):
                print(f"◎ {meta}: ya se cumple, no hay que hacer nada.")
                return
            numeros = self._numeros_para_lograr(inicio[0], meta)
            por_hechos = {}  # los hechos que hay -> sus acciones (un paso puede crear hechos nuevos)
            frontera = [(self.foto(con_origen=False), [])]
            vistos = {self._clave()}
            intentos, mejor, agotado = 0, None, False
            for _ in range(max_pasos):
                siguiente, soluciones = [], []
                for nodo, plan in frontera:
                    # Se va al nodo una vez y se revisa todo; luego cada intento usa un diario y se
                    # deshace, como "qué pasa si": solo se revisa lo que toca cada intento
                    self.restaurar(nodo)
                    self._revisar_todo()
                    cuales = tuple(sorted((n, id(o)) for n, o in self.hechos.items()))
                    if cuales not in por_hechos:
                        por_hechos[cuales] = self._acciones_posibles(numeros, excluidos)
                    for nombre, args in por_hechos[cuales]:
                        intentos += 1
                        if intentos > self.LIMITE_INTENTOS:
                            agotado = True
                            break
                        nuevo = self._intento_de_lograr(nombre, args, plan, vistos)
                        if nuevo is None:
                            continue
                        if nuevo[0]:
                            soluciones.append(nuevo[1])
                        else:
                            siguiente.append(nuevo[1])
                    if agotado:
                        break
                if soluciones:
                    # entre los planes más cortos, el que mueve cantidades más pequeñas
                    mejor = min(soluciones, key=lambda s: sum(
                        a for _, args in s[1] for a in args if _es_numero(a)))
                    break
                if agotado or not siguiente:
                    break
                frontera = siguiente

            if mejor is None:
                self.ultimo_plan = None
                print(f"✘ No encontré una forma de lograr {meta}")
                if agotado:
                    print(f"    Revisé {self.LIMITE_INTENTOS:,} posibilidades y paré.".replace(",", "."))
                else:
                    print(f"    en {max_pasos} pasos o menos, sin romper ningún acuerdo.")
                print(f"    Puedes probar con más pasos: lograr {meta} en {max_pasos + 1} pasos")
                return

            final, plan = mejor
            self.restaurar(final)
            lista = self.cambios(inicio)
            self.ultimo_plan = plan
            print(f"◎ Para lograr {meta}:")
            for i, (nombre, args) in enumerate(plan, 1):
                print(f"    {i}. {self._texto_llamada(nombre, args)}")
            print("    Así quedaría:")
            print(self.tabla_cambios(lista, "        "))
            print('    (Es un plan: no se aplicó nada. Escribe "aplicar plan" para hacerlo.)')
        finally:
            self.restaurar(inicio)

    def _revisar_todo(self):
        """Revisión completa sin guardar (en "lograr", después de restaurar() un nodo, que siempre
        es válido): deja al día lo que recuerdan los cálculos, para que los intentos sean rápidos."""
        d = self._diario = Diario(completo=True)
        try:
            self.aplicar_derivados()
            roto = self.acuerdo_roto()
        finally:
            self._diario = None
        if not roto:
            self._completo = False

    def _intento_de_lograr(self, nombre, args, plan, vistos):
        """Prueba un suceso desde el nodo actual y lo deshace. Devuelve None si no sirve (se rompe un
        acuerdo o ya se vio ese estado), o (cumple la meta, (foto, plan nuevo))."""
        d = self._diario = Diario(completo=self._completo)
        try:
            llamada, hacer = self.accion_suceso(nombre, args)
            estado, detalle = self._intentar(hacer, llamada, d)
            if estado in ("ok", "roto") and not d.completo and os.environ.get("PACTO_VERIFICAR"):
                por_permiso = estado == "roto" and isinstance(detalle[0], (Permiso, Transicion))
                fallo = None if por_permiso else self._verificar(estado, detalle)
                if fallo:
                    raise ErrorPacto(f"en lograr, al probar {llamada}: {fallo}")
            if estado != "ok":
                return None
            clave = self._clave()
            if clave in vistos:
                return None
            vistos.add(clave)
            return self.evaluar(self._meta, None), (self.foto(con_origen=False), plan + [(nombre, args)])
        finally:
            self._diario = None
            self._deshacer(d)

    def aplicar_plan(self):
        if not self.ultimo_plan:
            raise ErrorPacto('no hay ningún plan; primero usa "lograr"')
        plan, self.ultimo_plan = self.ultimo_plan, None
        for nombre, args in plan:
            # Un hecho que creó un paso del plan es otro objeto que el de la simulación: se busca por nombre
            args = [self.hechos.get(a._nombre, a) if isinstance(a, Objeto) else a for a in args]
            self.ejecutar_accion(*self.accion_suceso(nombre, args))

    # ---------- propuestas: al rechazar un suceso, una orden parecida que sí se puede ----------
    # Pacto razona con sus propias reglas: prueba (como "qué pasa si") otro número en la orden, o un
    # suceso antes, y solo propone lo que pasó todas las reglas. Nunca lo aplica solo.
    TIEMPO_PROPUESTAS = 0.15  # segundos como máximo por rechazo (en el servidor, las órdenes esperan)
    MAXIMO_PROPUESTAS = 3

    def _buscar_propuestas(self, hacer, detalle):
        """Las propuestas para un suceso rechazado: [{"pasos": [(suceso, datos)], "nota": texto}].
        No busca si se rechazó por permiso de usuario (ahí la respuesta es "no te toca")."""
        r = detalle[0]
        suceso = getattr(hacer, "suceso", None)
        if suceso is None or (isinstance(r, Permiso) and r.usa_actor):
            return []
        nombre, args = suceso
        tiempo = float(os.environ.get("PACTO_TIEMPO_PROPUESTAS") or self.TIEMPO_PROPUESTAS)
        limite = time.monotonic() + tiempo
        propuestas = []
        try:
            for i, a in enumerate(args):
                if isinstance(a, bool) or not isinstance(a, int) or a < 0:
                    continue
                n = self._numero_que_sirve(nombre, args, i, limite)
                if n is not None and getattr(self, "_explicando_para", None):
                    # El número es el borde de una regla: si esa regla lee algo que quien pregunta no
                    # ve, el número lo delata (rebajar 9983 de 34500 dice que el costo es 24517)
                    borde = n + 1 if n < a else n - 1
                    if borde < 0 or self._borde_oculto(nombre, args[:i] + [borde] + args[i + 1:]):
                        continue
                if n is not None:
                    propuestas.append({"pasos": [(nombre, args[:i] + [n] + args[i + 1:])],
                                       "nota": f"con {formato(n)} en vez de {formato(a)}"})
            # Un paso antes solo cuando lo pide el flujo (un estado o la condición de la acción): ante una
            # regla "siempre" (stock, cupo) el paso que la destraba suele deshacer otra cosa
            if not propuestas and isinstance(r, (Transicion, Permiso)):
                propuestas = self._paso_previo(nombre, args, limite)
        except _SinTiempo:
            pass
        return propuestas[:self.MAXIMO_PROPUESTAS]

    def _borde_oculto(self, nombre, args):
        """¿La regla que rechaza esta orden lee algo que quien pregunta no ve? (Se arma su "por qué
        se rechazó", que anota en _tapado si tuvo que tapar algo, y se deshace todo.)"""
        d = self._diario = Diario(completo=self._completo)
        try:
            llamada, hacer = self.accion_suceso(nombre, args)
            estado, detalle = self._intentar(hacer, llamada, d)
            if estado != "roto":
                return estado != "ok"  # un error: mejor no proponer
            self._explicar_rechazo(llamada, detalle, hacer, d, True)
            return self._tapado
        finally:
            self._diario = None
            self._deshacer(d)

    def _se_puede(self, pasos, limite):
        """Prueba los pasos [(suceso, datos)] uno tras otro, como órdenes de verdad (permisos, reglas,
        estados), y deshace todo. True si todos se aceptan."""
        if time.monotonic() > limite:
            raise _SinTiempo()
        diarios = []
        try:
            for nombre, args in pasos:
                d = self._diario = Diario(completo=self._completo)
                diarios.append(d)
                llamada, hacer = self.accion_suceso(nombre, args)
                estado, _ = self._intentar(hacer, llamada, d)
                self._diario = None
                if estado != "ok":
                    return False
            return True
        finally:
            self._diario = None
            for d in reversed(diarios):
                self._deshacer(d)

    def _numero_que_sirve(self, nombre, args, i, limite):
        """Otro número para el dato i que sí se pueda: el mayor por debajo (vender 5 en vez de 8) o,
        si ninguno sirve, el menor por encima (abonar 20000 si ese es el mínimo). Busca partiendo a la
        mitad: pocas pruebas aunque el número sea grande. None si no encuentra."""
        v = args[i]

        def sirve(n):
            return self._se_puede([(nombre, args[:i] + [n] + args[i + 1:])], limite)
        if v > 1 and sirve(1):
            bajo, alto = 1, v - 1  # bajo sirve
            while bajo < alto:
                medio = (bajo + alto + 1) // 2
                if sirve(medio):
                    bajo = medio
                else:
                    alto = medio - 1
            return bajo
        alto = max(v, 1) * 2
        for _ in range(20):
            if sirve(alto):
                break
            alto *= 2
        else:
            return None
        bajo = v + 1  # alto sirve
        while bajo < alto:
            medio = (bajo + alto) // 2
            if sirve(medio):
                alto = medio
            else:
                bajo = medio + 1
        return alto

    MAXIMO_QUE_APUNTAN = 10

    def _paso_previo(self, nombre, args, limite):
        """Un suceso que, hecho antes, deja pasar la orden. Solo con lo que tiene que ver con ella: sus
        hechos, a los que apuntan, y los que apuntan a ellos (el alquiler de un equipo que no se puede
        reparar: devolverlo antes), y los números de la orden."""
        actor = getattr(self, "actor", None)
        web = actor is not None and getattr(self, "_desde_web", False)
        visible = lambda x: not web or self.puede_ver(x, actor)
        cerca = {}
        propios = {id(a): a for a in args if isinstance(a, Objeto)}
        for a in propios.values():
            cerca[id(a)] = a
            for x in a._campos.values():
                if isinstance(x, Objeto) and x._nombre in self.hechos and visible(x):
                    cerca.setdefault(id(x), x)
        # Los que apuntan a un hecho de la orden, los más nuevos primero (los viejos suelen estar
        # cerrados), hasta MAXIMO_QUE_APUNTAN
        if propios:
            apuntan = []
            for o in self.hechos.values():
                if id(o) in cerca or o._tipo is None:
                    continue
                for v in o._campos.values():
                    if (id(v) in propios if isinstance(v, Objeto) else
                            isinstance(v, list) and any(isinstance(x, Objeto) and id(x) in propios for x in v)):
                        apuntan.append(o)
                        break
            apuntan.sort(key=lambda o: -getattr(o, "_orden", 0))
            for o in [o for o in apuntan if visible(o)][:self.MAXIMO_QUE_APUNTAN]:
                cerca[id(o)] = o
        cerca = list(cerca.values())
        numeros = list(dict.fromkeys(a for a in args if isinstance(a, int) and not isinstance(a, bool)))
        propuestas = []
        for s, (_, _, tipos) in self.sucesos.items():
            opciones = []
            for t in tipos:
                if t in self.tipos:
                    opciones.append([o for o in cerca if o._tipo == t])
                elif t == "hecho":
                    opciones.append(cerca)
                elif t == "numero":
                    opciones.append(numeros)
                else:
                    opciones.append([])  # textos y fechas: no se adivinan
            for combo in itertools.product(*opciones):
                paso = (s, list(combo))
                if paso == (nombre, args):
                    continue
                if self._se_puede([paso, (nombre, args)], limite):
                    propuestas.append({"pasos": [paso, (nombre, args)],
                                       "nota": f"antes {self._texto_llamada(*paso)}"})
                    if len(propuestas) >= self.MAXIMO_PROPUESTAS:
                        return propuestas
        return propuestas

    def _imprimir_propuestas(self, sangria):
        propuestas = getattr(self, "_propuestas", None) or []
        if not propuestas:
            return
        textos = [" y luego ".join(self._texto_llamada(*p) for p in x["pasos"]) +
                  (f"   ({x['nota']})" if len(x["pasos"]) == 1 else "") for x in propuestas]
        if len(textos) == 1:
            print(f"{sangria}Se puede así: {textos[0]}")
            print(f'{sangria}(escribe "aplicar propuesta" para hacerlo)')
        else:
            print(f"{sangria}Se puede así:")
            for i, t in enumerate(textos, 1):
                print(f"{sangria}  {i}. {t}")
            print(f'{sangria}(escribe "aplicar propuesta N" para hacer una)')

    def propuestas_json(self):
        """Las propuestas del último rechazo, con cada paso escrito como lo acepta la web."""
        return [{"pasos": [f"{s}({', '.join(_dato_seguro(a) for a in datos)})" for s, datos in x["pasos"]],
                 "texto": " y luego ".join(self._texto_llamada(*p) for p in x["pasos"]), "nota": x["nota"]}
                for x in getattr(self, "_propuestas", None) or []]

    def aplicar_propuesta(self, n):
        propuestas = getattr(self, "_propuestas", None) or []
        if not propuestas:
            raise ErrorPacto("no hay ninguna propuesta: aparecen cuando se rechaza un suceso y Pacto "
                             "encuentra una forma parecida que sí se puede")
        if not 1 <= n <= len(propuestas):
            raise ErrorPacto(f"hay {len(propuestas)} propuesta(s): escribe un número del 1 al {len(propuestas)}")
        pasos, self._propuestas = propuestas[n - 1]["pasos"], []
        for nombre, args in pasos:
            # se vuelve a revisar todo: el mundo pudo cambiar desde que se propuso
            args = [self.hechos.get(a._nombre, a) if isinstance(a, Objeto) else a for a in args]
            llamada, hacer = self.accion_suceso(nombre, args)
            estado, detalle, lista = self.probar_accion(llamada, hacer)
            self._imprimir_resultado(llamada, estado, detalle, lista, False)
            if estado != "ok":
                return

    # ---------- descubrir: reglas que los datos cumplen y el programa no declara ----------
    # Pacto mira sus propios datos y propone acuerdos ya escritos, solo en formas que sabe escribir:
    # únicos, límites en cero, comparaciones entre dos datos, textos no vacíos, y lo mismo en un
    # estado. Cada una se comprueba con el propio Pacto. Nunca agrega nada: la persona decide.
    MINIMO_DESCUBRIR = 5  # hechos que deben respaldar una regla (con 2 clientes, todo parece regla)
    MAXIMO_DESCUBRIR = 40

    def _declaradas(self):
        """Las reglas ya escritas, normalizadas para no proponerlas de nuevo."""
        textos, unicos = set(), set()
        for r in self.restricciones:
            if r.unico:
                unicos.add((r.unico[0], frozenset(r.unico[1]), " ".join((r.unico_cuando or "").split())))
            else:
                textos.add(" ".join(r.texto.split()))
        return textos, unicos

    def _datos_para_descubrir(self, tipo):
        """[(dato, calculado)] de un tipo, sin claves."""
        t = self.tipos[tipo]
        calculados = [d.objetivo[1] for d in self.derivados if d.objetivo[0] == tipo]
        return [(c, False) for c in t["campos"] if c not in t["secretos"]] + \
               [(c, True) for c in calculados if c not in t["campos"]]

    def _cumplen(self, tipo, grupo, condicion):
        """(los que cumplen, los que no) la condición escrita en Pacto, revisada con el propio Pacto."""
        si, no = [], []
        for o in grupo:
            try:
                (si if self.evaluar(condicion, None, {tipo: o}) else no).append(o)
            except ErrorPacto:
                no.append(o)
        return si, no

    def _candidatas(self, tipo, grupo, cuando):
        """Reglas posibles para los hechos de "grupo": [{base, forma, datos}]: forma "limite"
        (> 0, >= 0), "compara" (a >= b) o "llenos" (textos que nunca están vacíos). "cuando" es la
        condición del estado (o None)."""
        datos = self._datos_para_descubrir(tipo)
        calculo = {d.objetivo[1]: d.expresion for d in self.derivados if d.objetivo[0] == tipo}
        valores = {c: [o._campos.get(c, _FALTA) for o in grupo] for c, _ in datos}
        numeros = [c for c, _ in datos if all(_es_numero(v) for v in valores[c])]
        textos = [c for c, _ in datos if all(isinstance(v, str) for v in valores[c]) and (tipo, c) not in self._estados]
        reglas = []
        for c in numeros:
            menor = min(valores[c])
            if len(set(valores[c])) < 2 and menor == 0:
                continue  # todos en 0: no dice nada
            if menor > 0:
                reglas.append((f"{tipo}.{c} > 0", "limite", (c,)))
            elif menor == 0:
                reglas.append((f"{tipo}.{c} >= 0", "limite", (c,)))
        for a, b in itertools.permutations(numeros, 2):
            va, vb = valores[a], valores[b]
            if len(set(va)) < 2 or len(set(vb)) < 2 or va == vb:
                continue
            # Un cálculo que se arma con el otro dato (disponible = stock - reservado) lo cumple por construcción
            if re.search(rf"\b{tipo}\.{b}\b", calculo.get(a, "")) or re.search(rf"\b{tipo}\.{a}\b", calculo.get(b, "")):
                continue
            # Solo si se mueven en el mismo rango: un precio (miles) siempre es mayor que un stock
            # (unidades), y eso no es una regla sino otra escala
            if max(vb) < min(va):
                continue
            # Una cuenta (contar) contra otro dato: dos cantidades de cosas distintas
            if any(calculo.get(x, "").lstrip().startswith("contar(") for x in (a, b)):
                continue
            if all(x >= y for x, y in zip(va, vb)) and not (a > b and all(x <= y for x, y in zip(va, vb))):
                reglas.append((f"{tipo}.{a} >= {tipo}.{b}", "compara", (a, b)))
        llenos = [c for c in textos if all(v.strip() for v in valores[c])]
        if cuando:  # en un estado, también que un dato que apunta a otro hecho esté puesto
            llenos += [c for c, calc in datos if not calc and c in self.tipos and
                       all(isinstance(v, Objeto) for v in valores[c]) and self.tipos[tipo]["defectos"].get(c, _FALTA) == ""]
        # Los textos que nunca están vacíos, en una sola regla (uno por uno sería mucho ruido)
        llenos = [c for c in llenos if f'{tipo}.{c} != ""' not in self._declaradas()[0]]
        if llenos:
            reglas.append((self._llenos(tipo, llenos), "llenos", tuple(llenos)))
        return [{"base": r, "forma": forma, "datos": d} for r, forma, d in reglas]

    @staticmethod
    def _llenos(tipo, datos):
        return " y ".join(f'{tipo}.{c} != ""' for c in datos)

    @staticmethod
    def _plural(tipo):
        return tipo + ("s" if tipo[-1] in "aeiou" else "es")

    def _se_aceptaria(self, texto):
        """¿Pacto aceptaría hoy esta orden? Como "qué pasa si", como el dueño (sin usuario), y sin
        dejar rastro ("por qué se rechazó" sigue igual). "ok"; "accion" si lo impide una condición de
        la acción (cambiarlo a mano), con su regla; "regla" si lo impide una regla del mundo; None si
        no se puede probar."""
        antes = (getattr(self, "_rechazo", None), getattr(self, "_avisos_ultimos", []),
                 getattr(self, "actor", None), getattr(self, "_desde_web", False))
        self.actor, self._desde_web = None, False
        try:
            accion = self._accion(texto)
            if not accion:
                return None
            estado, detalle, _ = self.probar_accion(*accion, simular=True, proponer=False)
            if estado == "ok":
                return "ok"
            if estado == "roto" and isinstance(detalle[0], Permiso):
                return ("accion", detalle[0])
            return "regla" if estado == "roto" else None
        except ErrorPacto:
            return None
        finally:
            self._rechazo, self._avisos_ultimos, self.actor, self._desde_web = antes

    def _explicar_hallazgo(self, tipo, grupo, todos, estado, x):
        """Agrega a un hallazgo "por_que" (lo que muestran los datos) y "evita" (una orden que hoy se
        aceptaría y con la regla no). Devuelve None si hoy ya se rechaza: otra regla ya lo impide.
        estado: (dato, valor) del grupo, o None."""
        forma, datos = x["forma"], x["datos"]
        calculados = {d.objetivo[1] for d in self.derivados if d.objetivo[0] == tipo}
        quienes = (f"{len(grupo)} {self._plural(tipo)}" +
                   (f" con {estado[0]} {formato(estado[1])}" if estado else ""))
        prueba, detalle = None, ""
        if forma == "limite":
            c = datos[0]
            o = min(grupo, key=lambda h: h._campos[c])
            mayor = "mayor que 0" if x["base"].endswith("> 0") else "mayor o igual a 0"
            x["por_que"] = f"en {quienes}, {c} es {mayor}; el menor es {formato(o._campos[c])} ({o._nombre})"
            if c not in calculados:
                v = 0 if x["base"].endswith("> 0") else -1
                prueba = f"cambiar {o._nombre}.{c} = {v}"
        elif forma == "compara":
            a, b = datos
            o = min(grupo, key=lambda h: h._campos[a] - h._campos[b])
            x["por_que"] = (f"en {quienes}, {a} es mayor o igual que {b}; el más justo es {o._nombre} "
                            f"({a} {formato(o._campos[a])}, {b} {formato(o._campos[b])})")
            if a not in calculados:
                prueba = f"cambiar {o._nombre}.{a} = {_dato_seguro(o._campos[b] - 1)}"
            elif b not in calculados:
                prueba = f"cambiar {o._nombre}.{b} = {_dato_seguro(o._campos[a] + 1)}"
        elif forma == "llenos":
            o = grupo[0]
            # Solo quedan los datos que hoy se pueden dejar vacíos: los demás ya los cuida otra regla
            abiertos = [c for c in datos if c in calculados or self._se_aceptaria(f'cambiar {o._nombre}.{c} = ""') != "regla"]
            if not abiertos:
                return None
            x["datos"], x["base"] = tuple(abiertos), self._llenos(tipo, abiertos)
            x["por_que"] = f"en {quienes}, {', '.join(abiertos)} siempre tiene{'n' if len(abiertos) > 1 else ''} algo escrito"
            prueba = next((f'cambiar {o._nombre}.{c} = ""' for c in abiertos if c not in calculados), None)
        elif forma == "unico":
            o1, o2 = grupo[0], grupo[1]
            if len(datos) == 1:
                c = datos[0]
                x["por_que"] = f"en {quienes}, {c} no se repite"
                prueba = f"cambiar {o2._nombre}.{c} = {_dato_seguro(o1._campos[c])}"
                detalle = f", que repetiría el valor de {o1._nombre}"
            else:
                a, b = datos
                x["por_que"] = f"en {quienes}, la combinación de {a} y {b} no se repite, aunque cada uno por separado sí"
                prueba = (f"cambiar {o2._nombre}.{a} = {_dato_seguro(o1._campos[a])}, "
                          f"{o2._nombre}.{b} = {_dato_seguro(o1._campos[b])}")
                detalle = f", que repetiría la combinación de {o1._nombre}"
        if estado:  # por qué solo en ese estado: fuera de él no siempre se cumple
            fuera = [h for h in todos if h._campos.get(estado[0]) != estado[1]]
            if forma == "unico":
                vistos = {}
                for h in todos:
                    clave = tuple(self._valor_unico(h._campos.get(c)) if not isinstance(h._campos.get(c), Objeto)
                                  else h._campos.get(c) for c in datos)
                    if clave in vistos:
                        x["por_que"] += f"; entre todos sí se repite (ej. {vistos[clave]._nombre} y {h._nombre})"
                        break
                    vistos[clave] = h
            else:
                _, no = self._cumplen(tipo, fuera, x["base"])
                if no:
                    x["por_que"] += f"; en otros estados no siempre (ej. {no[0]._nombre})"
        x["evita"] = None
        if prueba is None:  # solo datos calculados: no se cambian a mano, sino lo que usan
            calculo = {d.objetivo[1]: d.expresion for d in self.derivados if d.objetivo[0] == tipo}
            c = next(c for c in datos if c in calculados)
            if forma == "limite":
                mal = "en 0 o menos" if x["base"].endswith("> 0") else "negativo"
            else:
                mal = f"con {datos[0]} menor que {datos[1]}" if forma == "compara" else "vacío"
            x["evita"] = (f"{c} se calcula con «{calculo[c]}»; con esta regla, Pacto rechazaría cualquier orden "
                          f"que lo deje {mal}")
            return x
        hoy = self._se_aceptaria(prueba)
        if hoy == "regla":
            return None  # otra regla ya lo impide: no cierra ningún hueco
        if hoy == "ok":
            x["evita"] = f"hoy Pacto aceptaría «{prueba}»{detalle}; con esta regla la rechazaría"
        elif hoy:  # a mano no se puede, pero un suceso sí podría dejarlo así
            x["evita"] = (f"«{prueba}» hoy no se puede hacer a mano (lo impide el acuerdo \"{hoy[1].acuerdo}\"), "
                          f"pero nada impide que un suceso lo deje así; con esta regla, ninguna orden podría")
        else:
            x["evita"] = f"no lo pude probar con «{prueba}»"
        return x

    def _unicas(self, tipo, grupo, cuando):
        """Datos (o pares de datos) cuyo valor no se repite en "grupo": textos y hechos a los que apunta."""
        t = self.tipos[tipo]
        datos = [c for c in t["campos"] if c not in t["secretos"] and c not in t["al_crear"]
                 and (tipo, c) not in self._estados]

        def clave(o, c):
            v = o._campos.get(c, _FALTA)
            if isinstance(v, str) and v.strip():
                return self._valor_unico(v)
            return v if isinstance(v, Objeto) else _FALTA
        claves = {c: [clave(o, c) for o in grupo] for c in datos}
        utiles = [c for c in datos if _FALTA not in claves[c]]
        solos = [c for c in utiles if len(set(claves[c])) == len(grupo)]
        pares = [(a, b) for a, b in itertools.combinations(utiles, 2) if a not in solos and b not in solos
                 and len(set(zip(claves[a], claves[b]))) == len(grupo)]
        return [(c,) for c in solos] + pares

    def hallazgos(self, tipo=None, actor=None):
        """Lo que descubre: {"reglas": [...], "casi": [...]}, cada una {regla, tipo, cumplen, total}
        (y en "casi", no_cumplen: los nombres). Con actor, solo lo que ese usuario puede ver."""
        if tipo is not None and tipo not in self.tipos:
            raise ErrorPacto(f'no existe el tipo "{tipo}"')
        declaradas, unicos_declarados = self._declaradas()
        firmes, casi = [], []
        for t in [tipo] if tipo else list(self.tipos):
            todos = self.instancias(t)
            # Todos los hechos del tipo, y los de cada estado (si son bastantes)
            grupos = [(None, todos)]  # (estado (dato, valor) o None, hechos)
            for (t2, dato), estados in self._estados.items():
                if t2 != t:
                    continue
                for e in sorted(estados, key=str):
                    en = [o for o in todos if o._campos.get(dato) == e]
                    if len(en) >= self.MINIMO_DESCUBRIR and len(en) < len(todos):
                        grupos.append(((dato, e), en))
            globales = set()
            for estado, grupo in grupos:
                if len(grupo) < self.MINIMO_DESCUBRIR:
                    continue
                cuando = f"{t}.{estado[0]} == {formato(estado[1])}" if estado else None
                for x in self._candidatas(t, grupo, cuando):
                    base = x["base"]
                    texto = base + (f" cuando {cuando}" if cuando else "")
                    if base in globales or " ".join(texto.split()) in declaradas or base in declaradas:
                        continue  # ya se cumple en todos (o ya está escrita): en un estado no dice nada nuevo
                    si, no = self._cumplen(t, grupo, base)
                    if no:
                        continue
                    if cuando is None:
                        globales.add(base)
                    if self._explicar_hallazgo(t, grupo, todos, estado, x) is None:
                        continue  # hoy ya se rechaza: otra regla lo impide
                    texto = x["base"] + (f" cuando {cuando}" if cuando else "")
                    firmes.append({"regla": f"siempre cada {texto}", "tipo": t, "cumplen": len(si),
                                   "total": len(grupo), "por_que": x["por_que"], "evita": x["evita"]})
                for datos in self._unicas(t, grupo, cuando):
                    if (t, frozenset(datos), cuando or "") in unicos_declarados or \
                            any((t, frozenset(datos), "") == u for u in unicos_declarados) or \
                            (cuando and datos in globales):
                        continue
                    if cuando is None:
                        globales.add(datos)
                    regla = (f"{t}.{datos[0]} es único" if len(datos) == 1
                             else f"{t}.{datos[0]} y {t}.{datos[1]} juntos son únicos")
                    x = self._explicar_hallazgo(t, grupo, todos, estado, {"base": regla, "forma": "unico", "datos": datos})
                    if x is None:
                        continue
                    firmes.append({"regla": f"siempre {regla}" + (f" cuando {cuando}" if cuando else ""), "tipo": t,
                                   "cumplen": len(grupo), "total": len(grupo), "por_que": x["por_que"],
                                   "evita": x["evita"]})
            casi += self._casi(t, todos, declaradas, globales)
        if actor:
            firmes = [x for x in firmes if self._ve_hallazgo(x, actor)]
            casi = [{**x, "no_cumplen": [n for n in x["no_cumplen"] if self.puede_ver(self.hechos[n], actor)]}
                    for x in casi if self._ve_hallazgo(x, actor)]
            casi = [x for x in casi if x["no_cumplen"]]
        return {"reglas": firmes, "casi": casi}

    def _ve_hallazgo(self, x, actor):
        """¿Ve ese usuario los datos de los que habla? (algún hecho del tipo, con cada dato)"""
        datos = set(re.findall(rf"\b{x['tipo']}\.(\w+)", x["regla"]))
        return any(all(self.puede_ver(o, actor, d) for d in datos) for o in self.instancias(x["tipo"])
                   if self.puede_ver(o, actor))

    def descubrir(self, tipo=None):
        h = self.hallazgos(tipo)
        firmes, casi = h["reglas"], h["casi"]
        if not firmes and not casi:
            print(f"No encontré reglas nuevas (busco con al menos {self.MINIMO_DESCUBRIR} hechos de un tipo).")
            return
        if firmes:
            print("◎ Reglas que tus datos cumplen y el programa no declara:")
        for i, x in enumerate(firmes[:self.MAXIMO_DESCUBRIR], 1):
            print(f"  {i}. {x['regla']}   ({x['cumplen']} de {x['total']})")
            print(f"     Por qué: {x['por_que']}.")
            print(f"     Qué evita: {x['evita']}.")
        if len(firmes) > self.MAXIMO_DESCUBRIR:
            print(f"  ... y {len(firmes) - self.MAXIMO_DESCUBRIR} más (escribe \"descubrir tipo\" para ver un tipo)")
        if casi:
            print(f"{'  ' if firmes else '◎ '}Casi siempre (¿falta la regla, o hay datos malos?):")
            for x in casi:
                print(f"  - {x['regla']}   ({x['cumplen']} de {x['total']}; no lo cumplen: {', '.join(x['no_cumplen'])})")
                print(f"     Qué evita: {x['evita']}.")
                print(f"     Antes de agregarla: {x['antes']}.")
        print("  (Las cumplen tus datos de hoy: decide si son reglas del negocio antes de copiarlas a un acuerdo.)")

    def puede_descubrir(self, actor):
        """¿Recibe ese usuario lo que Pacto descubre? Sin usuarios (servidor sin claves), sí. Con
        usuarios, solo quien cumple "siempre descubrir solo si ...": sin esa regla, nadie."""
        if not actor:
            return True
        reglas = [x for x in self.permisos if x.accion == ("descubrir", None)]
        quien = self.hechos.get(actor)
        if not reglas or quien is None:
            return False
        try:
            return all(self.evaluar(x.condicion, x.linea, {"actor": quien}) for x in reglas)
        except ErrorPacto:
            return False

    def avisos_de_descubrir(self):
        """La vuelta diaria del servidor: si hay hallazgos que no se habían avisado (se recuerdan en la
        memoria, así un reinicio no los repite), un aviso para cada usuario que puede descubrir."""
        reglas = [x for x in self.permisos if x.accion == ("descubrir", None)]
        if not reglas:
            return []
        h = self.hallazgos()
        textos = [x["regla"] for x in h["reglas"]] + [f"{x['regla']} (casi)" for x in h["casi"]]
        if not hasattr(self, "_descubiertos"):
            filas = self._en_memoria(None, ("SELECT valor FROM _pacto WHERE clave = 'descubiertos'", ()))
            self._descubiertos = set(json.loads(filas[0][0])) if filas else set()
        nuevos = [t for t in textos if t not in self._descubiertos]
        if not nuevos:
            return []
        self._descubiertos.update(nuevos)
        self._en_memoria([("DELETE FROM _pacto WHERE clave = 'descubiertos'", ()),
                          ("INSERT INTO _pacto VALUES ('descubiertos', ?)",
                           (json.dumps(sorted(self._descubiertos), ensure_ascii=False),))])
        casi = sum(t.endswith(" (casi)") for t in nuevos)
        partes = [f"{len(nuevos) - casi} regla(s) que tus datos cumplen y el programa no declara"] if len(nuevos) > casi else []
        partes += [f"{casi} que casi siempre se cumple(n) (¿datos malos?)"] if casi else []
        texto = "Pacto descubrió " + " y ".join(partes) + "."
        return self._avisos_para_descubridores(texto, "descubrir")

    def _avisos_para_descubridores(self, texto, marca):
        """Un aviso para cada usuario que puede descubrir (y entrar), con "marca": verdadero."""
        reglas = [x for x in self.permisos if x.accion == ("descubrir", None)]
        usuarios = [o for t, molde in self.tipos.items() if molde["secretos"] for o in self.instancias(t)]
        return [{"para": o._nombre, "tipo": o._tipo, "sobre": None, "texto": texto, marca: True,
                 "acuerdo": reglas[0].acuerdo, "linea": int(reglas[0].linea),
                 "archivo": getattr(reglas[0].linea, "archivo", None), "cuando": _ahora()}
                for o in usuarios if self.puede_descubrir(o._nombre) and not self.no_puede_entrar(o._nombre)]

    # ---------- aprender de los rechazos ("rechazos") ----------
    # Cada orden rechazada se anota (_pacto_rechazos, los últimos DIAS_RECHAZOS días) con la regla que
    # la frenó, y después qué pasó: si quien la dio la logró en los VENTANA_RECHAZO minutos siguientes
    # (con la propuesta de Pacto o con otros pasos antes) o no. Agrupando por regla, Pacto dice cuáles
    # frenan mucho y cómo se resuelven. Pacto no cambia nada: la persona decide.
    MINIMO_RECHAZOS = 5
    DIAS_RECHAZOS = 30
    VENTANA_RECHAZO = 30  # minutos
    _ORDEN_LECTURAS = ("permiso", "abandono", "propuesta_ignorada", "camino", "propuesta", "frena")
    _TITULOS_LECTURAS = {"permiso": "Piden algo que no les toca",
                         "abandono": "Frena y no lo logran",
                         "propuesta_ignorada": "Pacto propone algo que casi nadie usa",
                         "camino": "Frena, y se resuelve con un paso antes",
                         "propuesta": "Frena, y la propuesta de Pacto lo resuelve",
                         "frena": "Frena seguido, y se resuelve"}

    def _rechazos(self):
        """Los rechazos anotados (se leen de la memoria la primera vez y se borran los viejos)."""
        if not hasattr(self, "_lista_rechazos"):
            limite = self._hace(dias=self.DIAS_RECHAZOS)
            self._en_memoria([("DELETE FROM _pacto_rechazos WHERE cuando < ?", (limite,))])
            filas = self._en_memoria(None, ("SELECT datos FROM _pacto_rechazos ORDER BY n", ()))
            self._lista_rechazos = [json.loads(f[0]) for f in filas]
        return self._lista_rechazos

    @staticmethod
    def _hace(dias=0, minutos=0):
        """La hora (como la guarda _ahora) de hace tantos días o minutos."""
        return (dt.datetime.fromisoformat(_ahora()) - dt.timedelta(days=dias, minutes=minutos)).strftime(
            "%Y-%m-%dT%H:%M:%S")

    def _guardar_rechazo(self, r):
        self._en_memoria([("INSERT INTO _pacto_rechazos VALUES (?, ?, ?, ?) "
                           "ON CONFLICT (id) DO UPDATE SET datos = excluded.datos",
                           (r["id"], r["n"], r["cuando"], json.dumps(r, ensure_ascii=False)))])

    def _intencion(self, llamada, hacer):
        """Qué quería hacer la orden: (clave, etiqueta, hechos). La clave compara un intento con el
        siguiente (el mismo suceso con los mismos hechos, aunque cambien los números); la etiqueta lo
        nombra por tipo ("entregar", "cambiar producto.precio")."""
        suceso = getattr(hacer, "suceso", None)
        if suceso:
            nombre, args = suceso
            hechos = [a._nombre for a in args if isinstance(a, Objeto)]
            return [nombre, *hechos], nombre, hechos
        tipo_de = lambda n: getattr(self.hechos.get(n), "_tipo", None) or n
        if m := re.match(r"crear\s+(\w+)\s+(\w+)", llamada):
            return ["crear", m.group(1), m.group(2)], f"crear {m.group(1)}", []
        if m := re.match(r"eliminar\s+(\w+)", llamada):
            return ["eliminar", m.group(1)], f"eliminar {tipo_de(m.group(1))}", [m.group(1)]
        partes = re.findall(r"(\w+)\.(\w+)\s*=", re.sub(_TEXTO, '""', llamada))
        hechos = list(dict.fromkeys(h for h, _ in partes))
        return (["cambiar", *sorted(f"{h}.{d}" for h, d in partes)],
                "cambiar " + ", ".join(dict.fromkeys(f"{tipo_de(h)}.{d}" for h, d in partes)), hechos)

    def _regla_del_rechazo(self, detalle):
        r, en = detalle
        if isinstance(r, Transicion):
            clase = "transicion"
            texto = (f"{r.tipo}.{r.dato} pasa de {formato(r.desde)} a {formato(r.hacia)} solo si {r.condicion}"
                     if r.declarada else f"los estados de {r.tipo}.{r.dato}")
        elif isinstance(r, Permiso):
            clase = "permiso" if r.usa_actor else "condicion"
            texto = f"siempre {r.texto_accion()} solo si {r.condicion}"
        else:
            clase = "unico" if getattr(r, "unico", None) else "regla"
            texto = f"siempre {getattr(r, 'texto', r.condicion)}"
        archivo = getattr(r.linea, "archivo", None)
        return {"clave": f"{r.acuerdo}|{archivo}|{int(r.linea)}|{texto}", "acuerdo": r.acuerdo,
                "archivo": archivo, "linea": int(r.linea), "texto": texto, "clase": clase}

    def _aprender(self, llamada, hacer, estado, detalle):
        """Después de una orden de verdad (no una simulación ni el reloj): anota un rechazo, o con
        una orden aceptada cierra los rechazos abiertos de esa persona que buscaban lo mismo."""
        quien = getattr(self, "actor", None) or None
        clave, etiqueta, hechos = self._intencion(llamada, hacer)
        lista = self._rechazos()
        if estado == "roto":
            self._n_rechazo = max(getattr(self, "_n_rechazo", 0) + 1, time.time_ns() // 1000)
            r = {"id": uuid.uuid4().hex, "n": self._n_rechazo, "cuando": _ahora(), "quien": quien,
                 "orden": llamada, "clave": clave, "accion": etiqueta,
                 "hechos": hechos + ([detalle[1]] if detalle[1] and detalle[1] not in hechos else []),
                 "regla": self._regla_del_rechazo(detalle), "mensaje": self._motivo(detalle),
                 "propuestas": [[self._texto_llamada(*p) for p in x["pasos"]]
                                for x in getattr(self, "_propuestas", None) or []],
                 "despues": [], "fin": None}
            lista.append(r)
            limite = self._hace(dias=self.DIAS_RECHAZOS)
            while lista and lista[0]["cuando"] < limite:
                lista.pop(0)
            self._guardar_rechazo(r)
            return
        for r in lista:
            if not self._abierto(r) or r["quien"] != quien:
                continue
            if r["clave"] == clave:
                pasos = [o for o, _ in r["despues"]] + [llamada]
                r["fin"] = "propuesta" if pasos in r["propuestas"] else "camino"
                r["al_final"] = llamada
            elif len(r["despues"]) < 5:
                r["despues"].append([llamada, etiqueta])
            else:
                r["despues"].append(None)  # demasiados pasos en medio: no se sabe cuál lo destrabó
                r["despues"] = r["despues"][:6]
            self._guardar_rechazo(r)

    def _ventana(self):
        return float(os.environ.get("PACTO_VENTANA_RECHAZO") or self.VENTANA_RECHAZO)

    def _abierto(self, r):
        """¿Puede ese rechazo resolverse todavía? (sin desenlace y dentro de la ventana)"""
        return r["fin"] is None and self._ventana() > 0 and r["cuando"] >= self._hace(minutos=self._ventana())

    def lecturas_de_rechazos(self, actor=None):
        """Lo que Pacto aprendió: por cada regla que frenó al menos MINIMO_RECHAZOS órdenes (ya
        resueltas o abandonadas), qué pasa, por qué lo dice, qué se podría hacer y ejemplos."""
        grupos = {}
        for r in self._rechazos():
            if not self._abierto(r):  # los que aún pueden resolverse, después
                grupos.setdefault(r["regla"]["clave"], []).append(r)
        salida = []
        for rs in grupos.values():
            if len(rs) < self.MINIMO_RECHAZOS:
                continue
            salida += self._leer_grupo(rs, actor)
        salida.sort(key=lambda x: (self._ORDEN_LECTURAS.index(x["clase"]), -x["veces"]))
        return salida

    def _leer_grupo(self, rs, actor):
        regla = rs[-1]["regla"]
        veces = len(rs)
        personas = list(dict.fromkeys(r["quien"] or "(terminal)" for r in rs))
        acciones = [a for a, _ in collections.Counter(r["accion"] for r in rs).most_common(3)]
        resueltos = [r for r in rs if r["fin"]]
        por_propuesta = [r for r in resueltos if r["fin"] == "propuesta"]
        caminos = collections.Counter(" y luego ".join(e for _, e in r["despues"]) for r in resueltos
                                      if r["fin"] == "camino" and r["despues"] and None not in r["despues"])
        abandonos = veces - len(resueltos)
        donde = f'acuerdo "{regla["acuerdo"]}", línea {regla["linea"]}' + (
            f' de {regla["archivo"]}' if regla["archivo"] and Linea.con_archivo else "")
        base = (f"frenó {veces} {'orden' if veces == 1 else 'órdenes'} de {len(personas)} "
                f"{'persona' if len(personas) == 1 else 'personas'} al intentar {', '.join(acciones)}")
        mensaje = rs[-1]["mensaje"]
        if regla["clase"] == "permiso":
            quienes = []
            for q in personas[:5]:
                rol = getattr(self.hechos.get(q), "_campos", {}).get("rol")
                quienes.append(f"{q} ({rol})" if isinstance(rol, str) and rol else q)
            clase = "permiso"
            por_que = (f"{base}; lo {'intentó' if len(personas) == 1 else 'intentaron'} {', '.join(quienes)}"
                       + (" y más" if len(personas) > 5 else ""))
            sugerencia = ("si es parte de su trabajo, falta permitírselo (o que lo pidan a quien sí puede); "
                          "si no, conviene ver por qué lo intentan")
        elif abandonos * 2 >= veces:
            clase = "abandono"
            por_que = (f"{base}; en {abandonos} de {veces} no lo lograron en los {self._ventana():g} "
                       f"minutos siguientes")
            sugerencia = (f"quizá el mensaje («{mensaje}») no dice qué hacer, o la regla es más estricta de "
                          f"lo que el negocio necesita")
        elif caminos and caminos.most_common(1)[0][1] * 2 >= len(resueltos) and caminos.most_common(1)[0][1] >= 2:
            camino, n = caminos.most_common(1)[0]
            clase = "camino"
            por_que = f"{base}; {n} de {len(resueltos)} lo resolvieron haciendo antes {camino}"
            sugerencia = (f"{camino} casi siempre va antes de {acciones[0]}: la página podría ofrecerlo primero, "
                          f"o, si siempre va, el flujo podría hacerlo solo (una consecuencia)")
        elif len(por_propuesta) * 2 >= len(resueltos):
            clase = "propuesta"
            ejemplo = " y luego ".join(por_propuesta[-1]["propuestas"][0]) if por_propuesta[-1]["propuestas"] else ""
            por_que = (f"{base}; {len(por_propuesta)} de {len(resueltos)} se resolvieron con lo que propuso Pacto"
                       + (f" (ej. «{ejemplo}»)" if ejemplo else ""))
            sugerencia = "la regla y su propuesta funcionan; si es siempre la misma, la página podría ofrecerla antes"
        else:
            clase = "frena"
            por_que = f"{base}; {len(resueltos)} lo lograron después, cambiando los datos o con otros pasos"
            sugerencia = "la regla hace su trabajo: no hace falta cambiar nada"
        ejemplos = [r["orden"] for r in reversed(rs) if self._ve_rechazo(r, actor)][:3]
        comun = {"regla": regla["texto"], "acuerdo": regla["acuerdo"], "archivo": regla["archivo"],
                 "linea": regla["linea"], "donde": donde, "veces": veces, "personas": len(personas),
                 "mensaje": mensaje, "ejemplos": list(dict.fromkeys(ejemplos))}
        salida = [{"clase": clase, "titulo": self._TITULOS_LECTURAS[clase], **comun,
                   "por_que": por_que, "sugerencia": sugerencia}]
        con_propuesta = [r for r in rs if r["propuestas"]]
        if len(con_propuesta) >= self.MINIMO_RECHAZOS and len(por_propuesta) * 5 <= len(con_propuesta):
            ejemplo = " y luego ".join(con_propuesta[-1]["propuestas"][0])
            salida.append({"clase": "propuesta_ignorada", "titulo": self._TITULOS_LECTURAS["propuesta_ignorada"],
                           **comun, "por_que": (f"en {len(con_propuesta)} de estos rechazos Pacto propuso otra forma "
                                                f"(ej. «{ejemplo}») y la usaron {len(por_propuesta)}"),
                           "sugerencia": ("la propuesta no ayuda aquí: quizá cambia un dato que no se debe cambiar "
                                          "(un conteo, una medida)")})
        return salida

    def _ve_rechazo(self, r, actor):
        """¿Puede ese usuario ver la orden de ejemplo? Solo si ve todos los hechos que nombra."""
        if not actor:
            return True
        return all(h in self.hechos and self.puede_ver(self.hechos[h], actor) for h in r["hechos"])

    def rechazos(self):
        lecturas = self.lecturas_de_rechazos()
        if not lecturas:
            n = len(self._rechazos())
            print(f"Todavía no hay nada que aprender: hacen falta al menos {self.MINIMO_RECHAZOS} rechazos de una "
                  f"misma regla en los últimos {self.DIAS_RECHAZOS} días (hay {n} anotado{'' if n == 1 else 's'}).")
            return
        print(f"◎ Lo que Pacto aprendió de los rechazos (últimos {self.DIAS_RECHAZOS} días):")
        for i, x in enumerate(lecturas, 1):
            print(f"  {i}. {x['titulo']}: «{x['regla']}» ({x['donde']})")
            print(f"     Por qué: {x['por_que']}.")
            print(f"     Qué hacer: {x['sugerencia']}.")
            if x["ejemplos"]:
                print(f"     Ej.: {', '.join(x['ejemplos'])}")
        print("  (Son conjeturas a partir de lo que pasó después de cada rechazo: Pacto no cambia nada.)")

    def avisos_de_rechazos(self):
        """La vuelta diaria del servidor: un aviso si aprendió algo que no había avisado (sin las
        reglas que solo "hacen su trabajo")."""
        if not any(x.accion == ("descubrir", None) for x in self.permisos):
            return []
        claves = [f"{x['clase']}|{x['acuerdo']}|{x['linea']}|{x['regla']}" for x in self.lecturas_de_rechazos()
                  if x["clase"] != "frena"]
        if not hasattr(self, "_aprendidos"):
            filas = self._en_memoria(None, ("SELECT valor FROM _pacto WHERE clave = 'aprendidos'", ()))
            self._aprendidos = set(json.loads(filas[0][0])) if filas else set()
        nuevas = [c for c in claves if c not in self._aprendidos]
        if not nuevas:
            return []
        self._aprendidos.update(nuevas)
        self._en_memoria([("DELETE FROM _pacto WHERE clave = 'aprendidos'", ()),
                          ("INSERT INTO _pacto VALUES ('aprendidos', ?)",
                           (json.dumps(sorted(self._aprendidos), ensure_ascii=False),))])
        texto = (f"Pacto aprendió {len(nuevas)} cosa(s) de las órdenes rechazadas: reglas que frenan seguido "
                 f"y cómo se resuelven.")
        return self._avisos_para_descubridores(texto, "rechazos")

    def _casi(self, tipo, todos, declaradas, globales):
        """Lo que se cumple en casi todos: a lo más 3 hechos (y 1 de cada 10) no lo cumplen."""
        n = len(todos)
        if n < 2 * self.MINIMO_DESCUBRIR:
            return []
        limite = min(3, n // 10)
        salida = []
        datos = self._datos_para_descubrir(tipo)
        for c, _ in datos:
            vals = [o._campos.get(c, _FALTA) for o in todos]
            if sum(_es_numero(v) for v in vals) >= n - limite and any(_es_numero(v) and v > 0 for v in vals):
                r, forma, arreglo = f"{tipo}.{c} >= 0", "limite", f"{tipo}.{c} pasa a 0 donde {tipo}.{c} < 0"
            elif (tipo, c) not in self._estados and sum(isinstance(v, str) for v in vals) == n:
                r, forma, arreglo = self._llenos(tipo, [c]), "llenos", f'{tipo}.{c} pasa a "..." donde {tipo}.{c} == ""'
            else:
                continue
            if r in globales or r in declaradas or f"{tipo}.{c} > 0" in globales:
                continue
            si, no = self._cumplen(tipo, todos, r)
            if not 0 < len(no) <= limite:
                continue
            x = self._explicar_hallazgo(tipo, si, si, None, {"base": r, "forma": forma, "datos": (c,)})
            if x is None:
                continue
            nombres = [o._nombre for o in no]
            antes = (f"primero corrige {' y '.join(nombres) if len(nombres) <= 2 else ', '.join(nombres)} (con la regla "
                     f"y esos datos, Pacto no abriría la memoria), o agrega una migración que los arregle: "
                     f"«{arreglo}»")
            salida.append({"regla": f"siempre cada {r}", "tipo": tipo, "cumplen": len(si), "total": n,
                           "no_cumplen": nombres, "por_que": f"lo cumplen {len(si)} de {n}; no lo cumplen: "
                           f"{', '.join(nombres)}", "evita": x["evita"], "antes": antes})
        return salida

    # ---------- leer datos ----------
    def listar(self, tipo, condicion):
        if tipo not in self.tipos:
            raise ErrorPacto(f'no existe el tipo "{tipo}"')
        grupo = self.instancias(tipo)
        if condicion:
            grupo = [i for i in grupo if self.evaluar(condicion, None, {tipo: i})]
        print(f"{tipo}: {len(grupo)} encontrado(s)")
        if not grupo:
            return
        t = self.tipos[tipo]
        columnas = t["campos"] + [c for c in dict.fromkeys(
            d.objetivo[1] for d in self.derivados if d.objetivo[0] == tipo) if c not in t["campos"]]
        filas = [("", *columnas)] + [(i._nombre, *[_celda(i._campos.get(c)) for c in columnas]) for i in grupo]
        print(tabla(filas))

    def mostrar(self, texto):
        if texto in self.tipos:
            return self.listar(texto, None)
        valor = self.evaluar(texto, None)
        if isinstance(valor, Objeto):
            print(valor._nombre + (f" ({valor._tipo})" if valor._tipo else ""))
            print(tabla([(k, formato(v)) for k, v in valor._campos.items()]))
        else:
            print(formato(valor))

    # ---------- órdenes ----------
    def ejecutar_comando(self, n, t):
        self.al_reloj()
        try:
            self._comando(t)
        except ErrorPacto as e:
            mensaje = str(e)
            raise ErrorPacto(mensaje if mensaje.startswith("línea") else _en(n) + mensaje) from None

    def _comando(self, t):
        if m := re.fullmatch(r"poner clave\s+(\w+)", t):
            if self._dato_clave(m.group(1))[0] is None:
                raise ErrorPacto(f'"{m.group(1)}" no existe o su tipo no tiene un dato secreto')
            clave = _pedir_clave(f"Clave nueva para {m.group(1)}: ")
            if clave != _pedir_clave("Repítela: "):
                raise ErrorPacto("las dos claves no son iguales; no se cambió nada")
            self.ejecutar_accion(*self.accion_poner_clave(m.group(1), clave))
        elif m := re.fullmatch(r"entrar\s+(\S+)", t):
            quien = self.quien_entra(m.group(1)) or m.group(1)
            if self.comprobar_clave(quien, _pedir_clave(f"Clave de {m.group(1)}: ")):
                if motivo := self.no_puede_entrar(quien):
                    raise ErrorPacto(f"{quien} no puede entrar: {motivo}")
                self.actor = quien
                print(f"Entraste como {quien}.")
            else:
                raise ErrorPacto("usuario o clave incorrectos")
        elif t == "salidas":
            self.mostrar_salidas()
        elif t == "reintentar salidas":
            self.reintentar_salidas()
        elif m := re.fullmatch(r"historial(?:\s+(\d+))?", t):
            self.mostrar_historial(int(m.group(1) or 20))
        elif re.fullmatch(r"salir de la sesi[oó]n", t):
            if not getattr(self, "actor", None):
                raise ErrorPacto("no hay ninguna sesión abierta")
            print(f"Saliste de la sesión de {self.actor}.")
            self.actor = None
        elif re.fullmatch(r"por qu[eé]\s+se\s+rechaz[oó]", t, re.IGNORECASE):
            self.por_que_se_rechazo()
        elif m := re.fullmatch(r"por qu[eé]\s+(.+)", t, re.IGNORECASE):
            self.por_que(m.group(1))
        elif m := re.fullmatch(r"qu[eé] pasa si\s+(.+)", t, re.IGNORECASE):
            accion = self._accion(m.group(1))
            if not accion:
                raise ErrorPacto('después de "qué pasa si" va una orden: un suceso(...), crear, cambiar o eliminar')
            self.ejecutar_accion(*accion, simular=True)
        elif m := re.fullmatch(
                r"lograr\s+(.+?)(?:\s+sin\s+(\w+(?:\s*,\s*\w+)*))?(?:\s+en\s+(\d+)\s+pasos?)?", t):
            excluidos = [e.strip() for e in (m.group(2) or "").split(",") if e.strip()]
            self.lograr(m.group(1), excluidos, int(m.group(3) or 3))
        elif t == "aplicar plan":
            self.aplicar_plan()
        elif m := re.fullmatch(r"descubrir(?:\s+(\w+))?", t):
            self.descubrir(m.group(1))
        elif t == "rechazos":
            self.rechazos()
        elif t == "reglamento":
            print(self.reglamento(), end="")
        elif m := re.fullmatch(r"aplicar\s+propuesta(?:\s+(\d+))?", t):
            self.aplicar_propuesta(int(m.group(1) or 1))
        elif m := re.fullmatch(r"listar\s+(\w+)(?:\s+donde\s+(.+))?", t):
            self.listar(m.group(1), m.group(2))
        elif m := re.fullmatch(r"mostrar\s+(.+)", t):
            self.mostrar(m.group(1).strip())
        elif accion := self._accion(t):
            self.ejecutar_accion(*accion)
        else:
            raise ErrorPacto("no entiendo esta orden")

    # ---------- reglamento ("reglamento") ----------
    def reglamento(self):
        """El reglamento del programa en español, para quien no programa (en Markdown). Sale solo de
        lo que el programa declara: permisos por rol, reglas, condiciones, estados, consecuencias,
        avisos y quién ve qué, con los mensajes de "si no" y de dónde sale cada frase. No inventa:
        una regla sin mensaje se muestra como se escribió."""
        salida = ["# Reglamento", "",
                  f"Lo escribió Pacto {VERSION} con las reglas del programa. Cada frase sale de una "
                  "regla, y entre paréntesis dice de dónde. Si cambia el programa, cambia el reglamento."]
        for titulo, lineas in self._partes_del_reglamento():
            if lineas:
                salida += ["", f"## {titulo}", ""] + lineas
        return "\n".join(salida) + "\n"

    def _partes_del_reglamento(self):
        permisos = [x for x in self.permisos if x.usa_actor and x.accion[0] != "ver"]
        condiciones = [x for x in self.permisos if not x.usa_actor and x.condicion.strip() != "falso"]
        a_mano = [x for x in self.permisos if not x.usa_actor and x.condicion.strip() == "falso"]
        ver = [x for x in self.permisos if x.accion[0] == "ver"]
        return [("Lo que puede hacer cada persona", self._reglamento_roles(permisos)),
                ("Lo que siempre se cumple", self._reglamento_reglas()),
                ("Cuándo se rechaza cada acción", self._reglamento_condiciones(condiciones)),
                ("Lo que nadie hace a mano", _sin_repetir(
                    [(self._mensaje(x, f"Nadie puede {_accion_legible(x.accion)}."), x.linea) for x in a_mano])),
                ("Cómo avanza cada cosa", self._reglamento_estados()),
                ("Lo que pasa solo", self._reglamento_solo()),
                ("Quién se entera de qué", self._reglamento_avisos()),
                ("Quién ve qué", self._reglamento_ver(ver))]

    @staticmethod
    def _mensaje(x, otro=None):
        if x.mensaje:
            return x.mensaje[:1].upper() + x.mensaje[1:] + ("" if x.mensaje.endswith((".", "!", "?")) else ".")
        return otro or f"Solo si {x.condicion}."

    def _roles_de(self, condicion, universo):
        """Lee una condición de permiso por partes unidas con "o". Cada parte da
        ("rol", roles, limpia) si pide un valor de un dato de actor (limpia: no pide nada más),
        ("suyo", None, True) si es "x == actor", o ("otro", texto, False)."""
        salida = []
        for parte in _separar(condicion, "o"):
            parte = _sin_parentesis(parte)
            roles, resto = None, []
            for trozo in _separar(parte, "y"):
                trozo = _sin_parentesis(trozo)
                if m := re.fullmatch(r'actor\.(\w+)\s*==\s*"([^"]*)"', trozo):
                    valores = {m.group(2)}
                elif m := re.fullmatch(r"actor\.(\w+)\s+en\s+\[(.*)\]", trozo):
                    valores = set(re.findall(r'"([^"]*)"', m.group(2)))
                elif m := re.fullmatch(r'actor\.(\w+)\s*!=\s*"([^"]*)"', trozo):
                    valores = universo.get(m.group(1), set()) - {m.group(2)}
                else:
                    resto.append(trozo)
                    continue
                roles = valores if roles is None else roles & valores
            if roles is not None:
                salida.append(("rol", roles, not resto))
            elif re.fullmatch(r"[\w.]+\s*==\s*actor|actor\s*==\s*[\w.]+", parte):
                salida.append(("suyo", None, True))
            else:
                salida.append(("otro", parte, False))
        return salida

    def _universo_de_roles(self):
        """Los valores que los permisos comparan con cada dato de actor (rol -> {"admin", ...})."""
        universo = {}
        for x in self.permisos:
            for dato, valor in re.findall(r'actor\.(\w+)\s*==\s*"([^"]*)"', x.condicion):
                universo.setdefault(dato, set()).add(valor)
            for dato, lista in re.findall(r"actor\.(\w+)\s+en\s+\[(.*?)\]", x.condicion):
                universo.setdefault(dato, set()).update(re.findall(r'"([^"]*)"', lista))
        return universo

    def _reglamento_roles(self, permisos):
        if not permisos:
            return []
        universo = self._universo_de_roles()
        libres, con_condicion, suyo, otros, lineas = {}, {}, [], [], []
        for x in permisos:
            nombre = _accion_legible(x.accion)
            lineas.append(x.linea)
            for clase, roles, limpia in self._roles_de(x.condicion, universo):
                if clase == "rol":
                    for rol in roles:
                        destino = libres if limpia else con_condicion
                        destino.setdefault(rol, {}).setdefault(nombre, self._mensaje(x))
                elif clase == "suyo":
                    suyo.append((nombre, self._mensaje(x) if x.mensaje else ""))
                else:
                    otros.append(f"- {nombre[:1].upper() + nombre[1:]}: {self._mensaje(x)} {_de(x.linea)}")
        salida = []
        if self.hay_claves():
            salida += ["Lo que no aparece aquí, nadie lo puede hacer al entrar con su usuario.", ""]
        orden = sorted(set(libres) | set(con_condicion), key=lambda r: (-len(libres.get(r, {})), r))
        for rol in orden:
            salida.append(f"**{rol[:1].upper() + rol[1:]}**")
            if libres.get(rol):
                salida.append("- Puede: " + ", ".join(libres[rol]) + ".")
            por_mensaje = {}
            for nombre, mensaje in con_condicion.get(rol, {}).items():
                if nombre not in libres.get(rol, {}):
                    por_mensaje.setdefault(mensaje, []).append(nombre)
            for mensaje, nombres in por_mensaje.items():
                salida.append(f"- Con condiciones: {', '.join(nombres)} («{mensaje.rstrip('.')}»).")
            salida.append("")
        if suyo:
            por_mensaje = {}
            for nombre, mensaje in suyo:
                por_mensaje.setdefault(mensaje, []).append(nombre)
            salida += ["**Cada uno, sobre lo suyo**"] + [
                f"- {_titulo(', '.join(dict.fromkeys(n)))}" + (f" («{m.rstrip('.')}»)." if m else ".")
                for m, n in por_mensaje.items()] + [""]
        if otros:
            salida += ["**Otras reglas**"] + otros + [""]
        return salida + [f"Sale de: {_fuentes(lineas)}."]

    def _reglamento_reglas(self):
        grupos = {}
        for r in self.restricciones:
            if r.cruce:  # como en "es único", el mensaje suele ser el error: se dice la regla
                tipo, inicio, fin, grupo = r.cruce
                texto = (f"{_titulo(tipo)}: dos no se cruzan en el tiempo (de «{_legible(inicio)}» a «{_legible(fin)}»)"
                         + (" si tienen " + " y ".join(f"el mismo «{_legible(c)}»" for c in grupo) if grupo else ""))
                texto += f" (solo entre los que cumplen: {r.unico_cuando})." if r.unico_cuando else "."
            elif r.unico:  # su mensaje suele ser el error ("ya hay uno con ese correo"): se dice la regla
                tipo, datos = r.unico
                texto = (f"{_titulo(tipo)}: «{_legible(datos[0])}» no se repite" if len(datos) == 1 else
                         f"{_titulo(tipo)}: {_o([f'«{_legible(d)}»' for d in datos], ya=True).replace(' o ', ' y ')}"
                         " juntos no se repiten")
                texto += f" (solo entre los que cumplen: {r.unico_cuando})." if r.unico_cuando else "."
            else:
                texto = self._mensaje(r, f"Siempre: {r.texto}.")
            grupos.setdefault(r.acuerdo, []).append(f"- {texto} {_de(r.linea)}")
        salida = []
        for acuerdo, lineas in grupos.items():
            salida += [f"**{_titulo(acuerdo)}**"] + lineas + [""]
        return salida[:-1]

    def _reglamento_condiciones(self, condiciones):
        grupos = {}
        for x in condiciones:
            grupos.setdefault(_accion_legible(x.accion), []).append(f"«{self._mensaje(x).rstrip('.')}» {_de(x.linea)}")
        return [f"- {_titulo(a)}: " + "; ".join(m) + "." for a, m in grupos.items()]

    def _reglamento_estados(self):
        grupos = {}
        for x in self.transiciones:
            if x.declarada:
                grupos.setdefault((x.tipo, x.dato), []).append(x)
        salida = []
        for (tipo, dato), saltos in grupos.items():
            iniciales = self._iniciales.get((tipo, dato))
            if iniciales is None and tipo in self.tipos and dato in self.tipos[tipo]["defectos"]:
                iniciales = [self.tipos[tipo]["defectos"][dato]]
            partes = [f"empieza en {_o(iniciales)}"] if iniciales else []
            desde = {}
            for x in saltos:
                a = _valor(x.hacia) + (f" (con condición: «{self._mensaje(x).rstrip('.')}»)" if x.condicion else "")
                desde.setdefault(_valor(x.desde), []).append(a)
            partes += [f"de {d} pasa a {_o(a, ya=True)}" for d, a in desde.items()]
            salida.append(f"- **{_titulo(tipo)}** ({_legible(dato)}): " + "; ".join(partes)
                          + f". {_de(saltos[0].linea)}")
        if salida:
            salida.append("")
            salida.append("Cualquier otro cambio de estado se rechaza.")
        return salida

    def _reglamento_solo(self):
        salida = []
        for x in self.consecuencias:
            cuando = (f"su {x.ref} queda con {_legible(x.ref_dato)} {_valor(x.disparo)}" if x.ref else
                      f"queda con {_legible(x.ref_dato)} {_valor(x.disparo)}")
            texto = f"**{_titulo(x.tipo)}**: cuando {cuando}, " + _poner(x.dato, x.valor, x.expresion)
            if x.condicion:
                texto += f" (solo si {x.condicion})"
            salida.append(f"- {texto}. {_de(x.linea)}")
        for x in self.al_llegar:
            texto = f"**{_titulo(x.tipo)}**: cuando llega {x.momento}, " + _poner(x.dato, x.valor, x.expresion)
            if x.condicion:
                texto += f" (solo si {x.condicion})"
            salida.append(f"- {texto}. {_de(x.linea)}")
        for (tipo, dato), (efecto, linea, _) in self._al_eliminar.items():
            queda = "se elimina también" if efecto == "se elimina" else "ese dato queda vacío"
            salida.append(f"- **{_titulo(tipo)}**: si se elimina su {_legible(dato)}, {queda}. {_de(linea)}")
        if self.tipos:
            salida.append("- " + ("Fuera de eso, no" if salida else "No") + " se puede eliminar algo que otro usa.")
        return salida

    def _reglamento_avisos(self):
        salida = []
        for a in self.reglas_de_aviso:
            if a.disparo[0] == "crea":
                cuando = "se crea"
            else:
                cuando = f"queda con {_legible(a.disparo[1])} {_valor(a.disparo[2])}"
            if a.cada:
                m = re.fullmatch(rf'{a.cada}\.(\w+)\s*==\s*"([^"]*)"', (a.cada_donde or "").strip())
                destino = (f"cada {a.cada} con {_legible(m.group(1))} «{m.group(2)}»" if m else
                           f"cada {a.cada}" + (f" donde {a.cada_donde}" if a.cada_donde else ""))
            else:
                m = re.fullmatch(rf"{a.tipo}\.(\w+)", a.destino.strip())
                destino = f"su {_legible(m.group(1))}" if m else a.destino
            salida.append(f"- **{_titulo(a.tipo)}**: cuando {cuando}, avisa a {destino}: "
                          f"«{_texto_de_aviso(a.texto)}». {_de(a.linea)}")
        return salida

    def _reglamento_ver(self, ver):
        universo = self._universo_de_roles()
        salida = []
        for x in ver:
            _, tipo, dato = x.accion
            que = f"**{_titulo(tipo)}**" + (f" («{_legible(dato)}»)" if dato else "")
            roles, resto = set(), []
            for parte in _separar(x.condicion, "o"):  # los roles sin más condición, y el resto como se escribió
                clase, valores, limpia = self._roles_de(parte, universo)[0]
                if clase == "rol" and limpia:
                    roles |= valores
                else:
                    resto.append(parte.strip())
            roles = sorted(roles)
            texto = "solo lo ve " + "; también ".join(
                ([_o(roles, comillas=False)] if roles else [])
                + ([f"quien cumple: {' o '.join(resto)}"] if resto else []))
            salida.append(f"- {que}: {texto}. {_de(x.linea)}")
        return salida

    def ayuda(self, archivo=None):
        """Ayuda armada con los tipos, hechos, sucesos y acuerdos del programa cargado."""
        print(f"\nModo interactivo de {archivo}" if archivo else "\nModo interactivo")
        fijos = [o for o in self.hechos.values() if o._tipo is None]

        if self.tipos:
            print("\nTipos (moldes):")
            for nombre, t in self.tipos.items():
                datos = [c if c not in t["defectos"] else
                         f"{c}={t['al_crear'][c][0]}" if c in t["al_crear"] else f"{c}={formato(t['defectos'][c])}"
                         for c in t["campos"]]
                # una clave no va en el ejemplo: en la terminal se pone con "poner clave", que no la muestra
                obligatorios = [c for c in t["campos"] if c not in t["defectos"] and c not in t["secretos"]]
                ejemplo = ", ".join(f"{c}=..." for c in obligatorios)
                filas = [(nombre, "datos: " + ", ".join(datos)), ("", f"crear {nombre} {nombre}1({ejemplo})")]
                if t["secretos"]:
                    filas.append(("", f"poner clave {nombre}1    (pide la clave sin mostrarla)"))
                print(tabla(filas))

        if fijos:
            print("\nHechos:")
            print(tabla([(o._nombre, "datos: " + ", ".join(o._campos)) for o in fijos]))

        if self.sucesos:
            print("\nSucesos:")
            for nombre, (_, params, tipos) in self.sucesos.items():
                datos = [f"{p}: {t}" if t in self.tipos else p for p, t in zip(params, tipos)]
                print(f"    {nombre}({', '.join(datos)})")

        if self.extensiones:
            print("\nFunciones de extensiones (deben dar siempre lo mismo con los mismos datos):")
            print(tabla([(repr(x), (x.ayuda + " " if x.ayuda else "") + f"({x.archivo})")
                         for x in self.extensiones.values()]))

        filas = {}
        for r in self.restricciones:
            texto = r.mensaje or f"siempre {r.texto}"
            filas[r.acuerdo] = f"{filas[r.acuerdo]}; {texto}" if r.acuerdo in filas else texto
        calculos = {}
        for d in self.derivados:
            calculos.setdefault(d.acuerdo, []).append(".".join(d.objetivo))
        for acuerdo, objetivos in calculos.items():
            texto = "calcula " + ", ".join(objetivos)
            filas[acuerdo] = f"{filas[acuerdo]}; {texto}" if acuerdo in filas else texto
        if filas:
            print("\nAcuerdos que Pacto vigila:")
            print(tabla(list(filas.items())))
        if self.avisos:
            print("\nCuentas lentas (funcionan, pero se vuelven lentas con muchos datos):")
            for linea, texto in self.avisos:
                print(f"    línea {linea}: {texto}.")
        if self.transiciones:
            print("\nEstados (cualquier otro salto se rechaza):")
            print(tabla([(f"{x.tipo}.{x.dato}", f"de {formato(x.desde)} a {formato(x.hacia)}"
                          + (f" solo si {x.condicion}" if x.condicion else "")) for x in self.transiciones]))
        if self.consecuencias:
            print("\nConsecuencias (se aplican solas, en la misma orden):")
            print(tabla([(f"{x.tipo}.{x.dato}", f"pasa a {x.texto_valor()} {x.texto_cuando()}")
                          for x in self.consecuencias]))
        if self.codigo_entrada:
            cuando = f" cuando {self.codigo_entrada[0]}" if self.codigo_entrada[0] else ""
            variable = self.codigo_envio[0]
            print(f"\nCódigo al entrar{cuando}: vence en {self.codigo_minutos} min y se envía a {variable}"
                  + ("" if os.environ.get(variable) else "  (la variable no está puesta)"))
        if self.envios:
            print("\nEnvíos de avisos (los manda el servidor, con reintentos; \"salidas\" muestra lo pendiente):")
            print(tabla([(f"avisos de {t}", f"a {v}" + ("" if os.environ.get(v) else "  (la variable no está puesta)"))
                         for t, (v, _, _) in self.envios.items()]))
        if self.al_llegar:
            print("\nAl llegar una hora (las aplica el reloj, una vez por momento):")
            print(tabla([(f"{x.tipo}.{x.dato}", f"pasa a {x.texto_valor()} cuando llega {x.momento}"
                          + (f" solo si {x.condicion}" if x.condicion else "")) for x in self.al_llegar]))
        if self._al_eliminar:
            print("\nAl eliminar algo que otros usan (si no está aquí, no se deja eliminar):")
            print(tabla([(f"{tipo}.{dato}", efecto if efecto == "se vacía" else "se elimina también")
                         for (tipo, dato), (efecto, _, _) in self._al_eliminar.items()]))
        if self.migraciones:
            print("\nMigraciones (se aplican una sola vez al abrir la memoria, si todo se cumple después):")
            nombres = {"renombrar": "ahora se llama", "poner": "pasa a", "descartar": "se descarta"}
            print(tabla([(f'"{m.nombre}"', "; ".join(f"{t}.{d} {nombres[c]}" for c, t, d, _, _ in m.pasos))
                         for m in self.migraciones]))
        if self.reglas_de_aviso:
            print("\nAvisos (al aceptar una orden, a quién le importa lo que pasó):")
            print(tabla([(f"a {a.texto_destino()}", f"{a.texto_cuando()}: {a.texto}") for a in self.reglas_de_aviso]))
        condiciones = [x for x in self.permisos if not x.usa_actor]
        if condiciones:
            print("\nCondiciones de las acciones (se revisan siempre):")
            print(tabla([(x.texto_accion(), f"solo si {x.condicion}") for x in condiciones]))
        permisos = [x for x in self.permisos if x.usa_actor]
        if permisos:
            print('\nPermisos ("actor" es quien da la orden; se revisan al entrar con un usuario):')
            print(tabla([(x.texto_accion(), f"solo si {x.condicion}") for x in permisos]))
        if sin_regla := self.sin_regla_al_entrar():
            print("\nSin regla: nadie que entró con un usuario lo puede hacer (lo que no se declara, no se permite):")
            print(tabla([(molde, ", ".join(acciones)) for molde, acciones in sin_regla]))

        # Órdenes, con nombres reales del programa cuando los hay
        tipo = next(iter(self.tipos), None)
        fijo = fijos[0] if fijos else None
        nombres_fijos = {o._nombre for o in fijos}
        explicable = next((".".join(d.objetivo) for d in self.derivados if d.objetivo[0] in nombres_fijos), None)
        if not explicable and fijo and fijo._campos:
            explicable = f"{fijo._nombre}.{next(iter(fijo._campos))}"
        ordenes = []
        if self.sucesos:
            ordenes.append(("suceso(datos)", "aplica un suceso de la lista"))
        if tipo:
            ordenes += [(f"listar {tipo} [donde condición]", f"muestra los de tipo {tipo}"),
                        ("eliminar nombre", "elimina un hecho creado")]
        if fijo and fijo._campos:
            ordenes.append((f"cambiar {fijo._nombre}.{next(iter(fijo._campos))} = valor", "cambia un dato"))
        if fijo:
            ordenes.append((f"mostrar {fijo._nombre}", "muestra un hecho y sus datos"))
        if explicable:
            ordenes.append((f"por qué {explicable}", "explica de dónde sale un valor"))
        if self.hay_claves():
            con = " o ".join(["nombre"] + [d for _, d in self.datos_para_entrar()])
            ordenes += [(f"entrar {con}", "usa los permisos de ese usuario"),
                        ("salir de la sesión", "vuelve a ser el dueño (sin permisos)")]
        ordenes += [("qué pasa si <orden>", "simula sin cambiar nada"),
                    ("por qué se rechazó", "la última orden rechazada, con los valores de ese momento"),
                    ("lograr condición", "busca un plan para cumplir una meta"),
                    ("aplicar plan", "aplica el último plan"),
                    ("aplicar propuesta [N]", "hace lo que Pacto propuso al rechazar un suceso"),
                    ("descubrir [tipo]", "reglas que tus datos cumplen y el programa no declara"),
                    ("rechazos", "lo que Pacto aprendió de las órdenes rechazadas"),
                    ("reglamento", "las reglas del programa en español, para quien no programa"),
                    ("historial [N]", "las últimas órdenes: quién y cuándo"),
                    ("ayuda", "muestra esta ayuda"),
                    ("salir", "termina")]
        print("\nÓrdenes:")
        print(tabla(ordenes))

    def interactivo(self, archivo=None):
        self.ayuda(archivo)
        while True:
            try:
                quien = getattr(self, "actor", None)
                t = quitar_comentario(input(f"pacto ({quien})> " if quien else "pacto> ")).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not t:
                continue
            if t == "salir":
                break
            if t == "ayuda":
                self.ayuda(archivo)
                continue
            try:
                self.ejecutar_comando(None, t)
            except ErrorPacto as e:
                print(f"Error: {e}")


# ---------- modo servidor ----------
# Una API JSON para que una página web (por ejemplo, hecha con signals-starter-kit) use el
# programa. Usa solo la biblioteca estándar. Atiende una petición a la vez: Pacto guarda todo
# en memoria y la memoria SQLite admite un solo escritor.
#   GET  /api/esquema                    tipos, hechos, sucesos y acuerdos
#   GET  /api/tipos/<tipo>               los hechos de ese tipo
#   GET  /api/hechos/<nombre>            un hecho y sus datos
#   GET  /api/por-que/<hecho>/<dato>     de dónde sale un valor
#   POST /api/orden    {"orden": "..."}  ejecuta un suceso, crear, cambiar o eliminar
#   POST /api/simular  {"orden": "..."}  como "qué pasa si": no cambia nada
#   POST /api/entrar   {"usuario", "clave"}  da un pase (si el programa tiene datos secretos)
#   POST /api/salir    cierra la sesión del pase
#   GET  /api/sesion   quién está dentro
#   GET  /api/historial?n=50   las últimas órdenes aceptadas: quién, cuándo, qué cambió
#   GET  /api/descubrir        reglas que los datos cumplen y el programa no declara ("siempre descubrir")
#   GET  /api/rechazos         lo que Pacto aprendió de las órdenes rechazadas (mismo permiso)
#   GET  /api/novedades[?pase=..]  conexión abierta (Server-Sent Events): los hechos que cambian
#                                   y que el usuario puede ver ("hecho", "fuera") y sus avisos
# Si algún tipo tiene un dato "secreta", todo lo de /api (menos entrar) pide el pase en la
# cabecera "Authorization: Bearer <pase>". El pase dura DURACION_PASE y deja de valer si
# cambia la clave o se elimina el usuario. Tras INTENTOS_MAXIMOS fallos de un usuario desde
# una dirección, ese usuario espera en esa dirección; tras INTENTOS_POR_DIRECCION fallos de una
# dirección (con cualquier usuario), esa dirección espera. Los fallos cuentan durante
# ESPERA_TRAS_FALLOS segundos. Detrás de un proxy (Railway), PACTO_DETRAS_DE_PROXY=1 toma la
# dirección del visitante de X-Real-IP o X-Forwarded-For; sin eso, esas cabeceras no se creen.
# Una conexión que no termina de mandar su pedido se corta a los TIEMPO_DE_ESPERA segundos.
# Con --estaticos carpeta, todo lo demás se sirve desde esa carpeta (la página construida);
# una dirección que no es un archivo devuelve index.html (para el router de la página).
MAXIMO_CUERPO = 64 * 1024
DURACION_PASE = 12 * 3600
INTENTOS_MAXIMOS = 5
ESPERA_TRAS_FALLOS = 60
INTENTOS_POR_DIRECCION = 20
INTENTOS_DE_CODIGO = 5     # fallos que anulan un código de entrada
TIEMPO_DE_ESPERA = 30
RELOJ = 60                 # lo más que duerme el reloj del servidor entre dos miradas (segundos)
DESCUBRIR_CADA = 24 * 3600  # cada cuánto el servidor busca reglas nuevas en los datos (con "siempre descubrir")
LATIDO = 20                # cada cuánto la conexión de novedades manda una señal (segundos)
TAMANO_BUZON = 500         # novedades que se guardan por pase, para quien se reconecta
CONEXIONES_POR_PASE = 5    # pestañas abiertas con novedades, por pase
MAXIMO_NOVEDADES = 500     # conexiones de novedades abiertas en total
DURACION_BOLETO = 30       # segundos que vale un boleto para abrir las novedades (se usa una vez)
BOLETOS_POR_PASE = 10      # boletos sin usar que puede tener un pase a la vez
MAXIMO_CONEXIONES = 600    # conexiones abiertas a la vez en todo el servidor (las demás se cierran)
PEDIDOS_POR_DIRECCION = 60 # pedidos a la vez desde una misma dirección (si no, 429)


def servir(p, archivo, anfitrion, puerto, estaticos=None, origen=None):
    import http.server
    import mimetypes
    import queue
    import threading
    from collections import deque
    from urllib.parse import parse_qs, unquote, urlparse
    # Una o varias direcciones separadas por comas (una app móvil con Capacitor llama desde
    # https://localhost en Android y capacitor://localhost en iOS). Se responde con la que pidió.
    origenes = {o.strip().rstrip("/") for o in (origen or "").split(",") if o.strip()}

    import secrets

    # Atiende muchas conexiones a la vez (cada página deja abierta la de novedades), pero Pacto
    # hace una cosa a la vez: todo lo que toca "p" o las sesiones va dentro del candado.
    candado = threading.RLock()
    latido = float(os.environ.get("PACTO_LATIDO") or LATIDO)
    # Cada pase se identifica por su llave (sha256 del pase; "" sin claves): es lo que se guarda en
    # la memoria, así al arrancar se retoman los pases y sus avisos.
    oyentes = {}   # llave -> [colas de las conexiones abiertas de novedades]
    buzones = {}   # llave -> deque de (n°, evento, datos): para quien se reconecta
    numeros = {}   # llave -> último n° de evento de ese pase
    perdido = {}   # llave -> n°: quien pide desde antes de ese n° perdió algo (recibe "reinicio")
    vistos = {}    # llave -> nombres de los hechos que ese pase vio (para avisar si deja de verlos)
    retomados = set()  # llaves retomadas de la memoria al arrancar: no se sabe qué vieron antes

    carpeta = os.path.realpath(estaticos) if estaticos else None
    con_claves = p.hay_claves()
    sesiones = {}  # llave -> (usuario, huella de su clave al entrar, vence)
    boletos = {}   # boleto -> (llave, vence): abre las novedades una vez, sin poner el pase en la dirección
    fallos = {}    # (usuario existente, dirección) -> (intentos fallidos, bloqueado hasta, último fallo)
    fallos_dir = {}  # dirección -> (intentos fallidos, bloqueado hasta, último fallo)
    retos = {}     # reto -> (usuario, huella de su clave, huella del código, vence, fallos): entrar con código
    sal_retos = secrets.token_bytes(32)  # los códigos se guardan como HMAC con esta sal, solo en este proceso
    detras_de_proxy = os.environ.get("PACTO_DETRAS_DE_PROXY") == "1"
    espera = float(os.environ.get("PACTO_TIEMPO_DE_ESPERA") or TIEMPO_DE_ESPERA)
    # Tope de conexiones: en todo el servidor (al aceptarlas) y por dirección (con su pedido leído)
    maximo_conexiones = int(os.environ.get("PACTO_MAXIMO_CONEXIONES") or MAXIMO_CONEXIONES)
    por_direccion = int(os.environ.get("PACTO_PEDIDOS_POR_DIRECCION") or PEDIDOS_POR_DIRECCION)
    abiertas = threading.BoundedSemaphore(maximo_conexiones)
    candado_conteo = threading.Lock()  # aparte del candado de Pacto: contar no espera a una orden
    en_curso = {}  # dirección -> pedidos que se están atendiendo

    def bloqueado(registro, clave, ahora):
        """Segundos que faltan para poder volver a intentar (0 si se puede)."""
        return max(0, registro.get(clave, (0, 0, 0))[1] - ahora)

    def anotar_fallo(registro, clave, maximo, ahora):
        intentos, _, ultimo = registro.get(clave, (0, 0, 0))
        if ahora - ultimo > ESPERA_TRAS_FALLOS:  # los fallos viejos ya no cuentan
            intentos = 0
        intentos += 1
        registro[clave] = (0, ahora + ESPERA_TRAS_FALLOS, ahora) if intentos >= maximo else (intentos, 0, ahora)

    limpieza = [0]  # cuándo se borraron por última vez los pases vencidos de la base

    def limpiar(ahora):
        """Borra los pases vencidos y los fallos que ya no cuentan, para que no llenen la memoria."""
        for llave in [x for x, (_, _, vence) in sesiones.items() if vence < ahora]:
            del sesiones[llave]
            olvidar(llave)
        if ahora - limpieza[0] > 60:  # en la base, una vez por minuto basta
            limpieza[0] = ahora
            p.borrar_pases_vencidos(ahora)
        for boleto in [b for b, (_, vence) in boletos.items() if vence < ahora]:
            del boletos[boleto]
        for reto in [r for r, x in retos.items() if x[3] < ahora]:
            del retos[reto]
        for registro in (fallos, fallos_dir):
            for clave in [c for c, (_, hasta, ultimo) in registro.items()
                          if hasta < ahora and ahora - ultimo > ESPERA_TRAS_FALLOS]:
                del registro[clave]

    def olvidar(llave):
        for registro in (buzones, numeros, perdido, vistos):
            registro.pop(llave, None)
        retomados.discard(llave)
        for boleto in [b for b, (x, _) in boletos.items() if x == llave]:
            del boletos[boleto]

    def actor_del_pase(llave):
        """El usuario de un pase (None sin claves), o False si el pase ya no vale."""
        if not con_claves:
            return None
        usuario = usuario_de(llave)
        return usuario if usuario else False

    def buzon_de(llave):
        if llave not in buzones:
            buzones[llave] = deque(maxlen=TAMANO_BUZON)
            perdido[llave] = max(numeros.get(llave, 0), int(time.time() * 1000) - 1)
        return buzones[llave]

    def enviar(llave, evento, datos):
        """Numera el evento y lo pone en el buzón del pase y en sus conexiones abiertas. Los n° son
        crecientes y no menores que la hora en milisegundos: así, tras reiniciar el servidor, nunca
        se repite un n° que la página ya recibió."""
        buzon = buzon_de(llave)
        numeros[llave] = n = max(numeros.get(llave, 0) + 1, int(time.time() * 1000))
        if len(buzon) == buzon.maxlen:
            perdido[llave] = buzon[0][0]  # se pierde el más viejo
        buzon.append((n, evento, datos))
        for cola in oyentes.get(llave, ()):
            cola.put((n, evento, datos))
        return n

    def repartir(cambios, avisos):
        """Tras una orden aceptada: a cada pase con novedades, lo que puede ver de lo que cambió
        (el hecho entero, o "fuera" si dejó de verlo) y los avisos que le tocan."""
        if p._salidas:
            despertar.set()
        nombres = list(dict.fromkeys(c["hecho"] for c in cambios))
        guardar = []  # los avisos van también a la memoria: un reinicio no los pierde
        for llave in list(buzones):
            actor = actor_del_pase(llave)
            if actor is False:
                olvidar(llave)
                continue
            vio = vistos.setdefault(llave, set())
            for n in nombres:
                j = p.hecho_para(n, actor)
                if j is not None:
                    vio.add(n)
                    enviar(llave, "hecho", j)
                elif n in vio:
                    vio.discard(n)
                    enviar(llave, "fuera", {"nombre": n})
            for a in avisos:
                if not a.get("error") and p.puede_recibir(a, actor):
                    guardar.append((llave, enviar(llave, "aviso", a), a))
        if guardar and con_claves:
            p.guardar_avisos(guardar, {ll: buzones[ll][0][0] for ll, _, _ in guardar})

    def huella_del_codigo(reto, codigo):
        return hmac.new(sal_retos, f"{reto}:{codigo}".encode(), hashlib.sha256).digest()

    def llave_de(cabecera):
        """La llave del pase de "Authorization: Bearer <pase>" ("" sin claves; None sin pase)."""
        if not con_claves:
            return ""
        pase = cabecera[7:].strip() if cabecera and cabecera.startswith("Bearer ") else ""
        return p.llave_de_pase(pase) if pase else None

    despertar = threading.Event()  # una orden dejó un envío nuevo: el enviador no espera

    def enviar_http(envio, firma):
        """Manda un envío: (True, None) si la dirección respondió 2xx; si no, (False, el motivo)."""
        import urllib.error
        import urllib.request
        url = os.environ.get(envio["variable"])
        if not url:
            return False, f"la variable {envio['variable']} no está puesta"
        cuerpo = envio["cuerpo"].encode("utf-8")
        cabeceras = {"Content-Type": "application/json", "User-Agent": "Pacto", "X-Pacto-Id": envio["id"]}
        if firma:
            cabeceras["X-Pacto-Firma"] = "sha256=" + hmac.new(firma.encode(), cuerpo, hashlib.sha256).hexdigest()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=cuerpo, headers=cabeceras, method="POST"),
                                        timeout=10) as r:
                return 200 <= r.status < 300, None if 200 <= r.status < 300 else f"respondió {r.status}"
        except urllib.error.HTTPError as e:
            return False, f"respondió {e.code}"
        except (urllib.error.URLError, OSError, ValueError) as e:
            return False, f"no se pudo conectar ({getattr(e, 'reason', e)})"

    def enviador():
        """Manda la bandeja de salida: a cada dirección, en orden (el primero pendiente de cada una),
        con reintentos cada vez más espaciados. La red se usa fuera del candado."""
        firma = os.environ.get("PACTO_FIRMA", "")
        escala = float(os.environ.get("PACTO_SALIDAS_ESCALA") or 1)  # las pruebas acortan las esperas
        while True:
            with candado:
                for e in [e for e in p._salidas if e.get("vence", time.time() + 1) < time.time()]:
                    p._salidas.remove(e)  # un código de entrada que no salió a tiempo ya no sirve
                primeros = {}
                for e in p._salidas:
                    if e["estado"] == "pendiente" and e["variable"] not in primeros:
                        primeros[e["variable"]] = e
                listos = [e for e in primeros.values() if e["proximo"] <= time.time()]
                proximo = min((e["proximo"] for e in primeros.values()), default=None)
            for e in listos:
                ok, error = enviar_http(e, firma)
                with candado:
                    p.resultado_de_envio(e, ok, error, escala)
            if listos:
                continue
            espera = 30 if proximo is None else max(0.05, min(30, proximo - time.time()))
            despertar.wait(espera)
            despertar.clear()

    def repartir_reloj():
        """Lo que aplicó el reloj ("cuando llega"), a las novedades, como cualquier orden."""
        hechas, p._llegadas_hechas = p._llegadas_hechas, []
        for h in hechas:
            repartir(h["cambios"], h["avisos"])

    def descubridor():
        """Una vez al día (DESCUBRIR_CADA), Pacto busca en sus datos reglas que no declara y, si
        encuentra algo nuevo, avisa a quien cumple "siempre descubrir solo si ..."."""
        cada = float(os.environ.get("PACTO_DESCUBRIR_CADA") or DESCUBRIR_CADA)
        while True:
            try:
                with candado:
                    avisos = p.avisos_de_descubrir() + p.avisos_de_rechazos()
                    for a in avisos:
                        p._n_aviso += 1
                        a["n"] = p._n_aviso
                    p.buzon.extend(avisos)
                    del p.buzon[:-1000]
                    if avisos:
                        repartir([], avisos)
            except Exception as e:  # no se detiene por un error raro
                print(f"Aviso: descubrir falló: {e}", flush=True)
            time.sleep(cada)

    def reloj_del_servidor():
        """Duerme hasta la próxima hora pendiente ("cuando llega") o RELOJ segundos, y aplica lo que
        llegó. Así lo vencido se aplica aunque nadie dé órdenes."""
        maximo = float(os.environ.get("PACTO_RELOJ") or RELOJ)
        while True:
            proxima = None
            try:
                with candado:
                    p.al_reloj()
                    repartir_reloj()
                    proxima = p.proxima_llegada()
                    ahora = p.entorno["ahora"]
            except Exception as e:  # el reloj no se detiene por un error raro
                print(f"Aviso: el reloj falló: {e}", flush=True)
            espera = maximo
            if proxima is not None:
                espera = min(maximo, max(0.2, (proxima - ahora).total_seconds()))
            time.sleep(espera)

    def usuario_de(llave):
        """El usuario dueño del pase, o None si no vale. Sin claves en el programa, todo abierto."""
        if not con_claves:
            return ""
        sesion = sesiones.get(llave) if llave else None
        if sesion is None:
            return None
        usuario, huella, vence = sesion
        if time.time() > vence or p.huella_de(usuario) != huella or p.no_puede_entrar(usuario):
            del sesiones[llave]
            p.borrar_pase(llave)
            return None
        return usuario

    def usuario_del_pase(cabecera):
        return usuario_de(llave_de(cabecera))

    if con_claves:  # los pases que aún valen y sus avisos, de antes de reiniciar
        for llave, usuario, huella, vence in p.pases_guardados(time.time()):
            sesiones[llave] = (usuario, huella, vence)
            buzon_de(llave)
            retomados.add(llave)
        for llave, n, a in p.avisos_guardados():
            if llave in sesiones:
                buzones[llave].append((n, "aviso", a))
                numeros[llave] = perdido[llave] = max(numeros.get(llave, 0), n)

    class Atender(http.server.BaseHTTPRequestHandler):
        server_version = "Pacto"
        timeout = espera  # una conexión lenta no congela el servidor para siempre

        def _origen_permitido(self):
            """La dirección de la página que llama, si está entre las de --origen; si no, None."""
            pedido = (self.headers.get("Origin") or "").strip().rstrip("/")
            return pedido if pedido in origenes else None

        def _direccion(self):
            """La dirección del visitante. Detrás de un proxy, la que el proxy dice."""
            if detras_de_proxy:
                real = (self.headers.get("X-Real-IP") or "").strip()
                if real:
                    return real
                reenviada = [x.strip() for x in (self.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
                if reenviada:
                    return reenviada[-1]  # la última la agrega el proxy; las anteriores las puede inventar el visitante
            return self.client_address[0]

        def _responder(self, codigo, datos=None, cuerpo=None, tipo="application/json; charset=utf-8"):
            if datos is not None:
                cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if origenes:
                self.send_header("Vary", "Origin")
            if self._origen_permitido():
                self.send_header("Access-Control-Allow-Origin", self._origen_permitido())
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(cuerpo)

        def _error(self, codigo, mensaje):
            self._responder(codigo, {"error": mensaje})

        def do_OPTIONS(self):
            self._responder(204, cuerpo=b"")

        def _usuario(self):
            """El usuario de la petición; si falta el pase, ya respondió 401 y devuelve None."""
            cabecera = self.headers.get("Authorization") or ""
            usuario = usuario_del_pase(cabecera)
            if usuario is None:
                self._responder(401, {"error": "entra con tu usuario y clave", "entrar": True})
            self._pase = llave_de(cabecera) or ""
            return usuario

        def _vio(self, nombres):
            """Anota lo que este pase vio, si tiene novedades abiertas (para el "fuera")."""
            if self._pase in buzones:
                vistos.setdefault(self._pase, set()).update(nombres)

        def _leer_crudo(self):
            """Lee el cuerpo fuera del candado: un cliente lento no detiene a los demás."""
            try:
                largo = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                largo = -1
            if largo < 0 or largo > MAXIMO_CUERPO:
                return None
            return self.rfile.read(largo)

        def _leer_json(self):
            """El cuerpo JSON de la petición, o None si ya respondió con un error."""
            crudo = getattr(self, "_crudo", None)
            if crudo is None:
                self._error(413, "el pedido es demasiado grande o no tiene largo")
                return None
            try:
                pedido = json.loads(crudo.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                self._error(400, 'se esperaba JSON, por ejemplo {"orden": "ampliar_cupo(yoga, 1)"}')
                return None
            if not isinstance(pedido, dict):
                self._error(400, "se esperaba un objeto JSON")
                return None
            return pedido

        def _contar_direccion(self, cuanto):
            direccion = self._direccion()
            with candado_conteo:
                n = en_curso.get(direccion, 0) + cuanto
                if n > 0:
                    en_curso[direccion] = n
                else:
                    en_curso.pop(direccion, None)
                return n

        def _limitado(self, atender):
            """Atiende el pedido si esa dirección no tiene ya demasiados a la vez (si no, 429)."""
            if self._contar_direccion(1) > por_direccion:
                self._contar_direccion(-1)
                self.close_connection = True
                return self._error(429, "demasiados pedidos a la vez desde esta dirección")
            try:
                return atender()
            finally:
                self._contar_direccion(-1)

        def do_GET(self):
            return self._limitado(self._do_get)

        def _do_get(self):
            if urlparse(self.path).path.rstrip("/") == "/api/novedades":
                return self._novedades()
            with candado:
                return self._get()

        def _get(self):
            p.al_reloj()  # si cambió el día, lo que usa "hoy" se pone al día antes de responder
            repartir_reloj()
            ruta = unquote(urlparse(self.path).path)
            partes = [x for x in ruta.split("/") if x]
            try:
                if partes[:1] == ["api"]:
                    usuario = self._usuario()
                    if usuario is None:
                        return
                    if partes == ["api", "sesion"]:
                        return self._responder(200, {"usuario": usuario or None, "claves": con_claves})
                    actor = usuario or None
                    # ?puede=1: cada hecho trae lo que este usuario puede hacer con él (que_puede)
                    con_puede = parse_qs(urlparse(self.path).query).get("puede") == ["1"]
                    if partes == ["api", "esquema"]:
                        return self._responder(200, p.esquema(archivo, actor))
                    if partes == ["api", "historial"]:
                        consulta = parse_qs(urlparse(self.path).query)
                        try:
                            cuantas = min(max(int(consulta.get("n", ["50"])[0]), 1), 500)
                        except ValueError:
                            return self._error(400, '"n" debe ser un número, ej. /api/historial?n=50')
                        return self._responder(200, {"ordenes": p.historial_para(cuantas, actor)})
                    if partes == ["api", "descubrir"]:
                        # Lo que Pacto descubre en los datos: solo para quien cumple "siempre descubrir solo si"
                        if not p.puede_descubrir(actor):
                            return self._error(403, 'nadie puede ver lo que Pacto descubre: falta una regla como '
                                                    '«siempre descubrir solo si actor.rol == "admin"»'
                                               if not any(x.accion == ("descubrir", None) for x in p.permisos)
                                               else "sin permiso para ver lo que Pacto descubre")
                        return self._responder(200, {**p.hallazgos(None, actor), "minimo": p.MINIMO_DESCUBRIR})
                    if partes == ["api", "rechazos"]:
                        # Lo que Pacto aprendió de los rechazos: para los mismos que ven lo que descubre
                        if not p.puede_descubrir(actor):
                            return self._error(403, 'nadie puede ver lo que Pacto aprende: falta una regla como '
                                                    '«siempre descubrir solo si actor.rol == "admin"»'
                                               if not any(x.accion == ("descubrir", None) for x in p.permisos)
                                               else "sin permiso para ver lo que Pacto aprende")
                        return self._responder(200, {"lecturas": p.lecturas_de_rechazos(actor),
                                                     "minimo": p.MINIMO_RECHAZOS, "dias": p.DIAS_RECHAZOS,
                                                     "anotados": len(p._rechazos())})
                    if len(partes) == 3 and partes[1] == "tipos":
                        if partes[2] not in p.tipos:
                            return self._error(404, f'no existe el tipo "{partes[2]}"')
                        # ?buscar=, ?orden=, ?pagina=, ?por_pagina=: Pacto busca y pagina (si no, todos)
                        consulta = parse_qs(urlparse(self.path).query)
                        extra = {}
                        if any(k in consulta for k in ("buscar", "orden", "pagina", "por_pagina", "filtro")):
                            try:
                                pagina = int(consulta.get("pagina", ["1"])[0])
                                por_pagina = min(max(int(consulta.get("por_pagina", ["20"])[0]), 1), 200)
                            except ValueError:
                                return self._error(400, '"pagina" y "por_pagina" deben ser números, ej. ?pagina=2&por_pagina=20')
                            filtros = []  # ?filtro=sucursal:centro  ?filtro=estado!:abierto,listo
                            for f in consulta.get("filtro", []):
                                m = re.fullmatch(r"(\w+)(!?):(.*)", f, re.S)
                                if not m:
                                    return self._error(400, 'un filtro se escribe dato:valor (o dato!:valor; varios '
                                                            'valores separados por coma), ej. ?filtro=sucursal:centro')
                                filtros.append((m.group(1), m.group(3).split(","), m.group(2) != "!"))
                            try:
                                hechos, total, apuntados = p.lista_para(
                                    partes[2], actor, consulta.get("buscar", [""])[0], consulta.get("orden", [""])[0],
                                    pagina, por_pagina, filtros)
                            except ErrorPacto as e:
                                return self._error(400, str(e))
                            extra = {"total": total, "pagina": max(pagina, 1), "por_pagina": por_pagina,
                                     "apuntados": apuntados}
                        else:
                            hechos = p.lista_para(partes[2], actor)[0]
                        self._vio(j["nombre"] for j in hechos)
                        if con_puede:
                            usos = {}  # quién usa a quién: se arma una vez para toda la página, si hace falta
                            for j in hechos:  # solo los de esta página: que_puede es lo que más cuesta
                                j["puede"] = p.que_puede(p.hechos[j["nombre"]], actor, usos)
                            # y con el tipo: si puede crear uno nuevo
                            return self._responder(200, {"tipo": partes[2], "hechos": hechos, **extra,
                                                         "puede": ["crear"] if p.puede_crear(partes[2], actor) else []})
                        return self._responder(200, {"tipo": partes[2], "hechos": hechos, **extra})
                    if len(partes) == 3 and partes[1] == "hechos":
                        j = p.hecho_para(partes[2], actor)
                        if j is None:  # no se dice si existe o si no se puede ver
                            return self._error(404, f'no existe "{partes[2]}"')
                        if con_puede:
                            j["puede"] = p.que_puede(p.hechos[partes[2]], actor)
                        self._vio([j["nombre"]])
                        return self._responder(200, j)
                    if len(partes) == 4 and partes[1] == "por-que":
                        j = p.hecho_para(partes[2], actor)
                        if j is None or partes[3] not in j["datos"]:
                            return self._error(404, f'no existe "{partes[2]}.{partes[3]}"')
                        return self._responder(200, p.por_que_json(partes[2], partes[3], actor))
                    return self._error(404, "no existe esa dirección de la API")
                return self._archivo(ruta)
            except ErrorPacto as e:
                return self._error(404, str(e))

        do_HEAD = do_GET

        def _novedades(self):
            """GET /api/novedades: una conexión abierta (Server-Sent Events) por la que llegan, al
            momento, los hechos que cambian y que este usuario puede ver, y sus avisos. Como
            EventSource no manda cabeceras, la página pide antes un boleto (POST /api/boleto) y lo
            pone en ?boleto=: vale una sola vez y 30 s, así lo que anote un proxy no sirve. El
            pase nunca va en la dirección. Al reconectarse, ?desde=N (o Last-Event-ID) trae lo perdido."""
            consulta = parse_qs(urlparse(self.path).query)
            with candado:
                pase = llave_de(self.headers.get("Authorization") or "")  # su llave
                if pase is None and consulta.get("boleto"):
                    del_boleto, vence = boletos.pop(consulta["boleto"][0], (None, 0))
                    if del_boleto and vence >= time.time():
                        pase = del_boleto
                usuario = usuario_de(pase)
                if usuario is None:
                    return self._responder(401, {"error": "entra con tu usuario y clave", "entrar": True})
                if len(oyentes.get(pase, ())) >= CONEXIONES_POR_PASE or \
                        sum(len(x) for x in oyentes.values()) >= MAXIMO_NOVEDADES:
                    return self._error(429, "demasiadas conexiones de novedades abiertas")
                try:
                    desde = int(self.headers.get("Last-Event-ID") or consulta.get("desde", [""])[0])
                except ValueError:
                    desde = None
                buzon = buzon_de(pase)
                vistos.setdefault(pase, set())
                pendientes, reinicio = [], False
                if desde is not None:
                    ultimo = numeros.get(pase, 0)
                    pendientes = [e for e in buzon if e[0] > desde]
                    # se perdió algo, o el servidor se reinició (los avisos guardados sí llegan): la
                    # página debe volver a pedir todo
                    reinicio = desde > ultimo or desde < perdido[pase] or pase in retomados
                    numeros[pase] = max(ultimo, desde)  # los n° siguen creciendo para esta página
                retomados.discard(pase)
                cola = queue.Queue()
                oyentes.setdefault(pase, []).append(cola)
                ultimo = numeros.get(pase, 0)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")  # que los proxys no las guarden
                if origenes:
                    self.send_header("Vary", "Origin")
                if self._origen_permitido():
                    self.send_header("Access-Control-Allow-Origin", self._origen_permitido())
                self.end_headers()
                self.close_connection = True
                self._evento(None, "hola", {"usuario": usuario or None, "ultimo": ultimo})
                if reinicio:  # los hechos se vuelven a pedir; los avisos no, así que llegan igual
                    self._evento(None, "reinicio", {"motivo": "se perdieron novedades: vuelve a pedir los datos"})
                    pendientes = [e for e in pendientes if e[1] == "aviso"]
                for e in pendientes:
                    self._evento(*e)
                while True:
                    try:
                        self._evento(*cola.get(timeout=latido))
                    except queue.Empty:
                        with candado:
                            vale = actor_del_pase(pase) is not False
                        if not vale:
                            self._evento(None, "salir", {"error": "el pase ya no vale: entra de nuevo"})
                            return
                        self.wfile.write(b": latido\n\n")  # para que el proxy no corte la conexión
                        self.wfile.flush()
            except OSError:  # la página se cerró
                return
            finally:
                with candado:
                    if cola in oyentes.get(pase, []):
                        oyentes[pase].remove(cola)

        def _evento(self, n, evento, datos):
            texto = (f"id: {n}\n" if n is not None else "") + f"event: {evento}\n" + \
                "data: " + json.dumps(datos, ensure_ascii=False) + "\n\n"
            self.wfile.write(texto.encode("utf-8"))
            self.wfile.flush()

        def do_POST(self):
            return self._limitado(self._do_post)

        def _do_post(self):
            self._crudo = self._leer_crudo()
            with candado:
                return self._post()

        def _post(self):
            ruta = urlparse(self.path).path.rstrip("/")
            if ruta == "/api/entrar":
                return self._entrar()
            if ruta == "/api/boleto":
                return self._boleto()
            if ruta == "/api/salir":
                cabecera = self.headers.get("Authorization") or ""
                llave = llave_de(cabecera)
                if llave:
                    sesiones.pop(llave, None)
                    p.borrar_pase(llave)
                    olvidar(llave)
                return self._responder(200, {"usuario": None})
            if ruta not in ("/api/orden", "/api/simular"):
                return self._error(404, "no existe esa dirección de la API")
            usuario = self._usuario()
            if usuario is None:
                return
            pedido = self._leer_json()
            if pedido is None:
                return
            orden = pedido.get("orden")
            if not isinstance(orden, str) or not orden.strip():
                return self._error(400, 'falta "orden", por ejemplo {"orden": "ampliar_cupo(yoga, 1)"}')
            p.actor = usuario or None  # quién da la orden (lo usarán los permisos)
            try:
                resultado = p.orden_web(orden, simular=ruta == "/api/simular")
            finally:
                p.actor = None
            repartir_reloj()  # lo que el reloj aplicó antes de la orden
            if resultado["estado"] == "aceptado" and not resultado["simulacion"]:
                repartir(p._cambios_ultimos, p._avisos_ultimos)
            self._responder(200, resultado)

        def _boleto(self):
            """POST /api/boleto: un boleto de un solo uso para abrir las novedades con ?boleto=."""
            usuario = self._usuario()
            if usuario is None:
                return
            if not con_claves:
                return self._responder(200, {"boleto": None})  # sin claves, las novedades no piden nada
            ahora = time.time()
            limpiar(ahora)
            del_pase = sorted((vence, b) for b, (x, vence) in boletos.items() if x == self._pase)
            for _, viejo in del_pase[:max(0, len(del_pase) - BOLETOS_POR_PASE + 1)]:
                del boletos[viejo]  # pocos boletos sin usar por pase: no llenan la memoria
            boleto = secrets.token_urlsafe(32)
            boletos[boleto] = (self._pase, ahora + DURACION_BOLETO)
            self._responder(200, {"boleto": boleto, "dura": DURACION_BOLETO})

        def _entrar(self):
            if not con_claves:
                return self._error(400, "este programa no tiene usuarios con clave")
            pedido = self._leer_json()
            if pedido is None:
                return
            if isinstance(pedido, dict) and "reto" in pedido:
                return self._entrar_con_codigo(pedido)
            usuario, clave = pedido.get("usuario"), pedido.get("clave")
            if not isinstance(usuario, str) or not isinstance(clave, str) or not usuario or not clave:
                return self._error(400, 'faltan "usuario" y "clave"')
            usuario = p.quien_entra(usuario) or usuario  # el nombre, o un dato único (el correo)
            ahora = time.time()
            limpiar(ahora)
            direccion = self._direccion()
            falta = max(bloqueado(fallos_dir, direccion, ahora), bloqueado(fallos, (usuario, direccion), ahora))
            if falta:
                return self._error(429, f"demasiados intentos: espera {int(falta) + 1} segundos")
            if not p.comprobar_clave(usuario, clave):
                anotar_fallo(fallos_dir, direccion, INTENTOS_POR_DIRECCION, ahora)
                if p.huella_de(usuario) is not None:  # solo se cuentan usuarios que existen
                    anotar_fallo(fallos, (usuario, direccion), INTENTOS_MAXIMOS, ahora)
                return self._error(401, "usuario o clave incorrectos")
            fallos.pop((usuario, direccion), None)
            if motivo := p.no_puede_entrar(usuario):  # la clave es buena, pero una regla no lo deja
                return self._error(403, motivo)
            if p.pide_codigo(usuario):  # "entrar pide código": el pase llega después, con el código
                codigo = f"{secrets.randbelow(10 ** 6):06d}"
                reto = secrets.token_urlsafe(24)
                vence = ahora + 60 * p.codigo_minutos
                retos[reto] = (usuario, p.huella_de(usuario), huella_del_codigo(reto, codigo), vence, 0)
                p.enviar_codigo_de_entrada(usuario, codigo, vence)
                despertar.set()
                return self._responder(200, {"codigo": True, "reto": reto, "vence": 60 * p.codigo_minutos})
            self._dar_pase(usuario, ahora)

        def _entrar_con_codigo(self, pedido):
            """POST /api/entrar {reto, codigo}: el segundo paso. El código vale una vez, hasta que vence,
            y INTENTOS_DE_CODIGO fallos lo anulan."""
            reto, codigo = pedido.get("reto"), pedido.get("codigo")
            if not isinstance(reto, str) or not isinstance(codigo, str) or not reto or not codigo:
                return self._error(400, 'faltan "reto" y "codigo"')
            ahora = time.time()
            limpiar(ahora)
            direccion = self._direccion()
            if falta := bloqueado(fallos_dir, direccion, ahora):
                return self._error(429, f"demasiados intentos: espera {int(falta) + 1} segundos")
            dato = retos.get(reto)
            if dato is None:
                anotar_fallo(fallos_dir, direccion, INTENTOS_POR_DIRECCION, ahora)
                return self._error(401, "el código venció o ya no vale: entra otra vez con tu clave")
            usuario, huella, esperado, vence, intentos = dato
            if not hmac.compare_digest(esperado, huella_del_codigo(reto, codigo.strip())):
                anotar_fallo(fallos_dir, direccion, INTENTOS_POR_DIRECCION, ahora)
                if intentos + 1 >= INTENTOS_DE_CODIGO:
                    del retos[reto]
                    return self._error(401, "código incorrecto: se anuló, entra otra vez con tu clave")
                retos[reto] = (usuario, huella, esperado, vence, intentos + 1)
                return self._error(401, "código incorrecto")
            del retos[reto]
            if p.huella_de(usuario) != huella:  # la clave cambió mientras tanto
                return self._error(401, "usuario o clave incorrectos")
            if motivo := p.no_puede_entrar(usuario):
                return self._error(403, motivo)
            self._dar_pase(usuario, ahora)

        def _dar_pase(self, usuario, ahora):
            pase = secrets.token_urlsafe(32)
            llave = p.llave_de_pase(pase)
            sesiones[llave] = (usuario, p.huella_de(usuario), ahora + DURACION_PASE)
            p.guardar_pase(llave, *sesiones[llave])  # así reiniciar el servidor no saca a nadie
            self._responder(200, {"usuario": usuario, "pase": pase, "dura": DURACION_PASE})

        def _archivo(self, ruta):
            if not carpeta:
                if ruta == "/":  # sin página: se explica cómo usar el servidor
                    return self._responder(200, cuerpo=_pagina_sin_web(archivo).encode("utf-8"),
                                           tipo="text/html; charset=utf-8")
                return self._error(404, "no existe esa dirección")
            destino = os.path.realpath(os.path.join(carpeta, ruta.lstrip("/")))
            if destino != carpeta and not destino.startswith(carpeta + os.sep):
                return self._error(404, "no existe esa dirección")
            if os.path.isdir(destino):
                destino = os.path.join(destino, "index.html")
            if not os.path.isfile(destino):
                destino = os.path.join(carpeta, "index.html")  # la página resuelve sus rutas
                if not os.path.isfile(destino):
                    return self._error(404, "no existe esa dirección")
            with open(destino, "rb") as f:
                cuerpo = f.read()
            tipo = mimetypes.guess_type(destino)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
                tipo += "; charset=utf-8"
            self._responder(200, cuerpo=cuerpo, tipo=tipo)

        def log_message(self, formato, *args):
            ruta = re.sub(r"(pase|boleto)=[^&]*", r"\1=••••", self.path)  # ni pase ni boleto van al registro
            sys.stderr.write(f"{self.command} {ruta} {args[1] if len(args) > 1 else ''}\n")

    class Servidor(http.server.ThreadingHTTPServer):
        daemon_threads = True

        def process_request(self, request, client_address):
            if not abiertas.acquire(blocking=False):
                self.shutdown_request(request)  # lleno: se cierra enseguida, sin crear un hilo
                return
            try:
                super().process_request(request, client_address)
            except Exception:
                abiertas.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                abiertas.release()

    try:
        servidor = Servidor((anfitrion, puerto), Atender)
    except OSError as e:
        if e.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", -1)):
            print(f"Error: el puerto {puerto} ya está en uso: quizá hay otro Pacto abierto.\n"
                  f"Ciérralo con Ctrl+C en su terminal, o usa otro puerto: --puerto {puerto + 1}")
        elif e.errno == errno.EACCES:
            print(f"Error: no tengo permiso para usar el puerto {puerto}. Usa uno mayor que 1024, ej. --puerto 8000")
        else:
            print(f"Error: no pude atender en {anfitrion}:{puerto} ({e.strerror or e})")
        sys.exit(1)
    print(f"Pacto {VERSION} atiende {archivo} en http://{anfitrion}:{servidor.server_address[1]}", flush=True)
    if con_claves and not p.hay_usuarios_con_clave():
        print("Aviso: nadie tiene clave todavía, así que nadie puede entrar. Detén el servidor y, en la "
              "terminal, crea un usuario y ponle clave: python3 pacto.py <programa> -i, luego "
              "crear ... y poner clave <nombre>.", flush=True)
    if not con_claves and anfitrion not in ("127.0.0.1", "localhost", "::1"):
        print("Aviso: este programa no tiene usuarios con clave (ningún dato \"secreta\"). Cualquiera "
              "que llegue a esta dirección puede cambiar los datos.", flush=True)
    if p.al_llegar:
        threading.Thread(target=reloj_del_servidor, daemon=True).start()
    if con_claves and any(x.accion == ("descubrir", None) for x in p.permisos):
        threading.Thread(target=descubridor, daemon=True).start()
    if p.envios or p._salidas or p.codigo_entrada:
        p.cargar_salidas()
        variables = {v for v, _, _ in p.envios.values()} | ({p.codigo_envio[0]} if p.codigo_envio else set())
        for variable in sorted(variables):
            if not os.environ.get(variable):
                print(f"Aviso: la variable {variable} no está puesta: sus envíos quedan pendientes hasta que la "
                      f"pongas y reinicies.", flush=True)
        if not os.environ.get("PACTO_FIRMA"):
            print("Aviso: PACTO_FIRMA no está puesta: los envíos van sin firma, y quien los recibe no puede "
                  "saber que vienen de Pacto.", flush=True)
        threading.Thread(target=enviador, daemon=True).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        servidor.server_close()


def _pagina_sin_web(archivo):
    """Lo que se ve al abrir el servidor en el navegador cuando no se le dio --estaticos."""
    from html import escape
    a = escape(archivo)
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pacto · {a}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;color:#1e293b;line-height:1.5}}
code,pre{{background:#f1f5f9;border-radius:.4rem;padding:.1rem .3rem}}pre{{padding:.75rem;overflow-x:auto}}</style></head>
<body>
<h1>Pacto está atendiendo «{a}»</h1>
<p>Este servidor da la API (por ejemplo <a href="/api/esquema">/api/esquema</a>), pero no tiene
una página web para mostrar.</p>
<p>Para ver la página, constrúyela y arranca Pacto con <code>--estaticos</code>. Si la página está en <code>{a}/web</code>:</p>
<pre>cd {a}/web && npm run build && cd ../..
python3 pacto.py {a} --servidor --estaticos {a}/web/dist</pre>
<p>O, mientras la modificas, deja este servidor abierto y en otra terminal:</p>
<pre>cd {a}/web && npm run dev</pre>
<p>y abre <a href="http://localhost:4321">http://localhost:4321</a>.</p>
</body></html>
"""


def _opcion(args, nombre, por_defecto=None):
    """Saca "--nombre valor" de la lista de argumentos."""
    if nombre in args:
        i = args.index(nombre)
        if i + 1 >= len(args):
            print(f"Falta el valor de {nombre}")
            sys.exit(1)
        valor = args[i + 1]
        del args[i:i + 2]
        return valor
    return por_defecto


def _esquema_para_editor(args):
    """python3 pacto.py carpeta --esquema: carga el programa (sin órdenes ni memoria) y escribe,
    en la última línea, un JSON con el esquema o con el error y dónde está. Lo usa la extensión
    del editor para los recuadros de ayuda, ir a la definición y subrayar errores."""
    if len(args) != 1:
        print(json.dumps({"ok": False, "error": "falta el programa"}))
        sys.exit(1)
    ruta = args[0]
    if os.path.isdir(ruta):
        ruta = os.path.join(ruta, "principal.pacto")
    raiz = os.path.dirname(os.path.abspath(ruta))
    p = Pacto()
    try:
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        p.cargar(texto, ruta)
        p.memoria = None  # el editor nunca toca la memoria
        roto = p.preparar_inicio()
        if roto:
            raise ErrorPacto(f'línea {roto[0].linea}: los datos iniciales ya rompen el acuerdo "{roto[0].acuerdo}"')
        salida = {"ok": True, "raiz": raiz, "principal": os.path.basename(ruta), "esquema": p.esquema_editor()}
    except OSError:
        salida = {"ok": False, "raiz": raiz, "error": f"No pude abrir el archivo {ruta}"}
    except ErrorPacto as e:
        texto_error = str(e)
        salida = {"ok": False, "raiz": raiz, "principal": os.path.basename(ruta), "error": texto_error}
        if m := re.search(r"línea (\d+)(?: de ([^\s:,)]+))?", texto_error):
            salida["linea"] = int(m.group(1))
            salida["archivo"] = m.group(2) or os.path.basename(ruta)
    print()
    print(json.dumps(salida, ensure_ascii=False, default=str))


def _reglamento_cli(args):
    """python3 pacto.py carpeta --reglamento: carga el programa (sin órdenes ni memoria) y escribe
    su reglamento en Markdown, para guardarlo con  > REGLAMENTO.md"""
    if len(args) != 1:
        print("Uso: python3 pacto.py programa --reglamento")
        sys.exit(1)
    ruta = os.path.join(args[0], "principal.pacto") if os.path.isdir(args[0]) else args[0]
    p = Pacto()
    try:
        with open(ruta, encoding="utf-8") as f:
            p.cargar(f.read(), ruta)
    except OSError:
        print(f"No pude abrir el archivo {ruta}", file=sys.stderr)
        sys.exit(1)
    except ErrorPacto as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    print(p.reglamento(), end="")


def _abrir_copia(p, raiz, otra, salida):
    """Carga en p una COPIA de sus datos (SQLite) o PostgreSQL en solo lectura (con DATABASE_URL),
    y deja p sin memoria: nada de lo que se haga después se guarda. Anota en salida["datos"] de
    dónde salieron y en salida["avisos"] por qué no hay. Devuelve la carpeta temporal a borrar."""
    carpeta = None
    real = os.path.abspath(otra) if otra else (
        os.path.join(raiz, p.memoria) if p.memoria and p.memoria != POSTGRES else None)
    if real:
        if os.path.exists(real):
            carpeta = tempfile.mkdtemp(prefix="pacto_editor_")
            copia = os.path.join(carpeta, "copia.datos")
            origen = sqlite3.connect(f"file:{real}?mode=ro", uri=True)  # la real, solo para leer
            destino = sqlite3.connect(copia)
            with destino:
                origen.backup(destino)
            origen.close()
            destino.close()
            p.memoria = copia
            p.cargar_memoria()
            salida["datos"] = f"una copia de {os.path.relpath(real, raiz)}"
        else:
            salida["avisos"].append(f"Todavía no hay datos en {os.path.relpath(real, raiz)}.")
    elif p.memoria == POSTGRES:
        url = os.environ.get("DATABASE_URL")
        if url:
            # Solo lectura para toda la sesión, también si se reconecta: nada se puede escribir.
            url += ("&" if "?" in url else "?") + "options=-c%20default_transaction_read_only%3Don"
            p._con = Postgres(url)
            if "_pacto_hechos" in p._con.tablas():
                p.cargar_memoria()
                salida["datos"] = "PostgreSQL (solo lectura)"
            else:
                salida["avisos"].append("Todavía no hay datos en PostgreSQL.")
        else:
            salida["avisos"].append("La memoria es PostgreSQL y no hay DATABASE_URL: no hay datos con qué comparar.")
    else:
        salida["avisos"].append("El programa no tiene memoria: no hay datos con qué comparar.")
    p.memoria = None  # nada se guarda
    if getattr(p, "_con", None) is not None:
        con = p._con._con if isinstance(p._con, Postgres) else p._con
        if con is not None:
            con.close()
        p._con = None
    return carpeta


def _probar_orden(args):
    """python3 pacto.py carpeta --probar "reservar(ana, yoga)" [--como ana] [--datos copia.datos]:
    carga el programa con una COPIA de sus datos (como --contra-datos), da las órdenes del archivo
    principal y prueba la orden como "qué pasa si", como el dueño o como el usuario de --como. Si se
    rechaza, agrega el por qué. Escribe en la última línea un JSON {ok, estado, texto}; estado es
    "aceptaria", "rechazaria" o "error". Lo usa el editor ("▶ probar"); nada se guarda."""
    orden = _opcion(args, "--probar")
    como = _opcion(args, "--como")
    otra = _opcion(args, "--datos")
    args = [a for a in args if a not in ("--probar", orden, "--como", como, "--datos", otra)]
    if len(args) != 1 or not orden or not orden.strip():
        print(json.dumps({"ok": False, "estado": "error", "texto": "falta el programa o la orden"}, ensure_ascii=False))
        sys.exit(1)
    ruta = args[0]
    if os.path.isdir(ruta):
        ruta = os.path.join(ruta, "principal.pacto")
    raiz = os.path.dirname(os.path.abspath(ruta))
    orden = " ".join(orden.split())
    orden = re.sub(r"^qu[eé]\s+pasa\s+si\s+", "", orden, flags=re.I)
    p = Pacto()
    salida = {"ok": True, "datos": None, "avisos": []}
    carpeta = None
    impreso = io.StringIO()
    try:
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        with contextlib.redirect_stdout(impreso):
            comandos = p.cargar(texto, ruta)
            carpeta = _abrir_copia(p, raiz, otra, salida)
            roto = p.preparar_inicio()
            if roto:
                raise ErrorPacto(p.mensaje_de_inicio(roto))
            p.al_reloj()
            for n, t in comandos:  # las órdenes del archivo principal, como en la terminal
                p.ejecutar_comando(n, t)
        if como and (como not in p.hechos or p.hechos[como]._tipo is None):
            raise ErrorPacto(f'no existe el usuario "{como}" (va el nombre de su hecho, ej. ana)')
        antes = getattr(p, "_rechazo", None)
        resultado = io.StringIO()
        p.actor = como or None
        try:
            with contextlib.redirect_stdout(resultado):
                p._comando("qué pasa si " + orden)
        finally:
            p.actor = None
        texto = resultado.getvalue()
        texto = re.sub(r'\s*\(escribe "por qué se rechazó" para ver los valores\)', "", texto)
        texto = re.sub(r"\s*\(Aviso: no entraste con ningún usuario[^)]*\)", "", texto).strip()
        rechazo = getattr(p, "_rechazo", None)
        if rechazo and rechazo is not antes:
            salida["estado"] = "rechazaria"
            texto += "\n\nPor qué se rechazó:\n" + "\n".join(rechazo)
        else:
            salida["estado"] = "aceptaria"
        salida["texto"] = texto
    except OSError as e:
        salida = {"ok": False, "estado": "error", "texto": f"No pude abrir {e.filename or ruta}"}
    except (ErrorPacto, *ERRORES_BD) as e:
        salida = {"ok": False, "estado": "error", "texto": str(e).strip()}
    finally:
        if carpeta:
            shutil.rmtree(carpeta, ignore_errors=True)
    print()
    print(json.dumps(salida, ensure_ascii=False, default=str))


def _reglas_vivas(args):
    """python3 pacto.py carpeta --contra-datos [--datos copia.datos]: carga el programa, abre una
    COPIA de sus datos (o PostgreSQL en solo lectura, si DATABASE_URL está puesta) y revisa cada
    regla "siempre" contra ellos. Escribe en la última línea un JSON con cuántos hechos cumplen
    cada regla y quiénes la rompen. Lo usa el editor; nunca escribe en la base real."""
    otra = _opcion(args, "--datos")
    args = [a for a in args if a not in ("--datos", otra)]
    if len(args) != 1:
        print(json.dumps({"ok": False, "error": "falta el programa"}))
        sys.exit(1)
    ruta = args[0]
    if os.path.isdir(ruta):
        ruta = os.path.join(ruta, "principal.pacto")
    raiz = os.path.dirname(os.path.abspath(ruta))
    p = Pacto()
    salida = {"ok": True, "raiz": raiz, "datos": None, "avisos": [], "reglas": []}
    carpeta = None
    impreso = io.StringIO()
    try:
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        with contextlib.redirect_stdout(impreso):
            p.cargar(texto, ruta)
            carpeta = _abrir_copia(p, raiz, otra, salida)
            p._poner_reloj()
            p._hoy_visto = p.entorno["hoy"]
            p._diario = Diario(completo=True)
            try:
                p.aplicar_derivados()
            finally:
                p._diario = None
            salida["reglas"] = p.reglas_contra_datos()
    except OSError as e:
        salida = {"ok": False, "raiz": raiz, "error": f"No pude abrir {e.filename or ruta}"}
    except (ErrorPacto, *ERRORES_BD) as e:
        texto_error = str(e).strip()
        salida = {"ok": False, "raiz": raiz, "error": texto_error}
        if m := re.search(r"línea (\d+)(?: de ([^\s:,)]+))?", texto_error):
            salida["linea"] = int(m.group(1))
            salida["archivo"] = m.group(2) or os.path.basename(ruta)
    finally:
        if carpeta:
            shutil.rmtree(carpeta, ignore_errors=True)
    if salida.get("ok"):
        salida["avisos"] += [x.strip() for x in impreso.getvalue().splitlines() if x.strip().startswith("Aviso")]
    print()
    print(json.dumps(salida, ensure_ascii=False, default=str))


def principal():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = sys.argv[1:]
    interactivo = "-i" in args
    servidor = "--servidor" in args
    if "--version" in args:
        print(f"Pacto {VERSION}")
        return
    if "--esquema" in args:
        _esquema_para_editor([a for a in args if a != "--esquema"])
        return
    if "--contra-datos" in args:
        _reglas_vivas([a for a in args if a != "--contra-datos"])
        return
    if "--reglamento" in args:
        _reglamento_cli([a for a in args if a != "--reglamento"])
        return
    if "--probar" in args:
        _probar_orden(args)
        return
    args = [a for a in args if a not in ("-i", "--servidor")]
    puerto = _opcion(args, "--puerto", os.environ.get("PORT", "8000"))
    anfitrion = _opcion(args, "--anfitrion", os.environ.get("PACTO_ANFITRION", "127.0.0.1"))
    estaticos = _opcion(args, "--estaticos")
    origen = _opcion(args, "--origen", os.environ.get("PACTO_ORIGEN"))
    if len(args) != 1:
        print(__doc__)
        sys.exit(1)
    ruta = args[0]
    if os.path.isdir(ruta):  # una carpeta de proyecto: se empieza por su principal.pacto
        ruta = os.path.join(ruta, "principal.pacto")
    try:
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
    except OSError:
        print(f"No pude abrir el archivo {ruta}")
        sys.exit(1)

    p = Pacto()
    try:
        comandos = p.cargar(texto, ruta)
        for linea, aviso in p.avisos:
            print(f"Aviso: línea {linea}: {aviso}.")
        if p.memoria:
            if p.memoria != POSTGRES:
                p.memoria = os.path.join(os.path.dirname(os.path.abspath(ruta)), p.memoria)
            p.cargar_memoria()
        roto = p.preparar_inicio()
        if roto:
            raise ErrorPacto(p.mensaje_de_inicio(roto))
        p.al_reloj()  # lo que llegó mientras el programa estaba cerrado ("cuando llega")
        for n, t in comandos:
            p.ejecutar_comando(n, t)
            print()
    except ErrorPacto as e:
        print(f"Error: {e}")
        sys.exit(1)
    if servidor:
        if not puerto.isdigit():
            print(f"El puerto debe ser un número (llegó {puerto})")
            sys.exit(1)
        if estaticos and not os.path.isdir(estaticos):
            print(f"No existe la carpeta {estaticos}")
            sys.exit(1)
        servir(p, os.path.basename(os.path.normpath(args[0])), anfitrion, int(puerto), estaticos, origen)
    elif interactivo:
        p.interactivo(os.path.basename(args[0]))


if __name__ == "__main__":
    principal()
