<div align="center">

# MCP StarUML

**Servidor MCP para leer, validar, editar, dibujar y exportar modelos de [StarUML](https://staruml.io) (`.mdj`) desde
un asistente de IA, sin abrir la aplicación.**

[![Pruebas](https://github.com/AlejandroMontijo/MCP-StarUML/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/AlejandroMontijo/MCP-StarUML/actions/workflows/pruebas.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)
![Sin dependencias](https://img.shields.io/badge/dependencias-ninguna-brightgreen)
![StarUML 7 y 8](https://img.shields.io/badge/StarUML-7%20%7C%208-orange)
![macOS, Linux y Windows](https://img.shields.io/badge/plataformas-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue)](LICENSE)

[Inicio rápido](#inicio-rápido) ·
[Herramientas](#herramientas) ·
[Modo en vivo](#staruml-abierto-modo-en-vivo) ·
[Ejemplos](#ejemplos) ·
[Contribuir](CONTRIBUTING.md) ·
[Cambios](CHANGELOG.md)

</div>

---

Es un servidor [Model Context Protocol](https://modelcontextprotocol.io) escrito en Python puro: no instala nada, se
comunica por JSON-RPC 2.0 sobre `stdio` y funciona con cualquier cliente MCP (Claude Code, Claude Desktop, Cursor,
VS Code...). Trae **44 herramientas** para trabajar con el `.mdj` como lo haría una persona en StarUML, pero con
respaldos, validación antes de guardar y revisiones que StarUML no hace.

## Qué puede hacer

| | |
|---|---|
| **Consultar** | Diagramas, clases, atributos, métodos, asociaciones, mensajes de secuencia, estados y actividades. |
| **Validar** | Integridad del archivo, reglas de robustez (boundary, control, entity), flujos de análisis y que las secuencias cuadren con el modelo de clases. |
| **Editar** | Clases, atributos, asociaciones, vistas, líneas, notas y documentación, sin romper el archivo. |
| **Dibujar** | Los 28 tipos de diagrama de StarUML (UML 2.5, SysML, BPMN, ERD, C4, diagrama de flujo, DFD) con los símbolos de sus paletas, y diagramas completos de secuencia y de robustez a partir de listas. |
| **Exportar** | SVG, PNG, JPEG o PDF con el CLI de StarUML, y revisión del resultado (líneas que cruzan cajas, textos encimados). |
| **Código** | De código a diagrama y de diagrama a código en Java, Python, TypeScript/JavaScript, C#, Kotlin y Go, y comparación de los dos. |
| **En vivo** | Con StarUML 8.1 abierto, ve lo que hay en pantalla, ejecuta scripts y recarga el archivo después de escribir. |

## Contenido

- [Requisitos](#requisitos)
- [Inicio rápido](#inicio-rápido)
- [Herramientas](#herramientas)
- [Seguridad al escribir](#seguridad-al-escribir)
- [Variables de entorno](#variables-de-entorno-opcionales)
- [Ejemplos](#ejemplos)
- [Estructura](#estructura)
- [Pruebas](#pruebas)
- [Regenerar las tablas desde StarUML](#regenerar-las-tablas-desde-staruml)
- [Licencia](#licencia)

## Requisitos

- **Python 3.9** o superior. No hace falta instalar paquetes.
- **StarUML** 7 u 8, para exportar y ver diagramas. Se busca en `STARUML_MCP_STARUML_BIN`, en las rutas de instalación
  de macOS (`~/Applications`, `/Applications`) y en un `.dmg` montado (`/Volumes/StarUML 8.1.0/StarUML.app`: la 8 se
  puede usar sin instalarla), Windows (`Program Files`, `%LOCALAPPDATA%\Programs`) y Linux (`/opt/StarUML`), y como
  `staruml` en el `PATH`. En macOS, si hay varias, gana la versión más nueva.
- **Chrome, Chromium o Edge** (opcional), para convertir SVG a PNG y recortar zonas.
- Funciona en macOS, Linux y Windows.

## Inicio rápido

1. Descarga el repositorio:

   ```bash
   git clone https://github.com/AlejandroMontijo/MCP-StarUML.git
   ```

2. Registra el servidor en tu cliente MCP.

   **Claude Code:**

   ```bash
   claude mcp add staruml -- python3 /ruta/a/MCP-StarUML/server.py
   ```

   Agrega `--scope project` para guardarlo en el `.mcp.json` del proyecto y compartirlo con quien use la misma
   carpeta, o `--scope user` para tenerlo en todos tus proyectos.

   **Claude Desktop y otros clientes** usan un archivo de configuración con este formato:

   ```json
   {
     "mcpServers": {
       "staruml": {
         "command": "python3",
         "args": ["/ruta/a/MCP-StarUML/server.py"]
       }
     }
   }
   ```

   En Windows usa `python` en lugar de `python3` y la ruta con `\\`. También se puede arrancar como módulo:
   `python3 -m staruml_mcp` desde la carpeta del repositorio.

3. Comprueba que funciona pidiéndole al asistente algo como *"¿qué diagramas tiene `proyecto.mdj`?"* o llamando a
   `staruml_estado`, que dice si encontró StarUML, Chrome y la carpeta de respaldos.

## Herramientas

Son 44, en seis grupos. En la columna **Tipo**:

- **lectura**: no escribe nada.
- **agrega**: solo agrega al modelo.
- **cambia**: puede reemplazar o quitar algo que ya existe, o sobrescribir un archivo.

### Consultar y validar

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `staruml_estado` | lectura | Dice si StarUML está abierto y dónde están su CLI (con su versión), Chrome y la carpeta de respaldos. `staruml_abierto` es `null` si no se pudo revisar. Con la API de StarUML encendida, `en_vivo` dice qué archivo tiene abierto y si tiene cambios sin guardar. |
| `staruml_reglas` | lectura | Devuelve las convenciones de trabajo de [`docs/reglas.md`](docs/reglas.md). |
| `mdj_resumen` | lectura | Lista los diagramas (tipo, nombre, id, cuántas vistas, cuál abre por defecto) y cuenta las clases por estereotipo. |
| `mdj_modelo` | lectura | Clases y actores con estereotipo, atributos, métodos y documentación; asociaciones con multiplicidades, roles y navegabilidad; generalizaciones y dependencias. |
| `mdj_secuencia` | lectura | Mensajes numerados de un diagrama de secuencia y el orden de sus lifelines. |
| `mdj_comportamiento` | lectura | Estados y transiciones de un diagrama de estados, o nodos y flujos de uno de actividades. |
| `mdj_catalogo` | lectura | Tipos de diagrama de StarUML y los símbolos de cada paleta, con lo que necesita cada uno. |
| `mdj_geometria` | lectura | Posición y tamaño de las cajas y puntos de las líneas de un diagrama. |
| `mdj_buscar` | lectura | Busca elementos por nombre y/o tipo. |
| `mdj_validar` | lectura | Integridad (ids duplicados, referencias colgantes, `_parent` incoherente, metamodelo), revisión del modelo (`modelo`: nombres repetidos en un mismo contenedor, que StarUML marca como UML002; carpeta de análisis de un caso de uso sin su carpeta con diagramas en diseño; vistas que esconden los parámetros de las operaciones) y, con `oose`, reglas de robustez. Por omisión ninguna clase de análisis lleva métodos; con `metodos: "control_getset"` el control puede tenerlos y cada entity solo `getX`/`setX`/`isX` de sus atributos, y con `metodos: "control_entidad"` el control y las entity pueden tenerlos sin exigir get/set (por ejemplo, `guardarX` o `consultarX`). Las boundary y los actores, nunca. Las clases dentro de una carpeta de diseño no siguen las reglas de clases aunque lleven el ícono de robustez. Avisa de las asociaciones con boundary o control que tienen flecha en los dos sentidos. Las reglas de mensajes de OOSE se aplican solo a las secuencias de análisis (lifelines de actores y clases de robustez), y en ellas cualquier fragmento que no sea `loop` (`alt`, `opt`...) es un problema: cada secuencia de análisis es un solo camino. Una secuencia de diseño, con interfaz, fachada u objetos de negocio, no las sigue. |
| `mdj_secuencia_revisar` | lectura | Revisa que las secuencias cuadren con el modelo de clases: que cada lifeline tenga un tipo que exista, que cada mensaje tenga una relación en el modelo (y no vaya contra la navegación, salvo del control a una boundary y de una pantalla al actor que la usa), que los mensajes al control sean operaciones suyas con sus parámetros (con `metodos: "todos"`, los de cualquier clase con operaciones; si el control no tiene operaciones, solo da un aviso), operaciones que nadie llama (no los constructores ni los métodos de clase), argumentos que no salen de ningún lado (un argumento que es un tipo, como `buscarCuenta(Long)`, no se revisa) y replies que no regresan a quien llamó o llegan cuando esa llamada ya terminó. En las de análisis revisa además el flujo: el actor solo le habla a la pantalla que está a la vista (la de entrada, con una nota al inicio que diga desde dónde se abre, o la última que mostró el control; cada vuelta de un `loop` termina donde empieza la siguiente) y cada flujo alterno empieza en el paso donde se desvía del flujo básico de su paquete, sin repetir los pasos de antes ni saltarse mensajes hasta desviarse. Con `clases`, también lo que falta dibujado en ese diagrama y lo que no sale en ninguna secuencia. No repite lo que ya revisa `mdj_validar`. |
| `mdj_diff` | lectura | Diferencias de modelo entre dos `.mdj`: elementos agregados y quitados, cambios de nombre, de atributos y de relaciones. |

### Exportar y ver

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `staruml_exportar` | cambia | Exporta a SVG, PNG, JPEG o PDF con el CLI de StarUML. Elige el diagrama por id, así que funciona con nombres repetidos o con caracteres raros; el archivo lleva el nombre del diagrama (los repetidos, `nombre__id`). Sobrescribe archivos con el mismo nombre. |
| `staruml_ver_visual` | cambia | Devuelve un diagrama como imagen PNG. Si StarUML tiene abierto ese archivo sin cambios sin guardar y su API está encendida, la dibuja StarUML mismo (más rápido, sin CLI ni Chrome); si no, lo exporta con el CLI. `fuente` (`auto`, `vivo` o `cli`) lo elige y la respuesta dice cuál se usó. Guarda una caché en la carpeta temporal y, si se pide, una copia en `salida` (debe ser `.png`; nunca reemplaza otro tipo de archivo). |
| `svg_revisar` | lectura | Revisa un SVG exportado: líneas que cruzan cajas, notas o textos, etiquetas encimadas y textos que se salen. Lee el SVG de StarUML 7 y el de StarUML 8 y da lo mismo con los dos. |
| `svg_recortar` | cambia | Recorta una zona de un SVG a PNG con Chrome. La `salida` debe ser `.png` y la zona debe caer dentro del SVG. |

### StarUML abierto (modo en vivo)

Usan la API local de StarUML 8.1 o más nueva (**Preferencias > API Server**, puerto `58321`). La primera vez StarUML
pregunta si permite el acceso a "MCP StarUML": elige **Allow**. El permiso dura hasta que StarUML se reinicia.

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `staruml_vivo_info` | lectura | Archivo abierto, si tiene cambios sin guardar, versión, el diagrama que está en pantalla y todos los diagramas con su id. |
| `staruml_vivo_imagen` | cambia | PNG de un diagrama (por id o nombre; sin él, el que está en pantalla) tal como se ve en StarUML, con lo que no se ha guardado, reducido a `max_lado` (1600 por omisión) con Chrome. Con `salida` guarda una copia `.png`. |
| `staruml_vivo_script` | cambia | Ejecuta JavaScript en StarUML (Script Console) y devuelve el resultado y la consola. Lo que cambie con `app.engine` o `app.factory` se puede deshacer en StarUML y queda sin guardar hasta que el usuario guarde. |

### Código

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `staruml_comparar_codigo` | lectura | Compara un diagrama de clases o de secuencia contra el código y da el porcentaje de coincidencia con lo que falta o sobra: clases, atributos con su tipo, métodos y constructores con su firma (cuántos parámetros, su nombre y su tipo, y el retorno; con sobrecargas: `discrepancias_firma`), herencia, asociaciones con su multiplicidad (las que van a una clase que no está en el diagrama no se exigen, como en el código de `staruml_diagrama_a_codigo`) y llamadas. |
| `staruml_diagrama_a_codigo` | cambia | Genera esqueletos de clases en Java, Python, TypeScript o C# con atributos, métodos, herencia y asociaciones (solo hacia clases del mismo diagrama), conservando los tipos del modelo. En Java, los miembros de clase salen con `static` (el `getInstance()` de un Singleton, con el tipo del diagrama) y se importan los tipos de `java.math`, `java.time`, Swing y AWT que use. No reemplaza archivos que ya existan salvo con `sobrescribir: true`. |
| `staruml_codigo_a_diagrama` | cambia | Importa clases, atributos con su tipo y métodos desde el código a un paquete del `.mdj`. Solo agrega lo que falta; con `modo: "sincronizar"` también pone el tipo del código en los atributos que ya existen y reporta lo que el código ya no tiene, sin quitarlo. |
| `staruml_programa_a_diagrama` | cambia | Dibuja el diagrama de clases de un programa ya hecho. Si es grande y tiene varios paquetes, hace un diagrama por paquete. |

### Editar el modelo

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `mdj_respaldar` | agrega | Copia el `.mdj` a la carpeta de respaldos (o a otra) y confirma que quedó idéntico. |
| `mdj_clase_crear` | agrega | Crea una clase (boundary, control, entity o sin estereotipo) o un actor, con atributos y documentación. Falla si ya hay uno con ese nombre en el paquete. |
| `mdj_paquete_crear` | agrega | Crea un paquete. Falla si ya hay uno con ese nombre en el mismo lugar. |
| `mdj_elemento_crear` | agrega | Crea un elemento de cualquier tipo de StarUML sin dibujarlo (nodo, componente, estado, acción, requisito, entidad ERD...). |
| `mdj_relacion_crear` | agrega | Crea una relación de cualquier tipo entre dos elementos sin dibujarla. |
| `mdj_asociacion_crear` | agrega | Crea una asociación entre clases, actores o interfaces, con multiplicidades, roles y navegabilidad. |
| `mdj_asociacion_editar` | cambia | Cambia multiplicidad, rol, navegabilidad o la clase de un extremo de una asociación. |
| `mdj_atributos` | cambia | Deja los atributos de una clase exactamente como se indican (conserva los que ya estaban y quita los que sobran). |
| `mdj_documentacion` | cambia | Pone el texto de documentación de un elemento. |
| `mdj_renombrar` | cambia | Cambia el nombre de un elemento y el texto en todas sus vistas. |
| `mdj_borrar` | cambia | Borra un elemento con lo que contiene, sus relaciones y todas sus vistas, también atributos y operaciones. |

### Dibujar

| Herramienta | Tipo | Qué hace |
|---|---|---|
| `mdj_diagrama_crear` | cambia | Crea un diagrama vacío de cualquier tipo, como lo crea StarUML. Con `por_defecto` le quita esa marca al anterior. |
| `mdj_dibujar` | agrega | Dibuja un símbolo de la paleta de StarUML. Solo los símbolos que en `mdj_catalogo` traen `va_sobre` (puerto, pin, invariante, auto-mensaje...) se ponen `sobre` otro. Note y Note Link van en cualquier diagrama. |
| `mdj_vista_agregar` | agrega | Dibuja en un diagrama un elemento que ya existe; una relación solo entre las vistas de sus extremos. Una clase copia el estilo de otra vista del mismo estereotipo (también si muestra las operaciones) con sus propios atributos y operaciones, y queda del alto con que StarUML la dibuja. Si esa vista esconde la firma de las operaciones y las de la clase reciben datos, la nueva la muestra. |
| `mdj_vista_mover` | cambia | Mueve o cambia el tamaño de una vista; lo que no se indica queda igual. |
| `mdj_linea_ruta` | cambia | Pone los puntos intermedios de una línea y calcula sus extremos igual que StarUML. |
| `mdj_linea_etiqueta` | cambia | Mueve una etiqueta de una línea (multiplicidad, rol o nombre) sin tocar la línea. |
| `mdj_nota` | cambia | Crea una nota o edita una existente; el alto se calcula según el texto. |
| `mdj_diagrama_generar` | agrega | Dibuja un diagrama completo de cualquier tipo a partir de listas de elementos y relaciones, con acomodo por capas o de secuencia. Las líneas se rutean para no cruzar cajas; las que no lo logran se listan en `lineas_que_cruzan_cajas`. Las que llegan por arriba a un actor, un artefacto o una interfaz de bola entran sobre su dibujo. |
| `mdj_secuencia_generar` | cambia | Rehace un diagrama de secuencia desde la lista de lifelines y mensajes: activaciones, espaciado y separación según el texto de los mensajes. Cada clave tiene su propia lifeline aunque se repita el tipo. También rehace las que StarUML guarda dentro de un subsistema o una clase (sin colaboración). Con `metodos` la revisión OOSE de la respuesta usa el mismo criterio que `mdj_validar`. En una secuencia de análisis la respuesta trae también la revisión del flujo (`flujo`: pantallas a la vista y alterno desde el desvío, como `mdj_secuencia_revisar`). |
| `mdj_robustez_generar` | cambia | Dibuja el diagrama de análisis (robustez) de un caso de uso: actores a la izquierda (uno `secundario`, como un servicio de correo, recibe la flecha), pantallas en columna con su nota debajo, un control y el modelo de dominio por capas con su herencia. Reusa los elementos y asociaciones que ya existen; en una asociación reusada solo cambia lo que se pide. Si se le pasan atributos de una entidad que ya existe, la deja con esos. Cada caja (pantallas, control y entidades) se mide con lo que muestra su vista: si copia el estilo de una que muestra las operaciones, también con las suyas. Acepta `metodos` como `mdj_validar`. |

## Seguridad al escribir

1. **StarUML abierto:** si StarUML tiene abierto ese mismo `.mdj`, sin cambios sin guardar y con su API encendida, la
   herramienta escribe el archivo y lo carga en StarUML; luego se revisa que StarUML tenga todos los elementos del
   archivo (`staruml_en_vivo` en la respuesta: `recargado`, `metodo` y lo que no cuadró). StarUML 8.1 puede quedar sin
   el archivo asociado: el MCP lo sigue reconociendo, pero para guardar desde StarUML hay que usar File > Save As y
   elegir el mismo archivo (la respuesta lo avisa en `aviso`). Si StarUML tiene cambios sin guardar en ese archivo,
   `forzar: true` respalda lo que StarUML tiene en memoria (`respaldos/<nombre>_staruml_sin_guardar_*.mdj`), escribe y
   lo vuelve a cargar, descartando esos cambios en StarUML. Si tiene cambios
   sin guardar, otro archivo, la API apagada o no se puede comprobar, no escribe. Se puede pasar `forzar: true` cuando
   se sabe que StarUML no tiene ese archivo cargado.
2. **Respaldo:** antes de cada guardado se copia el archivo a `respaldos/` y se compara byte por byte.
3. **Formato de StarUML:** se guarda igual que StarUML (UTF-8, tabuladores, saltos `\n`), así que el archivo abre sin
   cambios de formato.
4. **Revisión antes de escribir:** si el cambio dejaría ids duplicados, referencias colgantes, `_parent` incoherentes o
   números no válidos, no se escribe nada.
5. **Otro archivo:** con `salida: "otro.mdj"` los cambios van a una copia y el original no se toca. La salida debe ser
   `.mdj` y no reemplaza archivos que no lo sean.
6. **Nada se pierde en silencio:** lo que una herramienta omite, quita o no pudo hacer se reporta en la respuesta.

## Variables de entorno (opcionales)

| Variable | Por omisión | Uso |
|---|---|---|
| `STARUML_MCP_BACKUP_DIR` | `respaldos/` del repositorio | Carpeta de respaldos. |
| `STARUML_MCP_BACKUP_KEEP` | `100` | Respaldos que se conservan por archivo (`0` = todos). |
| `STARUML_MCP_STARUML_BIN` | — | Ruta del ejecutable de StarUML. |
| `STARUML_MCP_CHROME_BIN` | — | Ruta de Chrome, Chromium o Edge. |
| `STARUML_MCP_EXPORT_TIMEOUT` | `150` | Segundos máximos de una exportación (acepta decimales). |
| `STARUML_MCP_CHROME_TIMEOUT` | `30` | Segundos máximos de una conversión con Chrome. |
| `STARUML_MCP_LOG_LEVEL` | `WARNING` | Detalle de la bitácora por `stderr`: `DEBUG`, `INFO`, `WARNING` o `ERROR`. |
| `STARUML_MCP_ALLOWED_DIRS` | — | Carpetas permitidas, separadas por `:` (`;` en Windows). Si se define, ninguna ruta puede quedar fuera. |
| `STARUML_MCP_API` | `1` | `0` apaga el modo en vivo: el MCP no le habla a StarUML abierto. |
| `STARUML_MCP_API_PORT` | `58321` | Puerto de la API de StarUML, si se cambió en sus preferencias. |
| `STARUML_MCP_API_TIMEOUT` | `60` | Segundos máximos de una llamada a la API de StarUML. |

Las rutas relativas de `salida`, `carpeta`, `carpeta_salida` y `ruta_codigo` se toman desde la carpeta del `.mdj`.

## Ejemplos

Ver un diagrama (`staruml_ver_visual`):

```json
{"archivo": "proyecto.mdj", "diagrama": "cu_1", "salida": "cu_1.png", "max_lado": 1600}
```

Generar un diagrama de secuencia (`mdj_secuencia_generar`):

```json
{
  "archivo": "proyecto.mdj",
  "diagrama": "cu_1_FB",
  "lifelines": [
    {"clave": "asesor", "tipo": "Asesor"},
    {"clave": "pantalla", "tipo": "BC_Registro"},
    {"clave": "control", "tipo": "ControlRegistro"},
    {"clave": "cliente", "tipo": "Cliente"}
  ],
  "mensajes": [
    {"de": "asesor", "a": "pantalla", "nombre": "buscarCliente(rfc)"},
    {"de": "pantalla", "a": "control", "nombre": "buscarCliente(rfc)"},
    {"de": "control", "a": "cliente", "nombre": "consultarCliente(rfc)"},
    {"de": "cliente", "a": "control", "nombre": "cliente", "reply": true},
    {"de": "control", "a": "pantalla", "nombre": "mostrarCliente(cliente)"}
  ]
}
```

Diagrama de clases de un programa ya hecho (`staruml_programa_a_diagrama`):

```json
{"archivo": "proyecto.mdj", "ruta_codigo": "src/main/java", "omitir_accesores": true}
```

## Estructura

```text
server.py              Arranca el servidor (lo que se registra en el cliente MCP)
staruml_mcp/
  servidor.py          Protocolo JSON-RPC y definición de las herramientas
  mdj.py               Lectura, edición, validación y guardado seguro del .mdj
  uml.py               Los 28 tipos de diagrama: crear, dibujar, generar y validar
  robustez.py          Diagrama de robustez
  coherencia.py        Revisión de las secuencias contra el modelo de clases
  render.py            Exportación con el CLI de StarUML, revisión de SVG y recortes
  codigo.py            Lectura y generación de código, y comparación con el diagrama
  programa.py          Diagrama de clases de un programa ya hecho
  datos/               Metamodelo y plantillas de vistas tomados de StarUML
docs/
  reglas.md            Convenciones de modelado (la herramienta staruml_reglas las devuelve)
  catalogo.md          Cada tipo de diagrama con su notación y sus símbolos
herramientas/          Scripts para regenerar las tablas de datos/ desde un StarUML instalado
tests/                 Pruebas (pytest): python3 -m pytest tests
.github/workflows/     CI: ruff y pytest en macOS, Linux y Windows (Python 3.9 y 3.12)
.github/ISSUE_TEMPLATE/ Plantillas de issues (error y mejora) y de pull request
CHANGELOG.md           Cambios de cada versión
CONTRIBUTING.md        Cómo preparar el entorno y proponer cambios
```

## Regenerar las tablas desde StarUML

Las tablas de `staruml_mcp/datos/` salen del StarUML instalado. Para actualizarlas con otra versión:

```bash
python3 herramientas/extraer_metamodelo.py      # tipos, atributos y paletas
python3 herramientas/generar_referencia.py      # StarUML dibuja cada símbolo de cada paleta (salidas/referencia/)
python3 herramientas/extraer_plantillas.py      # plantillas de vistas a partir de ese dibujo
python3 herramientas/generar_catalogo.py        # vuelve a escribir docs/catalogo.md
```

## Pruebas

```bash
python3 -m pip install pytest ruff
ruff check --select F,E9 .
python3 -m pytest tests -q
```

Las pruebas usan modelos `.mdj` sintéticos y no necesitan StarUML; las que sí lo necesitan se omiten si no está
instalado. El CI las corre en cada push y pull request en macOS, Linux y Windows con Python 3.9 y 3.12. Para
contribuir, lee [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencia

[MIT](LICENSE). StarUML es un producto de MKLabs; este proyecto no está afiliado a ellos.
