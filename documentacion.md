# Documentación de Pacto

> Actualizada el 17 de diciembre de 2026. Describe Pacto 2026.12.17 (`python3 pacto.py --version`).

Pacto es un lenguaje en español donde **no escribes pasos**. Declaras **qué debe ser siempre cierto**, y Pacto lo vigila.

Defines el mundo (**hechos** y **tipos**), lo que puede pasar (**sucesos**) y las reglas (**acuerdos**). Ninguna orden puede dejar el mundo en un estado inválido: si una orden rompe un acuerdo, se deshace entera.

Pacto es un prototipo: funciona, pero no es un producto terminado.

---

## 1. El modelo mental (léelo antes de cualquier código)

Imagina que el programa es un **mundo pequeño** con reglas firmes.

- Los **hechos** y los **tipos** son las cosas que existen en ese mundo (una cuenta, un producto, un usuario, una reserva…).
- Los **acuerdos** son las leyes del mundo: “el saldo nunca puede ser negativo”, “nadie puede tener más de dos libros prestados”, “una mesa solo puede tener una reserva activa”.
- Los **sucesos** son las acciones permitidas: retirar dinero, prestar un libro, crear una reserva, cancelar una clase…

Cuando alguien (tú, un usuario, un bot o una IA) da una orden, Pacto:

1. Intenta aplicarla.
2. Revisa si el mundo sigue cumpliendo todas las leyes.
3. Si alguna ley se rompe → **deshace toda la orden**. No queda nada a medias.
4. Si todo está bien → la orden se acepta y el mundo cambia.

La diferencia clave con la mayoría de los lenguajes:

| En la mayoría de lenguajes | En Pacto |
|---------------------------|----------|
| Escribes **cómo** hacer las cosas paso a paso | Declaras **qué debe ser siempre cierto** |
| Las reglas se repiten en muchos sitios (`if` dentro de retirar, dentro de transferir, dentro de pagar…) | La regla se escribe **una sola vez** y vale para todo |
| Es fácil olvidar una validación y dejar el sistema en un estado imposible | Es imposible dejar el mundo en un estado inválido |

Eso es todo el modelo mental. El resto de la documentación solo detalla cómo se escribe.

---

## 2. Por qué existe Pacto

En la mayoría de los sistemas las reglas de negocio quedan repartidas en el código. “El saldo nunca es negativo” se convierte en un `if` dentro de `retirar`, otro dentro de `transferir`, otro en el pago con tarjeta… Basta con que alguien agregue una operación nueva y olvide ese `if` para que el sistema quede en un estado imposible.

Pacto da la vuelta a esa idea:

- **La regla se escribe una sola vez** y vale para todas las operaciones (las de hoy y las que se agreguen mañana).
- **Ninguna orden deja el mundo en un estado inválido.**
- **El programa se explica solo.** Puede decir por qué un dato vale lo que vale, por qué se rechazó una orden, qué pasaría si se hace algo y qué hacer para llegar a una meta.
- **Se lee como se habla.** Las reglas están en español y se parecen a como las diría el dueño del negocio. Alguien que no programa puede leerlas y decir “eso está mal”.

La idea de fondo: en vez de escribir **cómo** hacer las cosas, se declara **qué debe ser siempre cierto**, y el lenguaje se encarga de que lo sea.

---

## 3. Cómo pensar un problema en Pacto

Antes de escribir código, haz estas cuatro preguntas en orden:

1. **¿Qué cosas existen en este mundo?**  
   (cuentas, productos, usuarios, reservas, clases, pedidos…)  
   → Esos serán tus **hechos** o **tipos**.

2. **¿Qué debe ser siempre cierto?**  
   (el saldo ≥ 0, no hay existencias negativas, un socio máximo 2 libros, una mesa solo una reserva activa…)  
   → Esos serán tus **acuerdos**.

3. **¿Qué acciones están permitidas?**  
   (retirar, depositar, prestar, devolver, crear reserva, cancelar clase…)  
   → Esos serán tus **sucesos**.

4. **¿Qué se calcula solo?**  
   (total del carrito, si está atrasado, si es premium…)  
   → Esos serán datos con `es`.

Si empiezas por los sucesos (las acciones) sin haber pensado primero las reglas, probablemente escribas de forma más imperativa y pierdas la ventaja de Pacto.

---

## 4. Tu primer programa (guiado)

Vamos a hacer el ejemplo más simple posible: una cuenta que no puede quedar en negativo.

Guarda este texto como `cuenta.pacto` y ejecútalo con:

```bash
python3 pacto.py cuenta.pacto
```

```pacto
# 1. El mundo: una cuenta con saldo inicial
hecho cuenta:
    saldo = 100

# 2. La ley del mundo
acuerdo saldo_positivo:
    siempre cuenta.saldo >= 0
    si no: "el saldo nunca puede ser negativo"

# 3. Las acciones permitidas
suceso retirar(monto):
    cuenta.saldo -= monto

suceso depositar(monto):
    cuenta.saldo += monto

# 4. Probamos
depositar(50)
retirar(30)
retirar(200)     # esto se rechaza
mostrar cuenta
```

Qué ocurre:

- Primero el saldo queda en 150 (100 + 50).
- Luego en 120 (150 − 30).
- El retiro de 200 se **rechaza completo**. El saldo no cambia. Queda en 120.
- Pacto te dice que se rompió el acuerdo `saldo_positivo`.

Observa lo importante: **no escribiste ningún `if` dentro de `retirar`**. La regla está fuera, una sola vez, y protege todas las operaciones (las de ahora y las que agregues después).

---

## 5. El ciclo de trabajo real

Así se trabaja normalmente con Pacto:

1. **Escribes** hechos, acuerdos y sucesos.
2. **Pruebas** órdenes (en la terminal o por la API).
3. Cuando algo se rechaza, preguntas:
   - `por qué se rechazó` → te dice exactamente qué regla falló y con qué valores.
4. Cuando quieres entender un valor:
   - `por qué cuenta.saldo` → te explica de dónde salió.
5. Cuando quieres probar sin cambiar nada:
   - `qué pasa si retirar(500)`
6. Cuando tienes una meta:
   - `lograr cuenta.saldo >= 200`
7. Ajustas las reglas o los sucesos y vuelves a probar.

Este ciclo (escribir → probar → explicar → ajustar) es el corazón del uso diario de Pacto.

---

## 6. Para qué programas sirve

Pacto encaja donde hay **reglas que no se pueden romper** y **cosas que cambian de estado**. Ejemplos que ya existen en este proyecto:

| Programa | Qué muestra |
|---|---|
| `cuenta.pacto`, `carrito.pacto` | Lo básico: un límite, un cálculo, un descuento |
| `inventario.pacto` | Ventas que no dejan existencias negativas; `por qué` y `lograr` |
| `usuarios.pacto`, `biblioteca.pacto` | Altas y bajas, correos únicos, préstamos con límite |
| `gimnasio/` | Clases con cupo, reservas, cancelaciones en cadena, permisos por rol |
| `punto_de_venta/` | Ventas, caja, cierre del día, empleados |
| `consultorio/` | Citas médicas sin choques de horario |
| `alquiler/` | Alquiler de equipos con atrasos y multas |
| `transporte/` | Viajes tipo Uber con página para conductores y pedidos por WhatsApp |
| `gastos/` | Presupuesto personal por categoría y por mes |

Otros casos que encajan bien:

- Reservas y turnos (canchas, salones, mesas, citas)
- Inventarios y almacenes
- Flujos de aprobación (solicitud → aprobado → pagado)
- Membresías y suscripciones
- Préstamos (libros, herramientas, dinero)
- Tickets y tareas con estados
- Cualquier regla sensible donde un error cuesta caro (dinero, salud, cupos)

**Donde no encaja (hoy):** videojuegos, cálculo científico, análisis de grandes volúmenes de datos, páginas sin reglas de negocio, o sistemas con millones de usuarios concurrentes (Pacto procesa las órdenes una a una).

---

## 7. Pacto en la era de la IA

Hoy una IA puede escribir código y también actuar: contestar a un cliente, registrar un pedido, mover dinero. El problema es la confianza.

Pacto ofrece algo que encaja especialmente bien con agentes:

- **Barandas firmes.** Una IA solo puede actuar a través de los sucesos declarados. Cada orden pasa por los acuerdos. Aunque el agente se equivoque o lo engañen, no puede dejar el saldo negativo ni vender lo que no hay.
- **Permisos iguales para humanos y bots.** Un bot es un usuario con su rol.
- **Pensar antes de actuar.** `qué pasa si` y `/api/simular` permiten probar sin cambiar nada.
- **Explicaciones legibles.** Cuando algo se rechaza, Pacto dice qué regla y con qué valores. El agente puede traducirlo al usuario.
- **Planificar.** `lograr` busca una secuencia de sucesos que cumpla una meta.
- **El esquema como manual.** `GET /api/esquema` describe todo el mundo del programa para que un agente sepa qué puede hacer.
- **Auditoría.** El historial guarda quién hizo cada cambio (también si fue un bot).

La IA aporta la conversación y la flexibilidad; Pacto aporta las reglas firmes y las explicaciones.

**Con honestidad:** todavía no hay un conector MCP listo, `lograr` no siempre encuentra todos los planes posibles, y faltan algunas reglas (por ejemplo comparar fácilmente dos hechos del mismo tipo que se solapan en horario). Es un prototipo.

---

## Cómo leer los ejemplos

A partir de aquí cada funcionalidad trae ejemplos **fácil**, **medio** y **complicado**.  
Cada ejemplo es un programa completo. Guárdalo como `ejemplo.pacto` y ejecútalo con:

```bash
python3 pacto.py ejemplo.pacto
```

---

## Índice

