#!/usr/bin/env python3
"""
Servidor MCP de Pacto: deja que una IA (Claude Code, Kiro...) le pregunte a Pacto mientras programa.

Uso:
    python3 pacto_mcp.py [programa]     programa = un .pacto o una carpeta con principal.pacto

Habla MCP por la entrada y la salida estándar (JSON-RPC, un mensaje por línea), sin dependencias.
Necesita pacto.py en la misma carpeta.

Herramientas:
    revisar   carga de nuevo el programa y sus datos: errores con archivo y línea, y avisos
    ayuda     los tipos, hechos, sucesos y acuerdos del programa, con sus nombres
    esquema   lo mismo en JSON (lo que usa la página web)
    orden     una orden de la terminal (suceso, crear, cambiar, eliminar, qué pasa si, por qué,
              lograr, aplicar plan, aplicar propuesta, descubrir, rechazos, listar, mostrar, historial), si se quiere
              como un usuario

Todo pasa en un mundo de prueba: una copia de los datos (de la memoria SQLite) que vive solo en
este proceso. La base real nunca se escribe, y con "memoria postgres" ni siquiera se abre: el
mundo de prueba empieza sin datos. Si cambia algún .pacto, el mundo se carga de nuevo solo.
"""
import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pacto  # noqa: E402

VERSION_MCP = "2025-06-18"

INSTRUCCIONES = """\
Pacto es un lenguaje en español: se declaran hechos, sucesos y acuerdos (reglas que siempre deben
cumplirse) y Pacto rechaza cualquier orden que deje el mundo en un estado inválido.
Usa "revisar" después de cambiar un .pacto. Usa "orden" para probar: "qué pasa si <orden>" simula,
"por qué hecho.dato" explica un valor, y cuando una orden se rechaza la respuesta ya dice por qué,
con los valores de ese momento y, si Pacto encuentra una forma parecida que sí se puede, la
propone ("aplicar propuesta" la hace). "descubrir" propone acuerdos que los datos cumplen y el
programa no declara, y "rechazos" lo que aprendió de las órdenes rechazadas. Con "usuario" la orden se da como ese usuario (para probar permisos).
Todo pasa en una copia de los datos: no se toca la base real."""

PROGRAMA = {"type": "string",
            "description": "El .pacto o la carpeta del proyecto (con principal.pacto). "
                           "Si falta, el que se dio al arrancar el servidor."}

HERRAMIENTAS = [
    {"name": "revisar",
     "description": "Carga de nuevo el programa y una copia de sus datos, y dice si carga bien: los errores "
                    "vienen con archivo y línea, y también los avisos (cuentas lentas). Empieza un mundo de "
                    "prueba nuevo: se pierde lo hecho con 'orden'.",
     "inputSchema": {"type": "object", "properties": {"programa": PROGRAMA}}},
    {"name": "ayuda",
     "description": "Los tipos, hechos, sucesos, acuerdos, permisos, estados y consecuencias del programa, "
                    "con sus nombres reales y ejemplos de órdenes.",
     "inputSchema": {"type": "object", "properties": {"programa": PROGRAMA}}},
    {"name": "esquema",
     "description": "El esquema del programa en JSON: tipos con sus datos (obligatorios, calculados, estados), "
                    "hechos fijos, sucesos con el tipo de cada dato y acuerdos con su archivo y línea.",
     "inputSchema": {"type": "object", "properties": {"programa": PROGRAMA}}},
    {"name": "orden",
     "description": "Da una orden de la terminal de Pacto en el mundo de prueba (una copia de los datos) y "
                    "devuelve lo que la terminal muestra. Órdenes: suceso(datos), crear tipo nombre(dato=valor), "
                    "cambiar hecho.dato = valor, eliminar nombre, 'qué pasa si <orden>' (simula), "
                    "'por qué hecho.dato', 'lograr condición [sin s1, s2] [en N pasos]', 'aplicar plan', "
                    "'aplicar propuesta [N]', 'descubrir [tipo]' (reglas que los datos cumplen y el programa "
                    "no declara), 'rechazos' (qué reglas frenan seguido y cómo se resuelve), 'listar tipo [donde condición]', 'mostrar hecho', 'historial [N]', 'por qué se rechazó'. "
                    "Si la orden se rechaza, la respuesta incluye por qué, con los valores de ese momento, "
                    "y lo que sí se puede hacer, si Pacto lo encuentra ('Se puede así').",
     "inputSchema": {"type": "object", "required": ["orden"], "properties": {
         "programa": PROGRAMA,
         "orden": {"type": "string", "description": "La orden, por ejemplo: qué pasa si vender(p1, 3)"},
         "usuario": {"type": "string",
                     "description": "Nombre del hecho del usuario que da la orden (para probar permisos y reglas "
                                    "con actor). Sin clave: es solo una prueba. Si falta, la da el dueño."}}}},
]


class Error(Exception):
    pass


def _ruta_programa(programa, por_defecto):
    ruta = programa or por_defecto
    if not ruta:
        raise Error("falta el programa: pásalo en 'programa' o al arrancar el servidor (python3 pacto_mcp.py carpeta)")
    if not os.path.isabs(ruta) and not os.path.exists(ruta):  # el editor puede arrancarlo desde otra carpeta
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), ruta)
    ruta = os.path.abspath(ruta)
    if os.path.isdir(ruta):
        ruta = os.path.join(ruta, "principal.pacto")
    if not os.path.isfile(ruta):
        raise Error(f"no existe {ruta}")
    return ruta


def _firma(ruta):
    """Qué archivos .pacto (y .py de extensiones) hay en la carpeta del programa y cuándo cambiaron."""
    raiz = os.path.dirname(ruta)
    firma = []
    for carpeta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas[:] = [s for s in subcarpetas if s not in ("web", "node_modules", ".git", "__pycache__", "dist")]
        for a in archivos:
            if a.endswith((".pacto", ".py")):
                camino = os.path.join(carpeta, a)
                firma.append((camino, os.path.getmtime(camino)))
    return sorted(firma)


class Mundo:
    """El programa cargado con una copia de sus datos: lo que la IA prueba."""

    def __init__(self, ruta):
        self.ruta = ruta
        self.firma = _firma(ruta)
        self.p = None
        self.error = None
        self.notas = []
        salida = io.StringIO()
        try:
            with contextlib.redirect_stdout(salida):
                self._cargar()
        except pacto.ErrorPacto as e:
            self.error = str(e)
        self.inicio = salida.getvalue().strip()

    def _cargar(self):
        p = pacto.Pacto()
        with open(self.ruta, encoding="utf-8") as f:
            texto = f.read()
        comandos = p.cargar(texto, self.ruta)
        for linea, aviso in p.avisos:
            self.notas.append(f"Aviso: línea {linea}: {aviso}.")
        if p.memoria == pacto.POSTGRES:
            self.notas.append("La memoria es PostgreSQL: el mundo de prueba empieza sin datos (la base real no se abre).")
        elif p.memoria:
            real = os.path.join(os.path.dirname(self.ruta), p.memoria)
            if os.path.exists(real):
                carpeta = tempfile.mkdtemp(prefix="pacto_mcp_")
                try:
                    copia = os.path.join(carpeta, "copia.datos")
                    origen = sqlite3.connect(f"file:{real}?mode=ro", uri=True)  # la real, solo para leer
                    destino = sqlite3.connect(copia)
                    with destino:
                        origen.backup(destino)
                    origen.close()
                    destino.close()
                    p.memoria = copia
                    p.cargar_memoria()
                    if getattr(p, "_con", None) is not None:
                        p._con.close()
                        p._con = None
                finally:
                    shutil.rmtree(carpeta, ignore_errors=True)
                self.notas.append(f"Datos: una copia de {os.path.relpath(real)} (la real no se toca).")
            else:
                self.notas.append("Datos: todavía no hay memoria; el mundo de prueba empieza vacío.")
        p.memoria = None  # nada de lo que se haga aquí se guarda
        self.p = p
        roto = p.preparar_inicio()
        if roto:
            raise pacto.ErrorPacto(p.mensaje_de_inicio(roto))
        p.al_reloj()  # lo que ya llegó ("cuando llega"), también en la copia
        for n, t in comandos:  # las órdenes del archivo principal, como en la terminal
            p.ejecutar_comando(n, t)
            print()

    def vigente(self):
        return _firma(self.ruta) == self.firma