1. [Hechos](#1-hechos)
2. [Acuerdos: reglas que siempre se cumplen](#2-acuerdos-reglas-que-siempre-se-cumplen)
3. [Cálculos automáticos (`es`)](#3-cálculos-automáticos-es)
4. [Sucesos](#4-sucesos)
5. [Tipos: crear, cambiar, eliminar y listar](#5-tipos-crear-cambiar-eliminar-y-listar)
6. [Reglas para cada hecho (`cada` y `cuando`)](#6-reglas-para-cada-hecho-cada-y-cuando)
7. [Valores únicos](#7-valores-únicos)
8. [Funciones y cuentas](#8-funciones-y-cuentas)
9. [Estados y transiciones](#9-estados-y-transiciones)
10. [Condiciones de una acción](#10-condiciones-de-una-acción)
11. [Consecuencias](#11-consecuencias)
12. [Integridad al eliminar](#12-integridad-al-eliminar)
13. [Tiempo](#13-tiempo)
14. [Claves y entrar](#14-claves-y-entrar)
15. [Permisos](#15-permisos)
16. [Valores del contexto (`actor`)](#16-valores-del-contexto-actor)
17. [Quién ve qué (`ver`)](#17-quién-ve-qué-ver)
18. [Avisos](#18-avisos)
19. [Preguntarle a Pacto](#19-preguntarle-a-pacto)
20. [Pedirle metas (`lograr`)](#20-pedirle-metas-lograr)
21. [Historial](#21-historial)
22. [Memoria (base de datos)](#22-memoria-base-de-datos)
23. [Programas en varios archivos (`usar`)](#23-programas-en-varios-archivos-usar)
24. [Funciones de extensiones](#24-funciones-de-extensiones)
25. [Modo servidor (API web)](#25-modo-servidor-api-web)
26. [Revisiones al cargar](#26-revisiones-al-cargar)
27. [Migraciones](#27-migraciones)
28. [Al llegar una hora (`cuando llega`)](#28-al-llegar-una-hora-cuando-llega)
29. [Enviar avisos a otros servicios](#29-enviar-avisos-a-otros-servicios)
30. [Propuestas al rechazar ("Se puede así")](#30-propuestas-al-rechazar-se-puede-así)
31. [Descubrir reglas (`descubrir`)](#31-descubrir-reglas-descubrir)
32. [Aprender de los rechazos (`rechazos`)](#32-aprender-de-los-rechazos-rechazos)
33. [Pacto y la IA (servidor MCP)](#33-pacto-y-la-ia-servidor-mcp)
34. [El reglamento (`reglamento`)](#34-el-reglamento-reglamento)
35. [Horarios que no se cruzan (`no se cruzan`)](#35-horarios-que-no-se-cruzan-no-se-cruzan)

---

## 1. Hechos

Un **hecho** es una cosa concreta con nombre propio y sus datos. Existe desde el principio del programa.

**Fácil** — un hecho con dos datos:

```pacto
hecho tienda:
    nombre = "La Esquina"
    caja = 0

mostrar tienda
```

**Medio** — distintos tipos de datos y un hecho que apunta a otro:

```pacto
hecho ana:
    nombre = "Ana"

hecho tienda:
    encargada = ana
    abierta = verdadero
    productos = ["pan", "leche"]

mostrar tienda
```

`encargada = ana` no copia a Ana: apunta a ella. Si Ana cambia, la tienda ve el cambio.

**Complicado** — cambiar varios datos en una sola orden (todo o nada) y preguntar de dónde salió un valor:

```pacto
hecho tienda:
    caja = 0
    abierta = falso

cambiar tienda.caja = 500, tienda.abierta = verdadero
mostrar tienda
por qué tienda.caja
```

---

## 2. Acuerdos: reglas que siempre se cumplen

Un **acuerdo** agrupa reglas. `siempre` es un límite: si una orden lo rompe, la orden se deshace completa. `si no:` es el mensaje que ve el usuario.

**Fácil** — el saldo nunca es negativo:

```pacto
hecho cuenta:
    saldo = 100

acuerdo saldo_positivo:
    siempre cuenta.saldo >= 0
    si no: "el saldo nunca puede ser negativo"

suceso retirar(monto):
    cuenta.saldo -= monto

retirar(30)
retirar(500)
mostrar cuenta
```

El segundo retiro se rechaza y el saldo queda en 70.

**Medio** — varias reglas en un acuerdo:

```pacto
hecho termostato:
    grados = 20
    modo = "normal"

acuerdo seguridad:
    siempre termostato.grados >= 10 y termostato.grados <= 30
    si no: "la temperatura debe estar entre 10 y 30"
    siempre termostato.modo en ["normal", "ahorro", "fiesta"]
    si no: "ese modo no existe"

cambiar termostato.grados = 35
cambiar termostato.modo = "turbo"
cambiar termostato.grados = 25
mostrar termostato
```

**Complicado** — reglas entre dos hechos. La orden se acepta o se rechaza entera:

```pacto
hecho corriente:
    saldo = 100

hecho ahorro:
    saldo = 50

acuerdo limites:
    siempre corriente.saldo >= 0 y ahorro.saldo >= 0
    si no: "ninguna cuenta puede quedar en negativo"
    siempre ahorro.saldo >= 20 o corriente.saldo >= 200
    si no: "el ahorro no baja de 20, salvo que la corriente tenga 200 o más"

suceso transferir(desde, hacia, monto):
    desde.saldo -= monto
    hacia.saldo += monto

transferir(ahorro, corriente, 40)
transferir(corriente, ahorro, 30)
transferir(ahorro, corriente, 50)
mostrar corriente
mostrar ahorro
```

---

## 3. Cálculos automáticos (`es`)

`hecho.dato es expresión` crea un dato que Pacto calcula solo y mantiene al día. Nadie lo escribe a mano.

**Fácil**:

```pacto
hecho cuenta:
    saldo = 900

acuerdo premium:
    cuenta.premium es cuenta.saldo > 1000

suceso depositar(monto):
    cuenta.saldo += monto

depositar(200)
mostrar cuenta
```

**Medio** — un cálculo que usa otro:

```pacto
hecho carrito:
    precios = [20, 30, 10]
    cupon = falso

acuerdo totales:
    carrito.subtotal es suma(carrito.precios)
    carrito.total es carrito.subtotal * 0.9 si carrito.cupon sino carrito.subtotal

cambiar carrito.cupon = verdadero
mostrar carrito
```

**Complicado** — cadena de cálculos + explicación:

```pacto
hecho examen:
    puntos = 72
    extra = 0

acuerdo notas:
    examen.total es minimo(examen.puntos + examen.extra, 100)
    examen.letra es "A" si examen.total >= 90 sino "B" si examen.total >= 80 sino "C" si examen.total >= 70 sino "F"
    examen.aprobado es examen.letra != "F"

cambiar examen.extra = 30
mostrar examen
por qué examen.aprobado
```

**Un cálculo no se declara en el `tipo` ni en el `hecho`.** El dato existe porque hay una línea `es` en un acuerdo. Si lo escribes también en el `tipo`, sería un dato que alguien llena a mano, que es justo lo que el cálculo evita.

**Con un tipo** — `tipo.dato es expresión` calcula el dato para cada hecho de ese tipo. Aquí `efecto` y `stock` no están en ningún `tipo`: salen del acuerdo.

```pacto
tipo producto:
    nombre
    precio = 0

tipo movimiento:
    producto
    concepto
    unidades

acuerdo inventario:
    movimiento.efecto es -movimiento.unidades si movimiento.concepto == "salida" sino movimiento.unidades
    producto.stock es sumar(movimiento.efecto donde movimiento.producto == producto)
    producto.valor es producto.stock * producto.precio
    siempre cada producto.stock >= 0
    si no: "no hay suficiente stock"

crear producto pan(nombre="Pan", precio=2)
crear movimiento m1(producto=pan, concepto="entrada", unidades=10)
crear movimiento m2(producto=pan, concepto="salida", unidades=3)
mostrar pan
crear movimiento m3(producto=pan, concepto="salida", unidades=20)
por qué pan.stock
```

- Cada movimiento tiene su `efecto`: las unidades, o las unidades en negativo si es una salida.
- Cada producto tiene su `stock`: la suma de los `efecto` de sus movimientos. `pan` queda con 7.
- `m3` se rechaza: dejaría el stock en -13, y el acuerdo no lo permite.
- `por qué pan.stock` muestra de qué movimientos sale el 7.

---

## 4. Sucesos

Un **suceso** es una operación permitida. Cambia hechos; los acuerdos deciden si el resultado es válido.

**Fácil**:

```pacto
hecho alcancia:
    monedas = 0

suceso meter(n):
    alcancia.monedas += n

meter(5)
meter(3)
mostrar alcancia
```

**Medio** — con tipos de datos:

```pacto
hecho tienda:
    nombre = "La Esquina"
    caja = 0

suceso renombrar(nuevo: texto):
    tienda.nombre = nuevo

suceso cobrar(monto: numero):
    tienda.caja += monto

renombrar("Don Pepe")
cobrar("mucho")   # se rechaza
cobrar(30)
mostrar tienda
```

**Complicado** — un suceso que recibe un hecho:

```pacto
hecho manzanas:
    cantidad = 10
    precio = 2

hecho peras:
    cantidad = 5
    precio = 3

hecho tienda:
    caja = 0

acuerdo sin_negativos:
    siempre manzanas.cantidad >= 0 y peras.cantidad >= 0
    si no: "no hay suficientes unidades"

suceso vender(producto, unidades):
    producto.cantidad -= unidades
    tienda.caja += unidades * producto.precio

vender(manzanas, 8)
vender(peras, 10)   # se rechaza
mostrar tienda
```

---

## 5. Tipos: crear, cambiar, eliminar y listar

Un **tipo** es un molde. Los datos sin valor son obligatorios al crear; los que tienen valor son el valor por defecto.

**Fácil**:

```pacto
tipo contacto:
    nombre
    telefono

crear contacto ana(nombre="Ana", telefono="555-1111")
crear contacto luis(nombre="Luis", telefono="555-2222")
listar contacto
```

**Medio**:

```pacto
tipo usuario:
    nombre
    edad
    rol = "lector"

crear usuario ana(nombre="Ana", edad=30)
crear usuario luis(nombre="Luis")          # se rechaza (falta edad)
crear usuario eva(nombre="Eva", edad=25, rol="admin")
cambiar ana.rol = "admin"
listar usuario donde usuario.rol == "admin"
eliminar eva
listar usuario
```

**Complicado** — un suceso que crea hechos nuevos:

```pacto
tipo producto:
    nombre
    cantidad = 0

tipo movimiento:
    producto
    unidades

acuerdo stock:
    siempre cada producto.cantidad >= 0
    si no: "no hay suficientes unidades"

suceso entrada(p: producto, n: numero):
    p.cantidad += n
    crear movimiento(producto=p, unidades=n)

suceso salida(p: producto, n: numero):
    p.cantidad -= n
    crear movimiento(producto=p, unidades=-n)

crear producto pan(nombre="Pan")
entrada(pan, 10)
salida(pan, 4)
salida(pan, 50)    # se rechaza
listar movimiento
mostrar pan
```

**Un dato que se llama como un tipo apunta a ese tipo.** En el ejemplo, `movimiento.producto`
se llama como el tipo `producto`, así que Pacto exige que sea un producto. Lo vigila en cada
orden: al crear, al cambiar y dentro de un suceso.

```pacto
tipo categoria:
    nombre

tipo institucion:
    nombre

tipo producto:
    nombre
    categoria
    institucion = ""     # opcional: puede quedar vacío porque su valor por defecto es ""

crear categoria utiles(nombre="Útiles")
crear institucion sanjose(nombre="San José")
crear producto lapiz(nombre="Lápiz", categoria=utiles)                    # bien
crear producto regla(nombre="Regla", categoria=sanjose)                   # se rechaza
crear producto goma(nombre="Goma", categoria="útiles")                    # se rechaza
```

```
✘ crear producto regla(nombre="Regla", categoria=sanjose) — error
    regla.categoria debe apuntar a un hecho de tipo categoria, y sanjose es de tipo institucion
✘ crear producto goma(nombre="Goma", categoria="útiles") — error
    goma.categoria debe apuntar a un hecho de tipo categoria, y es el texto "útiles"
```

Si un dato guarda otra cosa (un texto, un número), no lo llames como un tipo.

**Un texto donde va un número.** Si una regla compara o suma un dato y ese dato es de otra
clase, Pacto rechaza la orden y dice cuál dato es:

```
✘ crear producto p2(nombre="Otra", costo="caro") — error
    línea 11: no se puede usar > entre un texto y un número: p2.costo es un texto ("caro")
```

Los números se escriben sin comillas (`costo=24500`) y los textos con comillas (`talla="4"`).

---

## 6. Reglas para cada hecho (`cada` y `cuando`)

`siempre cada tipo.dato ...` revisa la regla en todos los hechos de ese tipo.  
`... cuando condición` la limita a los que cumplen la condición.

**Fácil**:

```pacto
tipo producto:
    nombre
    precio

acuerdo precios:
    siempre cada producto.precio > 0
    si no: "el precio debe ser mayor que cero"

crear producto pan(nombre="Pan", precio=10)
crear producto gratis(nombre="Muestra", precio=0)  # se rechaza
listar producto
```

**Medio**:

```pacto
tipo usuario:
    nombre
    edad
    rol = "lector"

acuerdo edades:
    siempre cada usuario.edad >= 18
    si no: "debe ser mayor de edad"
    siempre cada usuario.edad >= 21 cuando usuario.rol == "admin"
    si no: "un administrador debe tener al menos 21"

crear usuario ana(nombre="Ana", edad=19)
cambiar ana.rol = "admin"     # se rechaza
crear usuario luis(nombre="Luis", edad=30, rol="admin")
listar usuario
```

**Complicado** — `cada` sobre un dato calculado:

```pacto
tipo socio:
    nombre

tipo libro:
    titulo
    prestado_a = ""

acuerdo prestamos:
    socio.prestados es contar(libro donde libro.prestado_a == socio)
    siempre cada socio.prestados <= 2
    si no: "un socio puede tener máximo 2 libros"

suceso prestar(l: libro, s: socio):
    l.prestado_a = s

crear socio ana(nombre="Ana")
crear libro l1(titulo="Rayuela")
crear libro l2(titulo="Ficciones")
crear libro l3(titulo="Pedro Páramo")
prestar(l1, ana)
prestar(l2, ana)
prestar(l3, ana)   # se rechaza
mostrar ana
```

---

## 7. Valores únicos

`siempre tipo.dato es único` prohíbe repetidos.  
`siempre a.x y a.y juntos son únicos` prohíbe repetir la combinación.

**Fácil**:

```pacto
tipo usuario:
    nombre
    correo

acuerdo correos:
    siempre usuario.correo es único
    si no: "ese correo ya está registrado"

crear usuario ana(nombre="Ana", correo="ana@correo.com")
crear usuario otra(nombre="Ana B", correo="ANA@correo.com")  # se rechaza
listar usuario
```

**Medio**:

```pacto
tipo alumna:
    nombre

tipo curso:
    nombre

tipo inscripcion:
    alumna
    curso

acuerdo sin_repetir:
    siempre inscripcion.alumna y inscripcion.curso juntos son únicos
    si no: "ya está inscrita en ese curso"

crear alumna ana(nombre="Ana")
crear curso yoga(nombre="Yoga")
crear curso pilates(nombre="Pilates")
crear inscripcion i1(alumna=ana, curso=yoga)
crear inscripcion i2(alumna=ana, curso=pilates)
crear inscripcion i3(alumna=ana, curso=yoga)  # se rechaza
listar inscripcion
```

**Complicado** — único solo entre los activos:

```pacto
tipo mesa:
    numero

tipo reserva:
    mesa
    estado = "activa"

acuerdo una_por_mesa:
    siempre reserva.mesa es único cuando reserva.estado == "activa"
    si no: "esa mesa ya está reservada"

suceso cancelar(r: reserva):
    r.estado = "cancelada"

crear mesa m1(numero=1)
crear reserva r1(mesa=m1)
crear reserva r2(mesa=m1)   # se rechaza
cancelar(r1)
crear reserva r3(mesa=m1)   # ahora sí
listar reserva
```

---

## 8. Funciones y cuentas

Funciones disponibles: `suma`, `largo`, `minimo`, `maximo`, `redondear`, `absoluto`, `contar`, `sumar`.

`redondear` y los números que muestra Pacto redondean como en un negocio: un 5 sube (`redondear(2.5)` da 3 y 0.125 se muestra 0.13). En `sumar`, el dato puede ir a cualquier lado: `sumar(2 * linea.precio)` es lo mismo que `sumar(linea.precio * 2)`.

**Fácil**:

```pacto
hecho notas:
    lista = [8, 6, 10]

acuerdo resumen:
    notas.total es suma(notas.lista)
    notas.cuantas es largo(notas.lista)
    notas.mejor es maximo(notas.lista)

mostrar notas
```

**Medio**:

```pacto
tipo empleado:
    nombre
    sueldo
    activo = verdadero

hecho empresa:
    nombre = "Acme"

acuerdo cuentas:
    empresa.empleados es contar(empleado)
    empresa.activos es contar(empleado donde empleado.activo)
    empresa.nomina es sumar(empleado.sueldo donde empleado.activo)
    empresa.promedio es redondear(empresa.nomina / empresa.activos, 2) si empresa.activos > 0 sino 0

crear empleado ana(nombre="Ana", sueldo=1000)
crear empleado luis(nombre="Luis", sueldo=1500)
crear empleado eva(nombre="Eva", sueldo=1250, activo=falso)
mostrar empresa
```

**Complicado**:

```pacto
tipo venta:
    cliente

tipo linea:
    venta
    unidades
    precio

hecho tienda:
    nombre = "La Esquina"

acuerdo totales:
    venta.total es sumar(linea.unidades * linea.precio donde linea.venta == venta)
    venta.lineas es contar(linea donde linea.venta == venta)
    tienda.vendido es sumar(venta.total)
    siempre cada venta.total <= 1000
    si no: "una venta no puede pasar de 1000"

crear venta v1(cliente="Ana")
crear venta v2(cliente="Luis")
crear linea a(venta=v1, unidades=2, precio=50)
crear linea b(venta=v1, unidades=1, precio=30)
crear linea c(venta=v2, unidades=10, precio=200)  # se rechaza
mostrar v1
mostrar tienda
```

**Reservar sin escribir "devolver"** — en vez de restar y sumar el stock en cada suceso, se
calcula lo reservado con `sumar`. Al agregar una línea "listo" el disponible baja; al quitarla o
descartar el carrito (una consecuencia), vuelve solo, en la misma cantidad. Y `por qué` dice
qué líneas lo tienen tomado.

```pacto
tipo inventario:
    nombre
    cantidad

tipo carrito:
    estado = "abierto"

tipo linea:
    carrito
    inventario
    cantidad
    estado

acuerdo stock:
    inventario.reservado es sumar(linea.cantidad donde linea.inventario == inventario y linea.estado == "listo")
    inventario.disponible es inventario.cantidad - inventario.reservado
    siempre cada inventario.disponible >= 0
    si no: "no hay suficiente stock"
    linea.estado empieza en "listo", "pendiente"
    linea.estado pasa de "listo" a "descartado"
    linea.estado pasa de "pendiente" a "descartado"
    carrito.estado pasa de "abierto" a "descartado"
    linea.estado pasa a "descartado" cuando su carrito.estado pasa a "descartado"

suceso agregar(c: carrito, i: inventario, n: numero):
    crear linea(carrito=c, inventario=i, cantidad=n, estado="listo")

suceso descartar(c: carrito):
    c.estado = "descartado"

crear inventario camisa(nombre="Camisa", cantidad=1)
crear carrito k1()
crear carrito k2()
agregar(k1, camisa, 1)
agregar(k2, camisa, 1)     # se rechaza: no hay
descartar(k1)
agregar(k2, camisa, 1)     # ahora sí
por qué camisa.disponible
```


**Un saldo que nadie guarda** — el saldo a favor de un cliente no es un número que se suma y se
resta a mano: se calcula con lo que pasó. Lo que pagó de más en sus ventas (por ejemplo, porque
se canceló un producto) menos lo que ya usó. Una regla impide usar más del que tiene, y
`por qué cliente.saldo_a_favor` dice de dónde salió.

```pacto
tipo cliente:
    nombre

tipo venta:
    cliente
    valor

tipo abono:
    venta
    monto
    forma = "efectivo"

acuerdo saldos:
    venta.abonado es sumar(abono.monto donde abono.venta == venta)
    venta.pagado_de_mas es maximo(0, venta.abonado - venta.valor)
    abono.cliente es abono.venta.cliente
    cliente.ganado es sumar(venta.pagado_de_mas donde venta.cliente == cliente)
    cliente.usado es sumar(abono.monto donde abono.cliente == cliente y abono.forma == "saldo a favor")
    cliente.saldo_a_favor es cliente.ganado - cliente.usado
    siempre cada cliente.saldo_a_favor >= 0
    si no: "el cliente no tiene tanto saldo a favor"

crear cliente juan(nombre="Juan")
crear venta v1(cliente=juan, valor=100)
crear abono a1(venta=v1, monto=100)
cambiar v1.valor = 60                                       # se canceló algo: 40 a favor
crear venta v2(cliente=juan, valor=50)
crear abono a2(venta=v2, monto=50, forma="saldo a favor")   # se rechaza: solo tiene 40
crear abono a2(venta=v2, monto=40, forma="saldo a favor")
mostrar juan
```


**Mover entre lugares sin sumar ni restar** — un traslado de una sucursal a otra no le resta
a una y le suma a la otra: el stock de cada una se calcula con los traslados según su estado. Al
aceptarlo, sale del origen; al recibirlo, entra al destino; si se rechaza, nunca contó. Y la
regla de siempre (`disponible >= 0`) impide aceptar un traslado que el origen ya no puede cubrir.

```pacto
tipo inventario:
    lugar
    cantidad

tipo traslado:
    origen
    destino
    cantidad
    estado = "pendiente"

acuerdo stock:
    inventario.salen es sumar(traslado.cantidad donde traslado.origen == inventario y traslado.estado en ["en_camino", "entregado"])
    inventario.entran es sumar(traslado.cantidad donde traslado.destino == inventario y traslado.estado == "entregado")
    inventario.stock es inventario.cantidad - inventario.salen + inventario.entran
    siempre cada inventario.stock >= 0
    si no: "no hay suficiente stock"
    traslado.estado pasa de "pendiente" a "en_camino"
    traslado.estado pasa de "pendiente" a "rechazado"
    traslado.estado pasa de "en_camino" a "entregado"

suceso aceptar(t: traslado):
    t.estado = "en_camino"

suceso recibir(t: traslado):
    t.estado = "entregado"

crear inventario norte(lugar="Norte", cantidad=5)
crear inventario centro(lugar="Centro", cantidad=0)
crear traslado t1(origen=norte, destino=centro, cantidad=3)
crear traslado t2(origen=norte, destino=centro, cantidad=4)
aceptar(t1)
aceptar(t2)       # se rechaza: a Norte solo le quedan 2
recibir(t1)
mostrar centro
```


---

## 9. Estados y transiciones

`tipo.dato pasa de A a B` declara un salto permitido. Cualquier otro cambio se rechaza.

**Fácil**:

```pacto
tipo pedido:
    cliente
    estado = "pendiente"

acuerdo pasos:
    pedido.estado pasa de "pendiente" a "enviado"
    pedido.estado pasa de "enviado" a "entregado"

crear pedido p1(cliente="Ana")
cambiar p1.estado = "enviado"
cambiar p1.estado = "pendiente"   # se rechaza
cambiar p1.estado = "entregado"
mostrar p1
```

**Medio**:

```pacto
tipo pedido:
    cliente
    direccion = ""
    estado

acuerdo pasos:
    pedido.estado empieza en "pendiente"
    pedido.estado pasa de "pendiente" a "enviado" solo si pedido.direccion != ""
    si no: "no se puede enviar sin dirección"
    pedido.estado pasa de "pendiente" a "cancelado"

crear pedido p1(cliente="Ana", estado="enviado")  # se rechaza
crear pedido p2(cliente="Ana", estado="pendiente")
cambiar p2.estado = "enviado"                     # se rechaza (sin dirección)
cambiar p2.direccion = "Calle 5"
cambiar p2.estado = "enviado"
mostrar p2
```

**Complicado** — varios caminos y límite de reaperturas:

```pacto
tipo ticket:
    asunto
    estado = "abierto"
    reaperturas = 0

acuerdo flujo:
    ticket.estado pasa de "abierto" a "en_proceso"
    ticket.estado pasa de "en_proceso" a "resuelto"
    ticket.estado pasa de "resuelto" a "abierto" solo si ticket.reaperturas <= 2
    si no: "un ticket se reabre máximo 2 veces"
    ticket.estado pasa de "abierto" a "cancelado"
    ticket.estado pasa de "en_proceso" a "cancelado"

suceso atender(t: ticket):
    t.estado = "en_proceso"

suceso resolver(t: ticket):
    t.estado = "resuelto"

suceso reabrir(t: ticket):
    t.estado = "abierto"
    t.reaperturas += 1

crear ticket t1(asunto="No funciona la impresora")
atender(t1)
resolver(t1)
reabrir(t1)
atender(t1)
resolver(t1)
reabrir(t1)
atender(t1)
resolver(t1)
reabrir(t1)               # se rechaza (tercera reapertura)
cambiar t1.estado = "cancelado"  # también se rechaza (no está declarado desde "resuelto")
mostrar t1
```

**Dos finales para lo mismo, sin `si`** — un carrito listo termina como venta directa o como
apartado. Son dos sucesos, y las reglas deciden cuál se puede: la directa no acepta productos
pendientes (condición de la transición), y al venderla sus productos pasan solos a "entregado"
(consecuencia con `solo si`). En el apartado, el cliente se lleva un producto solo si lo
entregado no pasa de lo abonado.

```pacto
tipo carrito:
    estado = "listo"

tipo linea:
    carrito
    precio
    estado

tipo venta:
    carrito
    abonado

acuerdo ventas:
    carrito.pendientes es contar(linea donde linea.carrito == carrito y linea.estado == "pendiente")
    carrito.entregado es sumar(linea.precio donde linea.carrito == carrito y linea.estado == "entregado")
    venta.entregado es venta.carrito.entregado
    siempre cada venta.entregado <= venta.abonado
    si no: "lo entregado no puede pasar de lo abonado"

    carrito.estado pasa de "listo" a "vendido" solo si carrito.pendientes == 0
    si no: "una venta directa no puede llevar pendientes: hazla apartado"
    carrito.estado pasa de "listo" a "apartado"
    linea.estado empieza en "listo", "pendiente"
    linea.estado pasa de "listo" a "entregado"
    linea.estado pasa a "entregado" cuando su carrito.estado pasa a "vendido" solo si linea.estado == "listo"

suceso vender(c: carrito):
    c.estado = "vendido"

suceso apartar(c: carrito, monto: numero):
    c.estado = "apartado"
    crear venta(carrito=c, abonado=monto)

suceso entregar(l: linea):
    l.estado = "entregado"

crear carrito k1()
crear linea l1(carrito=k1, precio=30, estado="listo")
crear linea l2(carrito=k1, precio=50, estado="pendiente")
vender(k1)                 # se rechaza: tiene un pendiente
apartar(k1, 20)
entregar(l1)               # se rechaza: 30 es más que los 20 abonados
cambiar venta1.abonado = 40
entregar(l1)
```

**Un paso opcional en medio** — producción quiere avisar "ya lo empecé" sin que sea obligatorio.
Basta con declarar los dos caminos: de "pendiente" se puede ir directo a "producido" o pasar antes
por "en_produccion". La hora de cada paso se pone sola (consecuencia del mismo hecho), y lo que
depende de que nadie lo haya empezado (cancelar) se escribe como condición de esa acción. Ningún
suceso tiene un `si`.

```pacto
tipo linea:
    estado = "pendiente"
    empezado_en = ""
    producido_en = ""

acuerdo produccion:
    linea.estado pasa de "pendiente" a "en_produccion"
    linea.estado pasa de "en_produccion" a "producido"
    linea.estado pasa de "pendiente" a "producido"       # empezar es opcional
    linea.estado pasa de "pendiente" a "cancelado"
    linea.empezado_en pasa a ahora cuando linea.estado pasa a "en_produccion"
    linea.producido_en pasa a ahora cuando linea.estado pasa a "producido"

    siempre empezar solo si l.estado == "pendiente"
    si no: "ya se empezó o ya está hecho"
    siempre producir solo si l.estado en ["pendiente", "en_produccion"]
    si no: "solo se produce lo que falta"

suceso empezar(l: linea):
    l.estado = "en_produccion"

suceso producir(l: linea):
    l.estado = "producido"

suceso cancelar(l: linea):
    l.estado = "cancelado"

crear linea l1()
crear linea l2()
empezar(l1)
cancelar(l1)               # se rechaza: no hay salto de "en_produccion" a "cancelado"
producir(l1)
producir(l2)               # directo, sin empezar
```

Que no se cancele lo empezado no lo dice un `si`: lo dice que no existe el salto de
"en_produccion" a "cancelado". `por qué l1.empezado_en` muestra que lo puso el acuerdo cuando
`l1.estado` pasó a "en_produccion".


---

## 10. Condiciones de una acción

`siempre <acción> solo si <condición>` revisa algo **antes** de ejecutar la orden.

**Fácil**:

```pacto
hecho cuenta:
    saldo = 1000

acuerdo cajero:
    siempre retirar solo si monto <= 500
    si no: "el cajero entrega máximo 500 por vez"

suceso retirar(monto):
    cuenta.saldo -= monto

retirar(800)   # se rechaza
retirar(300)
mostrar cuenta
```

**Medio**:

```pacto
tipo libro:
    titulo
    prestado_a = ""

acuerdo prestamos:
    libro.disponible es libro.prestado_a == ""
    siempre prestar solo si l.disponible
    si no: "ese libro ya está prestado"

suceso prestar(l: libro, quien: texto):
    l.prestado_a = quien

crear libro l1(titulo="Rayuela")
prestar(l1, "Ana")
prestar(l1, "Luis")   # se rechaza
mostrar l1
```

**Complicado**:

```pacto
tipo clase:
    nombre
    abierta = verdadero

tipo reserva:
    alumno
    clase

acuerdo reservas:
    siempre crear reserva solo si reserva.clase.abierta
    si no: "esa clase está cerrada"
    siempre mover solo si c.abierta
    si no: "no te puedes cambiar a una clase cerrada"

suceso mover(r: reserva, c: clase):
    r.clase = c

crear clase yoga(nombre="Yoga")
crear clase box(nombre="Box", abierta=falso)
crear reserva r1(alumno="Ana", clase=yoga)
crear reserva r2(alumno="Luis", clase=box)  # se rechaza
mover(r1, box)                              # se rechaza
cambiar box.abierta = verdadero
mover(r1, box)
mostrar r1
```

**Un dato que solo cambia con sucesos** — `solo si falso` cierra una acción para todos. Así el
stock solo se mueve con `entrada` y `salida`, y cada movimiento queda registrado (un suceso
puede crear y cambiar lo que una orden a mano no puede):

```pacto
tipo producto:
    nombre
    cantidad = 0

tipo movimiento:
    producto
    unidades

acuerdo stock:
    siempre cada producto.cantidad >= 0
    si no: "no hay suficiente stock"
    siempre cambiar producto.cantidad solo si falso
    si no: "la cantidad solo cambia con entrada o salida"
    siempre crear movimiento solo si falso
    si no: "los movimientos los crean entrada y salida"
    siempre eliminar movimiento solo si falso
    si no: "un movimiento no se borra"

suceso entrada(p: producto, n: numero):
    p.cantidad += n
    crear movimiento(producto=p, unidades=n)

crear producto pan(nombre="Pan")
entrada(pan, 10)
cambiar pan.cantidad = 99      # se rechaza
eliminar movimiento1           # se rechaza
```

---

## 11. Consecuencias

`tipo.dato pasa a V cuando su ref.dato2 pasa a W` declara qué arrastra un cambio.

**Fácil**:

```pacto
tipo pedido:
    cliente
    estado = "pendiente"
    entregado_en = ""

acuerdo pasos:
    pedido.estado pasa de "pendiente" a "entregado"
    pedido.entregado_en pasa a ahora cuando pedido.estado pasa a "entregado"

crear pedido p1(cliente="Ana")
cambiar p1.estado = "entregado"
mostrar p1
```

**Medio** — cancelar una clase cancela sus reservas:

```pacto
tipo clase:
    nombre
    estado = "abierta"

tipo reserva:
    alumno
    clase
    estado = "activa"

acuerdo estados:
    clase.estado pasa de "abierta" a "cancelada"
    reserva.estado pasa de "activa" a "cancelada"
    reserva.estado pasa a "cancelada" cuando su clase.estado pasa a "cancelada"

crear clase yoga(nombre="Yoga")
crear reserva r1(alumno="Ana", clase=yoga)
crear reserva r2(alumno="Luis", clase=yoga)
cambiar yoga.estado = "cancelada"
listar reserva
```

**Complicado** — cadena y respeto a estados ya avanzados:

```pacto
tipo curso:
    nombre
    estado = "activo"

tipo clase:
    curso
    estado = "abierta"

tipo reserva:
    alumno
    clase
    estado = "activa"

acuerdo estados:
    curso.estado pasa de "activo" a "cancelado"
    clase.estado pasa de "abierta" a "cancelada"
    reserva.estado pasa de "activa" a "cancelada"
    reserva.estado pasa de "activa" a "asistida"

acuerdo cancelaciones:
    clase.estado pasa a "cancelada" cuando su curso.estado pasa a "cancelado"
    reserva.estado pasa a "cancelada" cuando su clase.estado pasa a "cancelada" solo si reserva.estado == "activa"

crear curso verano(nombre="Verano")
crear clase lunes(curso=verano)
crear clase martes(curso=verano)
crear reserva r1(alumno="Ana", clase=lunes)
crear reserva r2(alumno="Luis", clase=martes)
cambiar r1.estado = "asistida"
cambiar verano.estado = "cancelado"
listar reserva
por qué r2.estado
```

**Una petición que se cierra sola** — el cajero no puede cancelar, pero sí pedirlo. Cuando el
admin cancela el producto, la petición pasa sola a "atendida": nadie tiene que acordarse de
cerrarla. `solo si` evita tocar una petición que el admin ya había rechazado. Y `es único cuando`
impide dos peticiones abiertas sobre el mismo producto.

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo linea:
    estado = "pendiente"

tipo peticion:
    linea
    motivo
    estado = "abierta"

acuerdo peticiones:
    siempre peticion.linea es único cuando peticion.estado == "abierta"
    si no: "ese producto ya tiene una petición abierta"
    linea.estado pasa de "pendiente" a "cancelado"
    peticion.estado pasa de "abierta" a "atendida"
    peticion.estado pasa de "abierta" a "rechazada"
    peticion.estado pasa a "atendida" cuando su linea.estado pasa a "cancelado" solo si peticion.estado == "abierta"
    siempre cancelar solo si actor.rol == "admin"
    si no: "solo un administrador cancela"

suceso pedir_cancelacion(l: linea, motivo: texto):
    crear peticion(linea=l, motivo=motivo)

suceso cancelar(l: linea):
    l.estado = "cancelado"

crear linea l1()
pedir_cancelacion(l1, "ya no lo quiere")
pedir_cancelacion(l1, "otra vez")       # se rechaza: ya hay una abierta
cancelar(l1)
mostrar peticion1
```


---

## 12. Integridad al eliminar

Por defecto Pacto no deja eliminar un hecho que otro usa.

**Fácil**:

```pacto
tipo categoria:
    nombre

tipo producto:
    nombre
    categoria

crear categoria frutas(nombre="Frutas")
crear producto manzana(nombre="Manzana", categoria=frutas)
eliminar frutas          # se rechaza
listar categoria
```

**Medio** — al eliminar, se vacía la referencia:

```pacto
tipo socio:
    nombre

tipo libro:
    titulo
    prestado_a = ""

acuerdo al_eliminar:
    libro.prestado_a se vacía al eliminar

crear socio ana(nombre="Ana")
crear libro l1(titulo="Rayuela", prestado_a=ana)
eliminar ana
mostrar l1
```

**Complicado** — eliminar en cascada:

```pacto
tipo venta:
    cliente

tipo linea:
    venta
    producto

tipo nota:
    linea
    texto

acuerdo al_eliminar:
    linea.venta se elimina con su venta
    nota.linea se elimina con su linea

crear venta v1(cliente="Ana")
crear linea a(venta=v1, producto="Pan")
crear linea b(venta=v1, producto="Leche")
crear nota n1(linea=a, texto="sin sal")
qué pasa si eliminar v1
eliminar v1
listar linea
listar nota
```

---

## 13. Tiempo

`hoy` es la fecha y `ahora` el momento. También existen `fecha(...)`, `dias(n)`, `dia(...)`, `dias_entre(...)` y `mes(...)`.

**Fácil**:

```pacto
tipo nota:
    texto
    creada = ahora

crear nota n1(texto="Comprar pan")
mostrar n1
```

**Medio**:

```pacto
tipo prestamo:
    libro
    desde = hoy

acuerdo plazos:
    prestamo.vence es prestamo.desde + dias(7)
    prestamo.atrasado es hoy > prestamo.vence
    prestamo.dias_de_atraso es dias_entre(prestamo.vence, hoy) si prestamo.atrasado sino 0

crear prestamo p1(libro="Rayuela", desde=fecha("2026-11-01"))
crear prestamo p2(libro="Ficciones")
listar prestamo
```

**Complicado**:

```pacto
tipo alquiler:
    equipo
    vence

tipo gasto:
    monto
    fecha = hoy

hecho local:
    multa_diaria = 50
    cierre = fecha("2026-12-24")

acuerdo cuentas:
    alquiler.atraso es dias_entre(alquiler.vence, hoy) si hoy > alquiler.vence sino 0
    alquiler.multa es alquiler.atraso * local.multa_diaria
    local.gastado_mes es sumar(gasto.monto donde mes(gasto.fecha) == mes(hoy))

acuerdo temporada:
    siempre crear alquiler solo si hoy <= local.cierre
    si no: "ya no se alquila esta temporada"

crear alquiler a1(equipo="Taladro", vence=fecha("2026-11-25"))
crear gasto g1(monto=200)
crear gasto g2(monto=100, fecha=fecha("2026-10-15"))
mostrar a1
mostrar local
```

**Importante:** una regla `siempre` no puede usar `hoy` (el tiempo la rompería solo). Para eso se usan cálculos o condiciones de acción.

---

## 14. Claves y entrar

Un dato `secreta` guarda una clave. Pacto solo guarda su huella y nunca la muestra.

Estos ejemplos se usan en modo interactivo:

```bash
python3 pacto.py ejemplo.pacto -i
```

**Fácil**:

```pacto
tipo usuario:
    nombre
    clave secreta

crear usuario ana(nombre="Ana")
```

```
pacto> poner clave ana
pacto> mostrar ana
```

**Medio**:

```pacto
tipo usuario:
    nombre
    rol = "cajero"
    clave secreta

crear usuario ana(nombre="Ana", rol="admin")
```

```
pacto> poner clave ana
pacto> entrar ana
pacto (ana)> historial
pacto (ana)> salir de la sesión
```

**Complicado** — entrar con el correo (porque es único):

```pacto
tipo usuario:
    nombre
    correo
    clave secreta

acuerdo correos:
    siempre usuario.correo es único
    si no: "ese correo ya está registrado"

crear usuario ana(nombre="Ana", correo="ana@correo.com")
```

```
pacto> poner clave ana
pacto> entrar ANA@correo.com
```

**Quién puede entrar** — `siempre entrar solo si ...`: la clave sola no basta, también hay que
cumplir la regla. Pacto la revisa al entrar y en cada pedido: si alguien deja de cumplirla
(un administrador lo desactiva), su sesión deja de valer enseguida, sin esperar a que salga.

```pacto
tipo usuario:
    nombre
    estado = "activo"
    clave secreta

acuerdo entrada:
    siempre entrar solo si usuario.estado == "activo"
    si no: "el usuario está desactivado"

crear usuario beto(nombre="Beto")
```

```
pacto> poner clave beto
pacto> cambiar beto.estado = "inactivo"
pacto> entrar beto
Error: beto no puede entrar: el usuario está desactivado (acuerdo "entrada", línea 7)
pacto> cambiar beto.estado = "activo"
pacto> entrar beto
Entraste como beto.
```

- La regla se revisa solo después de comprobar la clave. Con una clave mala, Pacto dice
  "usuario o clave incorrectos", igual que siempre, y no cuenta nada más.
- En la web, `/api/entrar` responde 403 con el mismo mensaje.
- No uses `siempre cada usuario.estado == "activo"` para esto: esa regla diría que nadie
  puede estar nunca inactivo, y Pacto rechazaría desactivar a alguien.


**Código al entrar (segundo paso)** — la clave sola no da el pase: Pacto envía un código de 6
dígitos (por ejemplo, a un puente de WhatsApp) y el pase llega cuando se escribe ese código.

```pacto
hecho empresa:
    codigos = verdadero

tipo usuario:
    nombre
    rol = "cliente"
    celular = ""
    clave secreta

acuerdo entrada:
    entrar pide código cuando usuario.rol == "cliente" y empresa.codigos
    el código de entrada vence en 5 minutos
    enviar códigos de entrada a CODIGOS_WHATSAPP
```

En la web (con `--servidor`):

1. `POST /api/entrar {"usuario", "clave"}` con la clave buena y la condición cumplida responde
   `{"codigo": true, "reto": "...", "vence": 300}` y **no** da pase.
2. Pacto manda a la dirección de `CODIGOS_WHATSAPP` un POST firmado con `PACTO_FIRMA` (como los
   avisos, sección 29): `{"id", "codigo_de_entrada": {"codigo", "minutos", "vence"}, "para": el usuario
   con sus datos}`. El puente lo hace llegar (al `celular`, por ejemplo).
3. `POST /api/entrar {"reto", "codigo"}` da el pase de siempre.

- Sin `cuando`, se pide a todos. Quien no cumple la condición entra solo con la clave: así se
  apaga sin cambiar el programa (`empresa.codigos = falso`). Si la condición no se puede evaluar,
  se pide el código.
- El código vale una vez, hasta que vence (1 a 60 minutos; si no se dice, 5) y 5 errores lo anulan:
  hay que entrar otra vez con la clave. Se guarda como huella, solo en la memoria del servidor: un
  reinicio lo anula. El envío tampoco va a la base, y si no sale antes de vencer se descarta.
- La terminal es el dueño de la máquina: `entrar nombre` no pide código.
- `GET /api/esquema` trae `"codigo_de_entrada": {"minutos": 5}` para que la página sepa que existe.

---

## 15. Permisos

Un permiso es una condición de acción que usa `actor` (quien da la orden).

**Fácil**:

```pacto
tipo empleado:
    nombre
    rol = "recepcion"
    clave secreta

tipo clase:
    nombre

acuerdo permisos:
    siempre crear clase solo si actor.rol == "admin"
    si no: "solo un administrador puede crear clases"

crear empleado ana(nombre="Ana", rol="admin")
crear empleado luis(nombre="Luis")
```

```
pacto> poner clave luis
pacto> entrar luis
pacto (luis)> crear clase yoga(nombre="Yoga")   # se rechaza
```

**Medio**:

```pacto
tipo empleado:
    nombre
    rol = "recepcion"
    clave secreta

acuerdo permisos:
    siempre cambiar empleado.rol solo si actor.rol == "admin"
    si no: "solo un administrador cambia roles"
    siempre cambiar empleado.clave solo si actor.rol == "admin" o empleado == actor
    si no: "cada empleado solo cambia su propia clave"

crear empleado ana(nombre="Ana", rol="admin")
crear empleado luis(nombre="Luis")
crear empleado eva(nombre="Eva")
```

**Complicado**:

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo conductor:
    nombre
    usuario

tipo viaje:
    origen
    conductor = ""

acuerdo permisos:
    siempre aceptar solo si actor.rol != "conductor" o c.usuario == actor
    si no: "un conductor solo acepta viajes para sí mismo"

suceso aceptar(v: viaje, c: conductor):
    v.conductor = c

crear usuario u_pedro(nombre="Pedro", rol="conductor")
crear usuario u_rita(nombre="Rita", rol="conductor")
crear conductor pedro(nombre="Pedro", usuario=u_pedro)
crear conductor rita(nombre="Rita", usuario=u_rita)
crear viaje v1(origen="Centro")
```

**Varios roles a la vez** — `actor.rol en [...]`, y una acción más estricta que otra. Aquí
admin, cajero y vendedor crean y cambian clientes, pero solo el admin los elimina, y el operario
ni siquiera los ve (en la web; la terminal es del dueño y muestra todo):

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo cliente:
    cedula
    nombre

acuerdo permisos_de_clientes:
    siempre crear cliente solo si actor.rol en ["admin", "cajero", "vendedor"]
    si no: "solo admin, cajero o vendedor crean clientes"
    siempre cambiar cliente solo si actor.rol en ["admin", "cajero", "vendedor"]
    si no: "solo admin, cajero o vendedor cambian clientes"
    siempre eliminar cliente solo si actor.rol == "admin"
    si no: "solo un administrador elimina clientes"
    siempre ver cliente solo si actor.rol != "operario"

crear usuario laura(nombre="Laura", rol="cajero")
crear cliente juan(cedula="0102", nombre="Juan")
```

```
pacto> poner clave laura
pacto> entrar laura
pacto (laura)> cambiar juan.nombre = "Juan Pérez"
✔ cambiar juan.nombre = "Juan Pérez"
pacto (laura)> eliminar juan
✘ eliminar juan — sin permiso
```

---

## 16. Valores del contexto (`actor`)

`actor` también sirve para llenar datos automáticamente.

**Fácil**:

```pacto
tipo usuario:
    nombre
    clave secreta

tipo nota:
    texto
    autor = actor

crear usuario ana(nombre="Ana")
```

Tras `entrar ana`, `crear nota n1(texto="Hola")` pone `autor = ana` solo.

**Medio**:

```pacto
tipo usuario:
    nombre
    clave secreta

tipo venta:
    total
    cajero = actor

acuerdo firmas:
    siempre crear venta solo si venta.cajero == actor
    si no: "cada cajero registra solo sus ventas"

crear usuario ana(nombre="Ana")
crear usuario luis(nombre="Luis")
```

**Complicado**:

```pacto
tipo usuario:
    nombre
    clave secreta

tipo tarea:
    titulo
    responsable = ""
    estado = "libre"

acuerdo flujo:
    tarea.estado pasa de "libre" a "tomada"
    siempre tomar solo si t.estado == "libre"
    si no: "esa tarea ya la tomó alguien"

suceso tomar(t: tarea):
    t.responsable = actor
    t.estado = "tomada"

crear usuario ana(nombre="Ana")
crear tarea t1(titulo="Barrer")
```

---

## 17. Quién ve qué (`ver`)

Controla qué puede leer cada usuario por la API web. La terminal no filtra.

**Fácil**:

```pacto
tipo empleado:
    nombre
    rol
    sueldo
    clave secreta

acuerdo quien_ve:
    siempre ver empleado.sueldo solo si actor.rol == "admin"
```

**Medio**:

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo pedido:
    cliente
    total

acuerdo quien_ve:
    siempre ver pedido solo si actor.rol == "admin" o pedido.cliente == actor
```

**Complicado**:

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo pasajero:
    nombre
    telefono

tipo viaje:
    pasajero
    conductor = ""
    estado = "pedido"

acuerdo datos:
    viaje.telefono es viaje.pasajero.telefono

acuerdo quien_ve:
    siempre ver viaje solo si actor.rol != "conductor" o viaje.estado == "pedido" o viaje.conductor == actor
    siempre ver viaje.telefono solo si actor.rol != "conductor" o viaje.conductor == actor
    siempre ver pasajero solo si actor.rol != "conductor"
```

**Una bandeja de trabajo sin crear nada** — producción necesita ver "lo que le piden". En vez
de crear una solicitud por cada producto pendiente, la solicitud *es* la línea pendiente de un
apartado: un cálculo dice cuáles son, y una regla `ver` hace que el operario vea solo esas. Cuando
el cajero la recibe en la sucursal, deja de ser solicitud y desaparece de su bandeja sola.

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo carrito:
    estado

tipo linea:
    carrito
    estado

acuerdo produccion:
    linea.solicitada es linea.estado en ["pendiente", "producido"] y linea.carrito.estado == "apartado"
    siempre ver linea solo si actor.rol != "operario" o linea.solicitada
```

En la web, `GET /api/tipos/linea` le da al operario solo las solicitadas. La terminal es del
dueño y muestra todas.


**Ver lo de otros, pero solo una parte** — para pedir un traslado, el vendedor necesita saber
qué sucursal tiene un producto, pero no las cuentas de esa sucursal. Una regla `ver inventario`
le deja ver el inventario de todas, y una regla `ver inventario.dato` por cada dato le esconde
todo lo que no es de su sucursal. Queda: producto, sucursal y disponible.

```pacto
tipo usuario:
    nombre
    rol
    sucursal
    clave secreta

tipo inventario:
    producto
    sucursal
    cantidad
    disponible

acuerdo quien_ve:
    siempre ver inventario solo si actor.rol en ["admin", "vendedor"] o inventario.sucursal == actor.sucursal
    siempre ver inventario.cantidad solo si actor.rol == "admin" o inventario.sucursal == actor.sucursal
```

Por la API, un vendedor de Centro recibe del inventario de Norte solo `{producto, sucursal,
disponible}`; del de Centro, todo. La terminal es del dueño y muestra todo.

**Un dato oculto no se escapa por otro lado** — cajeros, vendedores y operarios trabajan con los
productos, pero no deben saber cuánto le costó cada uno a la empresa. Basta una regla
`ver producto.costo`. Pacto lo esconde
en todo lo que entrega por la API: la lista de productos (la página no muestra la columna), el
historial y el "por qué".

```pacto
tipo usuario:
    nombre
    rol
    clave secreta

tipo producto:
    nombre
    costo
    precio

acuerdo precios:
    siempre producto.precio >= producto.costo
    si no: "no se vende por debajo del costo"

acuerdo quien_ve_el_costo:
    siempre ver producto.costo solo si actor.rol == "admin"
```

Conviene decir quién **sí** lo ve, no quién no. Con `actor.rol != "cajero" y actor.rol !=
"vendedor"`, el operario lo veía, y un rol nuevo (un "contador") lo vería sin que nadie lo
decidiera. Con `actor.rol == "admin"`, todo rol nuevo empieza sin verlo.

Para la cajera, el historial dice `crear producto cr4(nombre="Camisa", costo=••••, precio=34500)`,
y `por qué cr4.precio` tapa las líneas que nombran el costo. La regla del precio se sigue
cumpliendo con el costo real, aunque ella no lo vea. El admin y la terminal ven todo.

**Las explicaciones tampoco lo cuentan.** Si un vendedor rebaja un precio por debajo del costo,
la orden se rechaza y "¿Por qué se rechazó?" le muestra la regla, pero no el costo:

```
siempre producto.precio >= producto.costo
✘ cr4.precio >= cr4.costo   →   ••••
```

Lo mismo en `por qué` de un dato que sí ve pero se calcula con el costo (`34500 > •••• + 1000`).
Y Pacto no le propone "rebajar 9983 en vez de 20000": de ese número se despejaría el costo. Solo
propone un número cuando la regla que lo limita no lee nada que esa persona no vea.

Lo que no se puede tapar: que la orden se acepte o se rechace. Quien prueba muchos números puede
acercarse al valor oculto. Si eso importa, la regla no debería depender de un dato que esa
persona no puede ver.


---

## 18. Avisos

**Fácil**:

```pacto
tipo cliente:
    nombre

tipo pedido:
    cliente
    estado = "pendiente"

acuerdo avisos:
    avisar pedido.cliente cuando pedido.estado pasa a "enviado": "Tu pedido va en camino"

crear cliente ana(nombre="Ana")
crear pedido p1(cliente=ana)
cambiar p1.estado = "enviado"
```

**Medio**:

```pacto
tipo cliente:
    nombre

tipo repartidor:
    nombre
    moto

tipo pedido:
    cliente
    repartidor = ""
    estado = "pendiente"

acuerdo avisos:
    avisar pedido.cliente cuando pedido.estado pasa a "enviado": pedido.repartidor.nombre + " lleva tu pedido en su " + pedido.repartidor.moto

suceso despachar(p: pedido, r: repartidor):
    p.repartidor = r
    p.estado = "enviado"

crear cliente ana(nombre="Ana")
crear repartidor beto(nombre="Beto", moto="moto roja")
crear pedido p1(cliente=ana)
despachar(p1, beto)
```

**Complicado**:

```pacto
tipo repartidor:
    nombre
    libre = verdadero

tipo pedido:
    direccion

acuerdo avisos:
    avisar cada repartidor donde repartidor.libre cuando se crea un pedido: "Pedido nuevo en " + pedido.direccion

crear repartidor beto(nombre="Beto")
crear repartidor caro(nombre="Caro")
crear repartidor dani(nombre="Dani", libre=falso)
crear pedido p1(direccion="Calle 5 #20")
```

---

## 19. Preguntarle a Pacto

- `por qué x.dato` → de dónde salió un valor
- `qué pasa si <orden>` → simula sin cambiar nada
- `por qué se rechazó` → la regla que frenó la última orden
- `aplicar propuesta` → hace lo que Pacto propuso al rechazar (sección 30)
- `descubrir` → reglas que tus datos cumplen y no están escritas (sección 31)
- `rechazos` → qué reglas frenan seguido y cómo se resuelve (sección 32)

**Fácil**:

```pacto
hecho cuenta:
    saldo = 100

acuerdo premium:
    cuenta.premium es cuenta.saldo > 1000

suceso depositar(monto):
    cuenta.saldo += monto

depositar(950)
por qué cuenta.premium
```

**Medio**:

```pacto
hecho almacen:
    cajas = 10

acuerdo limite:
    siempre almacen.cajas >= 0
    si no: "no hay tantas cajas"

suceso sacar(n):
    almacen.cajas -= n

qué pasa si sacar(4)
qué pasa si sacar(40)
mostrar almacen
```

**Complicado**:

```pacto
tipo producto:
    nombre
    cantidad
    minimo = 2

acuerdo stock:
    siempre cada producto.cantidad >= producto.minimo o producto.nombre == "Muestra"
    si no: "no puede quedar por debajo del mínimo"

suceso vender(p: producto, n: numero):
    p.cantidad -= n

crear producto pan(nombre="Pan", cantidad=5)
vender(pan, 4)
por qué se rechazó
```

---

## 20. Pedirle metas (`lograr`)

`lograr condición` busca una lista de sucesos que la cumpla sin romper reglas.

**Fácil**:

```pacto
hecho alcancia:
    monedas = 0

suceso meter(n):
    alcancia.monedas += n

lograr alcancia.monedas >= 15
```

**Medio**:

```pacto
hecho manzanas:
    cantidad = 5
    precio = 2

hecho tienda:
    caja = 0

acuerdo stock:
    siempre manzanas.cantidad >= 0
    si no: "no hay suficientes"

suceso vender(n):
    manzanas.cantidad -= n
    tienda.caja += n * manzanas.precio

suceso reabastecer(n):
    manzanas.cantidad += n

lograr tienda.caja >= 20
lograr tienda.caja >= 20 sin reabastecer
```

**Complicado**:

```pacto
tipo cofre:
    abierto = falso

hecho juego:
    puntos = 0

acuerdo cuentas:
    juego.cofres_abiertos es contar(cofre donde cofre.abierto)

suceso poner_cofre():
    crear cofre()

suceso abrir(c: cofre):
    c.abierto = verdadero
    juego.puntos += 10

lograr juego.cofres_abiertos >= 2 en 4 pasos
aplicar plan
mostrar juego
```

---

## 21. Historial

Cada orden aceptada se guarda con cuándo, quién y qué cambió.

```pacto
hecho cuenta:
    saldo = 0

suceso depositar(monto):
    cuenta.saldo += monto

depositar(10)
depositar(20)
historial
```

Las simulaciones y los rechazos no se guardan.

---

## 22. Memoria (base de datos)

```pacto
memoria "contador.datos"

hecho contador:
    veces = 0

suceso sumar_uno():
    contador.veces += 1

sumar_uno()
mostrar contador
```

También existe `memoria postgres` (usa la variable de entorno `DATABASE_URL`).

---

## 23. Programas en varios archivos (`usar`)

```pacto
usar "reglas"
usar "modelos"
```

Todo forma un solo mundo. Los acuerdos valen para todos los archivos.

---

## 24. Funciones de extensiones

Puedes cargar funciones puras escritas en Python:

```python
# ext/impuestos.py
def iva(monto):
    return round(monto * 0.16, 2)
```

```pacto
funciones "ext/impuestos"

hecho venta:
    neto = 100

acuerdo totales:
    venta.iva es iva(venta.neto)
    venta.total es venta.neto + venta.iva
```

---

## 25. Modo servidor (API web)

```bash
python3 pacto.py gimnasio --servidor
```

Endpoints principales:

- `GET /api/esquema`
- `POST /api/orden`
- `POST /api/simular`
- `POST /api/entrar`
- `GET /api/novedades`
- `GET /api/descubrir` y `GET /api/rechazos` (secciones 31 y 32)
- `GET /api/tipos/<tipo>?buscar=...&pagina=2`: busca y pagina en el servidor

Para llamar desde una página o app en otra dirección: `--origen` con una o varias separadas por
comas (o la variable `PACTO_ORIGEN`). Una app con Capacitor necesita
`--origen https://localhost,capacitor://localhost`.

---

## 26. Revisiones al cargar

Antes de ejecutar nada, Pacto revisa el programa y da errores en español, con la línea y una sugerencia (“¿Quisiste decir…?”).

También avisa de patrones lentos o de reglas `siempre` que usan `hoy` (que el tiempo rompería solo).

---

## 27. Migraciones

Cuando cambias el programa y ya hay datos guardados (un dato que cambia de nombre, uno nuevo obligatorio, uno que sobra), una **migración** lleva los datos viejos al programa nuevo. Se aplica **una sola vez** al abrir la memoria, y solo si después se cumplen todos los acuerdos; si no, no cambia nada y dice quiénes rompen qué regla.

**Fácil**: primero el programa viejo guarda un cliente con `tel`.

```pacto
memoria "clientes.datos"

tipo cliente:
    nombre
    tel

crear cliente ana(nombre="Ana", tel="555-01")
```

Después, el programa nuevo llama al dato `telefono` y agrega `correo`:

```pacto
memoria "clientes.datos"

tipo cliente:
    nombre
    telefono
    correo

migración "telefono y correo":
    cliente.tel ahora se llama cliente.telefono
    cliente.correo pasa a ""

mostrar ana
```

```
(Migración: apliqué "telefono y correo": 2 dato(s) cambiado(s), 1 dato(s) viejo(s) quitado(s) de la memoria.)

ana (cliente)
    nombre    "Ana"
    telefono  "555-01"
    correo    ""
```

**Medio**: `pasa a` acepta una condición, y `se descarta` borra un dato que ya no existe.

```pacto
migración "limpieza":
    cliente.nombre pasa a "Sin nombre" donde cliente.nombre == ""
    cliente.nota se descarta
```

Si abres la memoria sin migración, Pacto avisa qué datos viejos ya no están y sugiere la línea que falta (`ahora se llama`, `se descarta` o `pasa a`). Cuando todas las bases ya la aplicaron, la migración se puede borrar del programa.

---

## 28. Al llegar una hora (`cuando llega`)

Un cambio que no lo dispara nadie, sino el reloj: cuando llega un momento (un dato del hecho, o una cuenta con él), Pacto pone el valor, una vez, como una orden más (se revisan estados y acuerdos). Lo que venció con el programa cerrado se aplica al abrir. En el servidor, un reloj lo aplica aunque nadie dé órdenes.

**Fácil**:

```pacto
tipo consulta:
    paciente
    vence
    estado = "abierta"

acuerdo tiempo:
    consulta.estado pasa de "abierta" a "terminada"
    consulta.estado pasa a "terminada" cuando llega consulta.vence solo si consulta.estado == "abierta"

crear consulta c1(paciente="Ana", vence=fecha("2026-12-01T08:30"))
crear consulta c2(paciente="Luis", vence=fecha("2026-12-01T10:00"))
listar consulta
```

A las 9:00 la de Ana ya venció y la de Luis no:

```
(Reloj: llegó c1.vence (01/12/2026 08:30): c1.estado pasó a "terminada".)
...
        paciente  vence             estado
    c1  Ana       01/12/2026 08:30  terminada
    c2  Luis      01/12/2026 10:00  abierta
```

**Medio**: el momento puede ser una cuenta. Un recordatorio 5 minutos antes:

```pacto
    consulta.avisada pasa a verdadero cuando llega consulta.vence - dias(5 / 1440)
```

`por qué c1.estado` responde "porque llegó c1.vence (01/12/2026 08:30)". Para probar a otra hora, la variable `PACTO_AHORA` fija el reloj: `PACTO_AHORA=2026-12-01T09:00 python3 pacto.py ejemplo.pacto`.

---

## 29. Enviar avisos a otros servicios

Los avisos (sección 18) también pueden salir de Pacto hacia otro programa: un puente de WhatsApp, n8n, Make, Zapier o cualquier servicio que reciba un POST con JSON. La dirección va en una variable de entorno, nunca en el programa.

```pacto
tipo cliente:
    nombre

tipo pedido:
    cliente
    estado = "pendiente"

acuerdo avisos:
    avisar pedido.cliente cuando pedido.estado pasa a "enviado": "Tu pedido va en camino"
    enviar avisos de cliente a AVISOS_CLIENTES

crear cliente ana(nombre="Ana")
crear pedido p1(cliente=ana)
cambiar p1.estado = "enviado"
salidas
```

```
Envíos pendientes o fallidos: 1
              a                estado     intentos  aviso                        error
    60ed4117  AVISOS_CLIENTES  pendiente  0         ana: Tu pedido va en camino
```

- El envío se guarda con la orden: si la orden queda, el envío también, aunque el otro servicio esté caído.
- Lo manda el servidor (`--servidor`), a la dirección de `AVISOS_CLIENTES`, firmado con `PACTO_FIRMA`. Si falla, reintenta (10 s, 1 min, 5 min... hasta un día).
- `salidas` muestra lo pendiente y lo fallido; `reintentar salidas` vuelve a intentar los fallidos.

---

## 30. Propuestas al rechazar ("Se puede así")

Cuando un suceso se rechaza, Pacto no solo dice por qué: busca una orden parecida que **sí** pase todas las reglas y la ofrece. Nunca la hace sola: `aplicar propuesta` la hace (revisando todo de nuevo). En las páginas web aparece como un botón "Hacer esto".

**Fácil**: otro número.

```pacto
hecho almacen:
    cajas = 10

acuerdo limite:
    siempre almacen.cajas >= 0
    si no: "no hay tantas cajas"

suceso sacar(n):
    almacen.cajas -= n

sacar(40)
aplicar propuesta
```

```
✘ sacar(40) — rechazado
    Rompe el acuerdo "limite":
    no hay tantas cajas.
    Se puede así: sacar(10)   (con 10 en vez de 40)
    (escribe "aplicar propuesta" para hacerlo)

✔ sacar(10)
    almacen  cajas  10 → 0
```

**Medio**: un paso antes, cuando lo pide el camino de estados.

```pacto
tipo pedido:
    cliente
    estado = "nuevo"

acuerdo flujo:
    pedido.estado pasa de "nuevo" a "pagado"
    pedido.estado pasa de "pagado" a "enviado"

suceso pagar(p: pedido):
    p.estado = "pagado"

suceso enviar(p: pedido):
    p.estado = "enviado"

crear pedido p1(cliente="Ana")
enviar(p1)
aplicar propuesta
```

```
✘ enviar(p1) — rechazado
    Rompe el acuerdo "flujo" en p1:
    p1.estado no puede pasar de "nuevo" a "enviado".
    Se puede así: pagar(p1) y luego enviar(p1)
```

El paso antes se busca con los hechos de la orden, a los que apuntan y los que apuntan a ellos: en un alquiler, `mandar_a_reparar(taladro)` con el taladro afuera propone `devolver(alquiler1) y luego mandar_a_reparar(taladro)`.

Límites:

- Solo propone lo que pasó todas las reglas, con los permisos de quien da la orden. No propone nada si el rechazo es "sin permiso".
- No sabe qué significa un número: puede proponer cambiar un conteo o una medida que no se debe cambiar. Tú decides.
- Busca poco tiempo (0.15 s por rechazo); si no encuentra, no dice nada.

---

## 31. Descubrir reglas (`descubrir`)

Pacto revisa sus datos y propone acuerdos que **se cumplen** y el programa **no declara**, listos para pegar, con por qué los sugiere y qué evitarían. Nunca agrega nada.

```pacto
tipo producto:
    codigo
    nombre
    costo
    precio

crear producto p1(codigo="A1", nombre="Cuaderno", costo=2000, precio=3500)
crear producto p2(codigo="A2", nombre="Lápiz", costo=500, precio=900)
crear producto p3(codigo="A3", nombre="Borrador", costo=300, precio=300)
crear producto p4(codigo="A4", nombre="Regla", costo=800, precio=1500)
crear producto p5(codigo="A5", nombre="Tijeras", costo=2500, precio=4000)
crear producto p6(codigo="A6", nombre="Pegante", costo=1200, precio=2000)
descubrir
```

```
◎ Reglas que tus datos cumplen y el programa no declara:
  ...
  3. siempre cada producto.precio >= producto.costo   (6 de 6)
     Por qué: en 6 productos, precio es mayor o igual que costo; el más justo es p3 (precio 300, costo 300).
     Qué evita: hoy Pacto aceptaría «cambiar p3.precio = 299»; con esta regla la rechazaría.
  ...
  6. siempre producto.nombre es único   (6 de 6)
     Por qué: en 6 productos, nombre no se repite.
```

- **Qué evita** no es una suposición: Pacto prueba una orden que rompería la regla, como `qué pasa si`. Si otra regla ya la impide, no sugiere nada.
- **Casi siempre**: lo que cumplen casi todos (fallan a lo más 3). Dice quiénes no lo cumplen y qué hacer antes de agregar la regla (corregirlos o una migración).
- Hacen falta al menos 5 hechos de un tipo. `descubrir producto` mira solo ese tipo.
- **Son los datos de hoy, no el negocio.** Con pocos datos salen casualidades (¿de verdad dos productos no pueden llamarse igual?). Copia a un acuerdo solo lo que es una regla del negocio.

Con usuarios, solo lo ve quien diga una regla (sin ella, nadie):

```pacto
acuerdo descubrimientos:
    siempre descubrir solo si actor.rol == "admin"
```

En el servidor (`GET /api/descubrir`), con esa regla, Pacto busca una vez al día y avisa a esos usuarios si encontró algo nuevo.

---

## 32. Aprender de los rechazos (`rechazos`)

Pacto anota cada orden rechazada y mira qué hizo esa persona en los 30 minutos siguientes: si la logró con la propuesta, si hizo antes otro paso, o si no la logró. Cuando una regla frena al menos 5 órdenes, dice qué aprendió.

```pacto
tipo producto:
    nombre
    cantidad

acuerdo stock:
    siempre cada producto.cantidad >= 0
    si no: "no hay suficiente"

suceso vender(p: producto, n: numero):
    p.cantidad -= n

crear producto pan(nombre="Pan", cantidad=3)
crear producto leche(nombre="Leche", cantidad=2)
vender(pan, 5)
aplicar propuesta
vender(leche, 4)
aplicar propuesta
crear producto queso(nombre="Queso", cantidad=1)
vender(queso, 2)
vender(queso, 1)
crear producto huevos(nombre="Huevos", cantidad=6)
vender(huevos, 10)
aplicar propuesta
crear producto cafe(nombre="Café", cantidad=4)
vender(cafe, 9)
aplicar propuesta
rechazos
```

```
◎ Lo que Pacto aprendió de los rechazos (últimos 30 días):
  1. Frena, y la propuesta de Pacto lo resuelve: «siempre producto.cantidad >= 0» (acuerdo "stock", línea 6)
     Por qué: frenó 5 órdenes de 1 persona al intentar vender; 5 de 5 se resolvieron con lo que propuso Pacto (ej. «vender(cafe, 4)»).
     Qué hacer: la regla y su propuesta funcionan; si es siempre la misma, la página podría ofrecerla antes.
     Ej.: vender(cafe, 9), vender(huevos, 10), vender(queso, 2)
```

Lo que puede decir:

| Lectura | Qué significa |
|---|---|
| Piden algo que no les toca | Un permiso que alguien intenta seguido. ¿Le falta? ¿O hay que ver por qué lo intenta? |
| Frena y no lo logran | La mitad o más se rindió. Quizá el mensaje no dice qué hacer, o la regla es muy estricta. |
| Frena, y se resuelve con un paso antes | Casi siempre hacen lo mismo antes. La página podría ofrecerlo primero, o el flujo hacerlo solo (una consecuencia). |
| Frena, y la propuesta de Pacto lo resuelve | La regla y su propuesta funcionan. |
| Pacto propone algo que casi nadie usa | La propuesta no ayuda aquí. |
| Frena seguido, y se resuelve | La regla hace su trabajo. |

- Los rechazos se guardan 30 días en la memoria. Las simulaciones no cuentan.
- Son **conjeturas**: lo que alguien hizo después puede no tener que ver con el rechazo. Pacto no cambia nada.
- Lo ven los mismos de `descubrir` (la regla `siempre descubrir solo si`), en `GET /api/rechazos`, y el servidor les avisa una vez al día si hay algo nuevo.

---

## 33. Pacto y la IA (servidor MCP)

`pacto_mcp.py` deja que una IA (Claude Code, Kiro) le pregunte a Pacto mientras escribe el programa: si carga, qué pasaría con una orden y por qué se rechaza. Todo pasa en una **copia** de los datos: la base real no se toca.

Se registra en `.mcp.json`, en la carpeta del proyecto:

```json
{
  "mcpServers": {
    "pacto": {
      "command": "python3",
      "args": ["pacto_mcp.py"]
    }
  }
}
```

Herramientas que recibe la IA:

- `revisar`: carga el programa y da los errores con archivo y línea.
- `ayuda` y `esquema`: lo que tiene el programa.
- `orden`: cualquier orden de la terminal (`qué pasa si`, `por qué`, `lograr`, `descubrir`, `rechazos`...), opcionalmente como un usuario, para probar permisos. Si se rechaza, la respuesta trae por qué y la propuesta.

Si cambias un `.pacto`, la próxima pregunta carga de nuevo sola. Para otro proyecto, copia `pacto.py`, `pacto_mcp.py` y `.mcp.json`.

---

## 34. El reglamento (`reglamento`)

Pacto escribe las reglas de tu programa en español normal, para quien no programa: el dueño del negocio las lee y dice "sí, así funciona" o "esto está mal". No es un documento aparte que hay que mantener: sale de las reglas, así que si cambia el programa, cambia el reglamento.

```
pacto> reglamento
```

O, para guardarlo en un archivo (sin ejecutar órdenes ni abrir la memoria):

```
python3 pacto.py empresa --reglamento > REGLAMENTO.md
```

Con la cuenta de la sección 4 da:

```
## Lo que siempre se cumple

**Saldo positivo**
- El saldo nunca puede ser negativo. (línea 8)
```

Tiene estas partes, y solo aparecen las que tu programa usa:

- **Lo que puede hacer cada persona**: los permisos agrupados por rol (cuando comparan `actor.rol` con un valor). Lo que un rol puede sin más condición va en "Puede"; lo que tiene otra condición (por ejemplo, "de su sucursal") va en "Con condiciones", con su mensaje. Lo que compara con `actor` ("cambiar usuario solo si usuario == actor") va en "Cada uno, sobre lo suyo".
- **Lo que siempre se cumple**: las reglas `siempre`, por acuerdo.
- **Cuándo se rechaza cada acción**: las condiciones de las acciones.
- **Lo que nadie hace a mano**: las acciones con `solo si falso`.
- **Cómo avanza cada cosa**: los estados y sus saltos.
- **Lo que pasa solo**: consecuencias, `cuando llega` e integridad al eliminar.
- **Quién se entera de qué**: los avisos.
- **Quién ve qué**: las reglas `ver`.

Cada frase dice de dónde sale (archivo y línea).

**El reglamento es tan bueno como tus mensajes.** Usa el mensaje de `si no:` de cada regla; si una regla no tiene, la muestra como se escribió (`Siempre: linea.cantidad > 0.`), que se entiende pero suena técnico. Escribe los mensajes como frases completas ("el precio no puede ser menor que el costo"), y tu reglamento se leerá solo. Las reglas `es único` no usan el mensaje (suele decir el error, "ya hay uno con ese correo"): Pacto escribe "Usuario: «correo» no se repite".

**Límite:** una condición que Pacto no sabe leer como rol (por ejemplo, `actor.sucursal == venta.sucursal`) va con su mensaje, o como se escribió si no tiene. El reglamento no inventa nada: si algo suena técnico, es la regla tal cual.

---

## 35. Horarios que no se cruzan (`no se cruzan`)

Dos citas del mismo médico no pueden ocupar el mismo tiempo. Eso compara dos hechos del mismo tipo entre sí, y una regla `cada` no puede hacerlo. Para eso está `no se cruzan`:

```
tipo cita:
    medico
    paciente
    inicio
    fin
    estado = "activa"

acuerdo agenda:
    siempre cita.inicio a cita.fin no se cruzan por cita.medico cuando cita.estado == "activa"
    si no: "el médico ya tiene una cita en ese horario"
```

- Cada cita va **de su inicio a su fin**. Dos se cruzan si cada una empieza antes de que termine la otra. Una que termina justo cuando empieza la otra (9:00–9:30 y 9:30–10:00) **no** se cruza.
- **`por`** dice qué se compara: solo las citas del mismo médico. Puede ser más de un dato (`por cita.medico y cita.sala`). Sin `por`, ningún par se cruza (una sola sala para todo).
- **`cuando`** (opcional) dice cuáles cuentan: una cita cancelada no ocupa el horario. Como en `es único cuando`, solo puede leer datos de la misma cita.
- Inicio y fin pueden ser momentos, fechas o números, pero los dos del mismo tipo. Una cita a la que le falta el inicio o el fin no cuenta.

Al rechazar, `por qué se rechazó` dice con qué choca:

```
pacto> crear cita c4(medico=perez, paciente="Ana", inicio=fecha("2026-12-01T09:00"), fin=fecha("2026-12-01T09:45"))
✘ ... — rechazado
    Rompe el acuerdo "agenda" en c4:
    el médico ya tiene una cita en ese horario.
pacto> por qué se rechazó
    siempre cita.inicio a cita.fin no se cruzan por cita.medico cuando cita.estado == "activa"
    c4 va de 01/12/2026 09:00 a 01/12/2026 09:45, medico = perez
    y se cruza con c1, que va de 01/12/2026 09:30 a 01/12/2026 10:00
```

Vale venga de donde venga el cambio: crear una cita, moverla con un suceso, cambiarle el médico o volver a activar una cancelada. Si abres una memoria con citas que ya se cruzan, Pacto no abre y dice cuáles son. El reglamento lo escribe así: "Cita: dos no se cruzan en el tiempo (de «inicio» a «fin») si tienen el mismo «medico»".

**Para turnos fijos** (todas las citas duran lo mismo y empiezan a horas fijas) basta `siempre cita.medico y cita.inicio juntos son únicos`. `no se cruzan` es para duraciones distintas.

---

### Consejo final para empezar

1. Lee el **modelo mental** (sección 1).
2. Haz el **primer programa guiado** (sección 4).
3. Practica el ciclo: escribir → probar → `por qué se rechazó` → ajustar.
4. Cuando tengas un problema real, empieza siempre por las cuatro preguntas de la sección 3.

Si haces eso, el resto de la documentación se vuelve mucho más fácil de usar.