class Servidor:
    def __init__(self, programa=None):
        self.por_defecto = programa
        self.mundos = {}

    def mundo(self, programa, nuevo=False):
        ruta = _ruta_programa(programa, self.por_defecto)
        m = self.mundos.get(ruta)
        recargado = m is not None and not nuevo and not m.vigente()
        if m is None or nuevo or recargado:
            m = self.mundos[ruta] = Mundo(ruta)
        if m.error:
            raise Error(f"El programa no carga: {m.error}")
        return m, recargado

    # ---------- herramientas ----------
    def revisar(self, programa=None):
        m, _ = self.mundo(programa, nuevo=True)
        p = m.p
        partes = [f"El programa carga bien con Pacto {pacto.VERSION} ({os.path.relpath(m.ruta)}): {len(p.tipos)} tipos, "
                  f"{sum(1 for o in p.hechos.values() if o._tipo is None)} hechos fijos, {len(p.sucesos)} sucesos, "
                  f"{len(p.restricciones)} reglas, {len(p.permisos)} permisos y condiciones, "
                  f"{len(p.transiciones)} transiciones, {len(p.consecuencias)} consecuencias.",
                  f"Hechos en el mundo de prueba: {len(p.hechos)}."]
        partes += m.notas
        if m.inicio:
            partes.append("Lo que mostró al cargar:\n" + m.inicio)
        if "(Migración:" in m.inicio:
            partes.append("La migración se aplicó solo en la copia: la base real la recibe al abrir Pacto con ella.")
        return "\n".join(partes)

    def ayuda(self, programa=None):
        m, _ = self.mundo(programa)
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            nombre = os.path.basename(m.ruta)
            m.p.ayuda(os.path.basename(os.path.dirname(m.ruta)) if nombre == "principal.pacto" else nombre)
        return salida.getvalue().strip()

    def esquema(self, programa=None):
        m, _ = self.mundo(programa)
        return json.dumps(m.p.esquema(os.path.basename(m.ruta)), ensure_ascii=False, default=str, indent=1)

    def orden(self, orden, programa=None, usuario=None):
        texto = " ".join(str(orden).split())
        if not texto:
            raise Error("falta la orden")
        if re.match(r"(poner\s+clave|entrar\s|salir\s+de\s+la\s+sesi)", texto, re.IGNORECASE):
            raise Error("aquí no se usan claves ni sesiones: para dar la orden como alguien, pon su nombre en 'usuario'")
        m, recargado = self.mundo(programa)
        p = m.p
        if usuario and (usuario not in p.hechos or p.hechos[usuario]._tipo is None):
            raise Error(f'no existe el usuario "{usuario}" (va el nombre de su hecho, ej. ana)')
        antes = getattr(p, "_rechazo", None)
        salida = io.StringIO()
        p.actor = usuario or None
        try:
            with contextlib.redirect_stdout(salida):
                p.al_reloj()
                p._comando(texto)
        except pacto.ErrorPacto as e:
            print(f"Error: {e}", file=salida)
            fallo = True
        else:
            fallo = False
        finally:
            p.actor = None
        respuesta = salida.getvalue()
        respuesta = re.sub(r'\s*\(escribe "por qué se rechazó" para ver los valores\)', "", respuesta)
        respuesta = re.sub(r"\(Aviso: no entraste con ningún usuario[^)]*\)",
                           "(Sin 'usuario' la orden la da el dueño y no se revisan los permisos de usuario: "
                           "pon 'usuario' para probarlos.)", respuesta).strip()
        rechazo = getattr(p, "_rechazo", None)
        if rechazo and rechazo is not antes and not re.fullmatch(r"por qu[eé]\s+se\s+rechaz[oó]", texto, re.I):
            respuesta += "\n\nPor qué se rechazó:\n" + "\n".join(rechazo)
        if recargado:
            respuesta = "(El programa cambió: se cargó de nuevo y el mundo de prueba empezó desde los datos.)\n\n" + respuesta
        if fallo:
            raise Error(respuesta)
        return respuesta or "Listo."

    # ---------- MCP ----------
    def atender(self, mensaje):
        """Responde un mensaje JSON-RPC (None si es una notificación)."""
        metodo, ident, datos = mensaje.get("method"), mensaje.get("id"), mensaje.get("params") or {}
        if ident is None:
            return None  # notificaciones (initialized, cancelled...): no llevan respuesta
        if metodo == "initialize":
            resultado = {"protocolVersion": datos.get("protocolVersion") or VERSION_MCP,
                         "capabilities": {"tools": {}},
                         "serverInfo": {"name": "pacto", "version": pacto.VERSION},
                         "instructions": INSTRUCCIONES}
        elif metodo == "ping":
            resultado = {}
        elif metodo == "tools/list":
            resultado = {"tools": HERRAMIENTAS}
        elif metodo == "tools/call":
            resultado = self.llamar(datos.get("name"), datos.get("arguments") or {})
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"no conozco {metodo}"}}
        return {"jsonrpc": "2.0", "id": ident, "result": resultado}

    def llamar(self, nombre, argumentos):
        funciones = {"revisar": self.revisar, "ayuda": self.ayuda, "esquema": self.esquema, "orden": self.orden}
        if nombre not in funciones:
            return {"content": [{"type": "text", "text": f"no existe la herramienta {nombre}"}], "isError": True}
        validos = {"programa", "orden", "usuario"}
        try:
            texto = funciones[nombre](**{k: v for k, v in argumentos.items() if k in validos})
            return {"content": [{"type": "text", "text": texto}]}
        except (Error, pacto.ErrorPacto) as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except TypeError as e:
            return {"content": [{"type": "text", "text": f"datos mal puestos: {e}"}], "isError": True}
        except Exception as e:  # un fallo interno no debe tumbar el servidor
            return {"content": [{"type": "text", "text": f"falla interna de Pacto: {type(e).__name__}: {e}"}],
                    "isError": True}


def principal():
    salida = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stdout = sys.stderr  # lo que se imprima sin querer no debe ensuciar el canal MCP
    entrada = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    servidor = Servidor(sys.argv[1] if len(sys.argv) > 1 else None)
    for linea in entrada:
        if not linea.strip():
            continue
        try:
            mensaje = json.loads(linea)
        except ValueError:
            respuesta = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON mal formado"}}
        else:
            respuesta = servidor.atender(mensaje) if isinstance(mensaje, dict) else None
        if respuesta is not None:
            salida.write(json.dumps(respuesta, ensure_ascii=False, default=str) + "\n")
            salida.flush()


if __name__ == "__main__":
    principal()
