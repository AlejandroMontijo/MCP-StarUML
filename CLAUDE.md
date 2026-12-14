# Contexto del Proyecto: MCP StarUML (Guía para Claude Code)

Este documento proporciona el contexto completo del repositorio, arquitectura, historial de cambios recientes, decisiones de diseño y convenciones para sesiones de trabajo con Claude Code.

---

## 1. Visión General del Proyecto

**MCP StarUML** es un servidor Model Context Protocol (**MCP**) autónomo desarrollado en Python 3.9+ (sin frameworks pesados, basado en JSON-RPC 2.0 por `stdio`) que permite a asistentes de IA interactuar con proyectos StarUML (`.mdj`) sin abrir la interfaz gráfica:
- **Inspección visual:** Exporta diagramas a imágenes PNG de alta fidelidad y las entrega directamente en el protocolo MCP (`staruml_ver_visual`).
- **Sincronización con código:** Compara diagramas de clases y de secuencia contra código fuente (**Java, Python, TypeScript/JavaScript, C#, Kotlin y Go**), calculando porcentaje de alineación y reportando discrepancias (`staruml_comparar_codigo`).
- **Ingeniería inversa y generación:** Genera esqueletos de código limpios a partir del modelo (`staruml_diagrama_a_codigo`) e importa código fuente a diagramas `.mdj` (`staruml_codigo_a_diagrama`).
- **Edición segura:** Respaldos automáticos verificados byte a byte, prevención de sobreescritura si StarUML tiene el archivo abierto, y validación estricta de reglas OOSE (Boundary-Control-Entity).

---

## 2. Estructura de Archivos del Repositorio

Desde el 2026-10-11 el código vive en el paquete `staruml_mcp/` y la documentación en `docs/`:

```text
MCP StarUML/
├── server.py              # Punto de entrada: python3 server.py (o python3 -m staruml_mcp)
├── staruml_mcp/
│   ├── servidor.py        # Protocolo JSON-RPC y registro de las 48 herramientas (@tool + esquema + anotaciones)
│   ├── mdj.py             # Lectura, manipulación JSON, validación (reglas_oose) y guardado seguro del .mdj
│   ├── uml.py             # Motor genérico: los 28 tipos de diagrama y sus símbolos desde plantillas y metamodelo
│   ├── robustez.py        # Diagrama de análisis (robustez) con la disposición del curso (mdj_robustez_generar)
│   ├── coherencia.py      # Revisión de secuencias contra el modelo de clases (mdj_secuencia_revisar)
│   ├── render.py          # Exportación con el CLI de StarUML, revisión de SVG y recorte a PNG (Chrome)
│   ├── vivo.py            # Modo en vivo: API local de StarUML 8.1+ (estado, imagen, script, recargar tras escribir)
│   ├── codigo.py          # Parsers de código, generadores y comparación diagrama <-> código
│   ├── programa.py        # Diagrama de clases de un programa ya hecho (acomodo por capas y ruteo sin cruces)
│   └── datos/             # metamodelo.json y plantillas_vistas.json (generados desde StarUML)
├── docs/
│   ├── reglas.md          # Convenciones de modelado; la herramienta staruml_reglas lo devuelve
│   └── catalogo.md        # Catálogo de diagramas y símbolos con secciones de UML 2.5.1 (generado)
├── herramientas/          # Scripts que regeneran datos/ y docs/catalogo.md, y la extensión de StarUML que dibuja la referencia
├── tests/                 # Pruebas pytest con modelos .mdj sintéticos (apoyo.py arma los modelos; conftest.py los aísla)
├── .github/workflows/     # CI: ruff y pytest en macOS (3.12), Linux y Windows (3.9 y 3.12) en cada PR y push a main
├── README.md              # Uso: instalación, herramientas, seguridad, variables de entorno
├── CLAUDE.md              # Este archivo
└── .gitignore             # Ignora scratch/, pruebas/, respaldos/, salidas/, referencias/ y .pytest_cache/
```

Imports entre módulos: relativos dentro del paquete (`from . import mdj as M`); desde fuera,
`from staruml_mcp import mdj as M`. Los respaldos van a `respaldos/` en la raíz (o `STARUML_MCP_BACKUP_DIR`).

> **Pruebas y CI:** `tests/` se versiona (se quitó y se restauró el 2026-10-11). La integración continua
> (`.github/workflows/pruebas.yml`, restaurada el 2026-10-18) corre `ruff check --select F,E9 .` y la suite en macOS,
> Linux y Windows con Python 3.9 y 3.12 en cada PR y push a main (en Linux, 3.9 corre en Ubuntu 24.04: desde el 2026-12-04
> `ubuntu-latest` es 26.04 y `actions/setup-python` no tiene 3.9 para ella); igual conviene correr las pruebas en local
> antes de cada PR.
> Las que necesitan StarUML se omiten en el CI. `pruebas/`, `respaldos/` y `salidas/` son carpetas locales e ignoradas. Las pruebas que usan un modelo real se omiten si no hay `pruebas/*.mdj` ni `STARUML_MCP_MODELO_REAL`.

---

## 3. Resumen de lo Realizado en la Sesión Anterior

1. **Reconstrucción y Verificación Completa del Modelo:**
   - Se reconstruyó desde la plantilla inicial el caso de uso *"Gestionar contratación y orden de entrega"*.
   - **Diagrama de Clases (`cu_1`):** 27 clases/actores (6 boundary, 1 control, 18 entity, 2 actores), 50 asociaciones, 92 atributos y 6 notas de especificación.
   - **Diagrama de Secuencia Básico (`cu_1_FB`):** 25 lifelines y 66 mensajes cubriendo los flujos F1 a F5.
   - Se configuró `defaultDiagram: true` en `cu_1_FB` para que StarUML lo abra directamente.
   - Puntuación de comparación contra el modelo de referencia: **20/20 (100.0% match)** con **0 violaciones OOSE**.

2. **Generación de los Flujos Alternativos (`cu_1_FA`):**
   - Se creó el diagrama de secuencia para los flujos alternativos en la interacción `flujos alternativos` del `.mdj`:
     - **FA1:** Búsqueda de cliente no registrado y captura de datos.
     - **FA2:** Evaluación técnica negativa y selección de equipo alternativo (CAT 336).
     - **FA3:** Unidad no disponible en periodo y selección de unidad/fechas alternativas.
     - **FA4:** Cancelación de la solicitud antes de formalizar.
     - **FA5:** Rechazo de la propuesta final en F5 (sin generación de contrato ni orden de entrega).
   - Métricas de `cu_1_FA`: **14 lifelines**, **40 mensajes**, activaciones anidadas correctas y 0 errores OOSE.

3. **Nuevas Capacidades de Inspección Visual y Sincronización:**
   - Creación de `staruml_compare.py` (hoy `staruml_mcp/codigo.py`): parser políglota (Java, Python, TypeScript, C#) para comparar entidades, métodos, atributos, multiplicidades de asociaciones y flujo de llamadas en secuencias.
   - Creación de `staruml_ver_visual`: genera y entrega imágenes PNG de alta resolución en tiempo real vía MCP.
   - Creación de herramientas de generación de esqueletos e importación de código hacia el `.mdj`.

4. **Reglas de Git y Limpieza:**
   - **Prohibido mencionar "Figma"** en los commits, código o documentación.
   - **Prohibido subir la carpeta `pruebas/`** al repositorio remoto (ya fue desindexada con `git rm -r --cached`).
   - El `README.md` y `reglas.md` fueron reescritos para ser **100% genéricos y agnósticos** de cualquier proyecto o curso particular.

---

## 3b. Campaña de pruebas y plan de mejora (2026-09-29)

- `PLAN_DE_MEJORA.md` (retirado del repo el 2026-10-11) documentaba 56 bugs confirmados y su corrección; en ese momento `tests/` los cubría con regresiones.
- El guardado es transaccional: `Doc.save()` rechaza un cambio que agregue ids duplicados, referencias colgantes, `_parent` incoherente o NaN.
- Nada se pierde en silencio: el importador de código es aditivo por defecto (`modo: "sincronizar"` explícito), el generador no sobrescribe sin `sobrescribir: true` y la regeneración de secuencias conserva las notas.
- La detección de "StarUML abierto" cubre macOS, Linux y Windows y bloquea si no puede verificar (`forzar: true` para omitirla).
- Render portable: StarUML y Chrome se buscan en rutas típicas, `PATH` y `STARUML_MCP_STARUML_BIN` / `STARUML_MCP_CHROME_BIN`; sin `sips` ni `perl`.
- Fase 3 completa: bitácora por `stderr` (`STARUML_MCP_LOG_LEVEL`), coherencia caso de uso ↔ paquete de robustez, generador C#, parsers de Kotlin y Go, auto-mensajes en `mdj_secuencia_generar`, y lectura (`mdj_comportamiento`) y validación de diagramas de estados y de actividades.
- Auto-mensajes en secuencias: confirmados en StarUML real; el texto se coloca con alpha/distance desde el tramo vertical del lazo (ver §3c).
- `staruml_programa_a_diagrama` (v2.1.0) dibuja el diagrama de clases de un programa Java completo. Las vistas de enumeración y de realización de interfaz se confirmaron en StarUML real (`test_staruml_dibuja_el_diagrama_de_un_programa` pasó en macOS). La regla "en análisis no se ponen métodos" de `reglas_oose` aplica solo a boundary, control, entity y actores, así que esas clases de diseño no se marcan.

## 3c. Todos los diagramas y simbolos de StarUML (2026-10-01, v2.2.0)

- Fuentes: el metamodelo y las paletas (`toolbox/*.json`) salen del `resources/app.asar` de StarUML 6.3.1
  (`herramientas/extraer_metamodelo.py`). Las plantillas las dibuja el propio StarUML: la extension
  `herramientas/staruml_extension/mcp-referencia` corre con `StarUML exec semilla.mdj -c mcp:dibujar-todo`
  (`herramientas/generar_referencia.py`) y `herramientas/extraer_plantillas.py` saca cada simbolo de
  `salidas/referencia/referencia.mdj` (antes `pruebas/referencia/`). La especificacion OMG UML 2.5.1 no se versiona; `docs/catalogo.md` cita sus secciones.
- 28 tipos de diagrama y 419 simbolos con plantilla. Sin plantilla: Interface Realization en SysML BDD y Constraint
  Parameter en SysML parametrico (StarUML los rechaza en un dibujo generico).
- Marcadores de plantilla: `@n` (objetos propios), `@diagrama`, `@dueno` / `@dueno2...` (contenedor del diagrama y sus
  ancestros), `@cola` / `@cabeza` (+ `_m` para su elemento), rutas como `@dueno/regions/0` o `@cabeza/>tail/>model`
  ('>' sigue una referencia, '..' sube) y `@ext:` (se resuelve por tipo y nombre, p. ej. estereotipos del perfil).
- Detalles de StarUML 6.3.1 descubiertos al generar la referencia: `exec` se cae (codigo 127) si recibe `-a`, asi que la
  extension lee `plan.json` junto al `.mdj`; los dialogos de confirmacion bloquean la ventana oculta (la extension los
  contesta y aplica antes el perfil estandar); el simbolo Frame abre un selector de elemento (se crea por la fabrica);
  una contencion de un elemento en si mismo lo saca del arbol y StarUML ya no lo guarda.
- El metamodelo de StarUML no marca tipos abstractos ni exige el tipo declarado de cada campo (guarda manejadores de
  excepcion en `Activity.edges`); `uml.es_abstracto` lo infiere y `validar_metamodelo` solo exige que el campo exista.
- Galeria (`tests/galeria.py`, `tests/test_galeria.py`): un diagrama de cada tipo con todos los simbolos de su paleta,
  construido con `mdj_diagrama_generar`. Con StarUML, `test_staruml_dibuja_la_galeria` exporta los 28 y no deja pasar de
  `MAX_OBSERVACIONES_GALERIA` (13) observaciones de `svg_revisar`; las que quedan son etiquetas de lineas sobre nombres de
  contenedores (sujeto, paquete), sobre una activacion o sobre la etiqueta de un puerto, y lineas largas entre elementos
  anidados de raices distintas (no se rutean, van rectas).
- `mdj_diagrama_generar`: carriles en bandas (`_capas_flujo`, camino mas largo), disposicion `secuencia`, `sobre` hacia
  lineas, claves de relaciones y vistas existentes (`@marco`), marcos que envuelven todo al final, entrada lateral a
  figuras con el nombre abajo (`_ruta_lateral`) y aviso de lineas que atraviesan contenedores que encapsulan
  (`ENCAPSULAN`); `mdj_validar` hace la misma revision en cualquier diagrama (`lineas_que_salen`).
- `svg_revisar` respeta `dominant-baseline` (StarUML usa `central` y `text-before-edge`), mide los textos girados con su
  matriz y no cuenta como linea el dibujo propio de una figura sin nada adentro.
- Auto-mensajes en secuencias: StarUML ignora el left/top de la etiqueta y la pone con alpha/distance desde el tramo
  vertical del lazo. `generar_secuencia` usa alpha +pi/2 y distancia de medio ancho: queda a la derecha del lazo, sin
  tapar la activacion (`test_staruml_dibuja_los_auto_mensajes` ya pasa).

## 3d. Retro de las pruebas con casos reales (2026-10-01)

Hallazgos al generar a mano casos completos (pedido en linea, ferreteria CU-01) y como quedaron resueltos en la
herramienta, para que quien la use obtenga el diagrama correcto a la primera:

- Robustez con `mdj_diagrama_generar`: los iconos de boundary/control/entity se estiran si se les da tamano, no
  muestran atributos, la paleta de clases no trae actor y el ruteo generico deja flechas sueltas. Ahora el generador
  lo rechaza y remite a `mdj_robustez_generar` (staruml_mcp/robustez.py).
- `mdj_robustez_generar` sigue la convencion del curso (ejemplo que dio el usuario): actor | pantallas en columna con
  nota | control | modelo de dominio por capas segun la navegabilidad, rutas de programa.py (sin cruces), flechas
  de navegacion por defecto y sin lineas control-entidad salvo `lineas_control`. Las notas buscan el primer lugar que
  no toque las diagonales. Las etiquetas de los extremos en tramos verticales se separan de la linea.
- La direccion de las asociaciones importa: un ciclo (Pedido -> Cliente con Cliente -> Solicitud -> ... -> Pedido)
  manda entidades al fondo con lineas largas; escribirlas en el sentido de la navegacion (Cliente -> Pedido).
- Una entidad con muchas asociaciones (Producto) junta sus multiplicidades: el ruteo reparte puertos dejando el ancho
  de sus etiquetas (robustez y, desde el 2026-10-18, tambien `programa.rutas`; ver §3e).
- Clase asociacion en `mdj_diagrama_generar`: su caja se coloca en el primer lugar libre de cajas y lineas (tambien
  la suya) y esas relaciones se dibujan al final.
- `mdj_validar` (metamodelo) admitia solo las vistas de la paleta del diagrama: las de la paleta comun (notas, texto,
  figuras) van en cualquier diagrama (`uml.COMUNES`).

## 3e. Auditoría, reorganización y revisión de secuencias (2026-10-11)

- Auditoría completa con reproducciones en StarUML real: se corrigieron más de 40 fallas. Entre ellas: ids duplicados
  en `mdj_secuencia_generar` con dos lifelines del mismo tipo; `svg_recortar`/`staruml_ver_visual` que podían pisar el
  `.mdj` (`salida` solo `.png`); `mdj_borrar` de atributos y operaciones; extremos de asociación que aceptaban diagramas;
  caché de `ver_visual` por ruta, contenido e id; exportar por id con nombres repetidos o raros; importador que solo
  agrega y busca la clase solo en el paquete; mensajes de `UMLMessage` en la interacción; bucles de contención en
  `mdj_diagrama_generar`; parsers por indentación (Python), sin `;` (TypeScript) y clases parciales (C#).
- Anotaciones MCP revisadas en las 41 herramientas: `readOnlyHint` solo si no escribe nada y `destructiveHint` si
  reemplaza, quita o sobrescribe algo.
- `mdj_robustez_generar`: al reusar una asociación solo cambia lo que se pide (antes la pisaba con valores por omisión);
  acepta `actores[].secundario` y `generalizaciones`.
- `mdj_validar` acepta `metodos: "control_getset"` (el control con métodos y cada entity solo get/set/is de sus atributos).
- Tipos en la ida y vuelta código <-> modelo: se conservan char, short, byte, float, Long, BigDecimal y fechas
  (`Date` en C# es `DateOnly`); un tipo deducido de un valor no pisa uno declarado.
- `mdj_clase_crear` y `mdj_paquete_crear` no duplican nombres en el mismo contenedor.
- Nueva herramienta `mdj_secuencia_revisar` (coherencia.py, solo lectura): lifelines contra el modelo, relación y
  navegación para cada mensaje, métodos del control con su número de argumentos, argumentos sin origen, replies que
  regresan a quien llamó (también en fragmentos alt/par) y clases del diagrama que no salen en ninguna secuencia.
- `mdj_secuencia_generar` y `mdj_robustez_generar` aceptan `metodos` (como `mdj_validar`) para su revisión OOSE; las pruebas
  del modelo real lo usan con `control_getset` cuando el control tiene métodos.
- Resuelto el 2026-10-18: `depende_de` en robustez usa la asociación que ya existe en el modelo (no hay que repetirla);
  `mdj_diagrama_crear` con un nombre que comparten un caso de uso y un paquete va al tipo que exige el diagrama o al
  paquete, y avisa cómo pedir el otro (`Tipo:Nombre`); `mdj_dibujar` dibuja Note y Note Link (paleta común) en cualquier
  diagrama y `mdj_catalogo` los lista en `comunes`.
- Resuelto el 2026-10-18, cruces y etiquetas:
  - El orden de cada fila (`programa._acomodar_componente`, que también usa el dominio de robustez) se queda con el de
    menos cruces de las pasadas por baricentro. Luego intercambia cajas vecinas mientras eso quite cruces.
    - Dominio real del CU-01: de 2 cruces a 0.
    - 200 dominios al azar: de 199 cruces a 86.
    - Los que quedan no se quitan intercambiando dos cajas vecinas (mínimo local del acomodo por capas).
  - Diagrama de un programa:
    - El acomodo ya no depende de los ids, que salen del reloj: el mismo programa da el mismo dibujo.
    - Cada línea entre el mismo par va por su lado, en paralelo.
    - Los puertos dejan el ancho de la multiplicidad (derecha) y del rol (izquierda); la caja se ensancha hasta
      `ANCHO_MAX` si no caben.
    - Las líneas son ortogonales y alinean sus puertos.
    - `etiquetas_extremos` pone cada etiqueta en el primer lugar libre junto a su caja.
    - En la tienda de las pruebas no queda nada encimado.
    - En 30 programas al azar de 10 a 30 clases (2270 etiquetas) quedan 79 choques de etiqueta con línea (antes 2350).
- Resuelto el 2026-10-19, rutas de `mdj_diagrama_generar`:
  - Desde el cambio anterior, `programa.rutas` da cada ruta por `(a, b, j)` y el generador la buscaba por `(a, b)`: sus
    líneas salían rectas. `_sin_cruces` rehacía casi todas, pero no las que crean una caja (objeto de enlace): en
    `G05 Componentes` el enlace de config a api-v2.jar pasaba sobre perfil y la galería con StarUML fallaba.
  - Con las rutas de vuelta, los puertos de arriba de un ícono (actor, artefacto, bola de una interfaz) se repartían en
    toda su caja, que es tan ancha como el nombre, y la línea quedaba en el aire. `rutas` acepta `bandas` y el
    generador manda el dibujo del ícono (`uml._dibujo_icono`, como `computeIconRect` de StarUML) solo para el lado de
    arriba: por abajo la línea cuelga del nombre.
  - Lo mismo en las líneas que no van por esas rutas (de algo anidado hacia afuera): `_sin_cruces` rehace la que llega
    por arriba fuera del dibujo y `_ruta_libre` no la propone. Pasaba ya antes: en el diagrama Renta de
    `test_staruml_dibuja_casos_de_uso_con_sistema`, la línea de Confirmar renta (dentro del sujeto) a Servicio de
    Correo llegaba en diagonal a un lado de la cabeza. A la bola de una interfaz no se le aplica: StarUML le pega sus
    realizaciones y dependencias.
  - Lo cubren sin StarUML `test_componentes_sin_lineas_sobre_cajas` y
    `test_ninguna_linea_queda_en_el_aire_junto_a_un_icono` (galería),
    `test_lineas_que_llegan_por_arriba_a_un_icono_van_sobre_su_dibujo` (rutas) y
    `test_generar_linea_de_un_caso_de_uso_a_un_actor_llega_a_su_dibujo`. `en_el_aire` (apoyo.py) revisa también lo que
    llega por arriba fuera del dibujo.

## 3f. Métodos de persistencia en las entity (2026-10-18)

- `metodos: "control_entidad"` en `mdj_validar`, `mdj_secuencia_generar` y `mdj_robustez_generar`: el control y las
  entity pueden tener cualquier método (p. ej. los de persistencia que el control le pide a cada entity: guardarX,
  consultarX, actualizarX), sin exigir get/set; las boundary y los actores siguen sin métodos.
- `regla_metodos` (`tests/test_modelo_real.py`) elige `control_entidad` si alguna entity tiene métodos que no son
  get/set; si no, `control_getset` cuando el control tiene métodos, y si no, `ninguno`.

## 3g. Entidades que muestran sus métodos (2026-10-18)

- `vista_nueva` copia el estilo de otra vista del mismo estereotipo (`plantilla_vista`). Si esa muestra las
  operaciones, la nueva también: antes se quedaba con los renglones de la otra clase y con el alto de solo los
  atributos. Ahora rehace el compartimento con las operaciones de su clase (`rehacer_operaciones_vista`) y le da el
  alto con que StarUML la dibuja (`alto_minimo_vista`): ícono 40, nombre 25 y, por cada compartimento que se ve,
  15 por renglón más 8 (vacío, 10). Qué compartimentos se ven lo decide StarUML con `suppressAttributes` y
  `suppressOperations`, no con el `visible` guardado en cada compartimento (`muestra_compartimentos`).
- `mdj_robustez_generar` dibuja primero las pantallas, el control y las entidades y los mide con lo que muestran
  (`renglones_vista`, `alto_minimo_vista`); después del acomodo los mueve a su lugar. La columna de pantallas, sus
  notas y la altura del control usan esas medidas (antes, 65 fijo). Con un modelo real cuyas entity muestran sus
  métodos medía solo los atributos, StarUML agrandaba las cajas y las cinco líneas que salen por abajo de una entidad
  salían por los lados, con sus "1" encimados (`svg_revisar`: línea sobre texto y textos encimados); no venía del
  reparto de etiquetas en el mismo canal (§3d). Un control que copia la vista de otro que muestra sus métodos también
  quedaba guardado con 65 y StarUML lo dibujaba más alto. Lo cubren
  `test_entidades_que_muestran_operaciones_se_miden_con_ellas`,
  `test_pantallas_y_control_que_muestran_operaciones_se_miden_con_ellas` y, con StarUML,
  `test_staruml_dibuja_limpia_una_entidad_con_cinco_lineas_por_abajo_que_muestra_operaciones`.

## 3h. Clases que se llaman igual en otro paquete (2026-10-20)

- `extraer_elementos_diagrama` (lo usan `staruml_diagrama_a_codigo` y `staruml_comparar_codigo`) juntaba las
  asociaciones y la herencia por nombre de clase. Una clase de diseño que se llama como una del dominio (p. ej. el
  coordinador de pantallas y la entity del mismo nombre) se quedaba con las asociaciones de la otra: el código generado
  no las traía (su destino no está en el diagrama) y la comparación las pedía, así que no llegaba al 100 %. Con el modelo
  real fallaba `test_java_de_cada_diagrama_de_clases_del_modelo_real_compila`. Ahora se buscan por id; lo cubre
  `test_clase_que_se_llama_igual_en_otro_paquete_no_toma_sus_relaciones`.
- Cada id dibujado guarda su clave en `clases`: una clase sin `name` (un .mdj editado a mano) queda con la clave `''`
  y sus relaciones van ahí, sin `KeyError`. Lo cubre `test_clase_dibujada_sin_nombre_no_rompe_la_extraccion`.
- Asociaciones hacia una clase que no está en el diagrama (por id): la extracción marca `destino_en_diagrama` y el
  generador y la comparación usan el mismo criterio (`_destino_fuera_del_diagrama`). El generador no escribe el campo
  (no compilaría) y la comparación no lo exige; si el código sí lo tiene, el campo no sale como atributo de más. Antes
  la comparación lo pedía y el código generado del diagrama no llegaba al 100 %. Lo cubre
  `test_asociacion_hacia_una_clase_que_no_esta_en_el_diagrama`.

## 3i. Secuencias y diagramas de diseño (2026-10-21)

- Un modelo con la fase de diseño (como el ejemplo de la sesión de análisis a diseño: UsuarioExterno → interfaz del
  subsistema → fachada «Facade» → control → objetos de negocio «Singleton», con los tipos en los mensajes) daba en
  `mdj_validar` un "Mensaje no válido en OOSE" por cada mensaje de diseño y un aviso por el control en etiqueta.
  `mdj.secuencia_de_analisis(doc, dg)` dice si todas las lifelines son actores o clases de robustez; las reglas de
  mensajes de `reglas_oose` y la de "a los actores solo les hablan las boundaries" de
  `test_reglas_de_robustez_del_caso_de_uso` se aplican solo a esas. La notación de iconos se exige solo en diagramas
  de clases sin clases de diseño. La estructura de las vistas de mensaje se revisa en todas.
- `mdj_secuencia_revisar`: un argumento que es un tipo (`Long`, `String`, `List`...; los nombres de clase del modelo ya
  se aceptaban) no se revisa, y los constructores y métodos de clase (`getInstance`) no se piden en las secuencias.
- `generar_secuencia`: una llamada hacia la derecha justo después de un auto-mensaje de quien llama deja el ancho de la
  activación anidada. Antes su etiqueta pisaba esa activación, que termina justo antes del mensaje y crece si se baja:
  el mensaje se bajaba cientos de píxeles (en un caso, unos 1750).
- `test_java_de_cada_diagrama_de_clases_del_modelo_real_compila`: las clases de otros diagramas que usa el código (los
  DTO en la interfaz de un subsistema) se compilan vacías junto (`clases_de_otros_diagramas`).
- Lo cubre `tests/test_secuencias_de_diseno.py` (las cinco fallan sin estos cambios).

## 3j. Firmas y constructores en la comparación con código (2026-12-03)

- `staruml_comparar_codigo` comparaba los métodos solo por nombre: `aEntidad(dto)` del diagrama contra
  `aEntidad(DetalleDanioDTO dto, Long idUnidad)` salía igual, y el constructor privado de un BO (`EquipoBO()`) salía como
  faltante porque los lectores de código descartaban los constructores.
- Ahora, por cada nombre se emparejan las sobrecargas del diagrama con las del código (`_emparejar_sobrecargas`: firma
  idéntica, luego solo nombres o retorno distintos, luego mismo número de parámetros) y cada par se revisa con
  `_diferencias_firma`: cantidad, nombre y tipo de cada parámetro por posición y retorno. Lo que cambia va en
  `metodos.discrepancias_firma` y vale la mitad, como un atributo con otro tipo. Un retorno ausente en el diagrama es
  `void`; lo que el código no dice (Python sin anotaciones, JavaScript, `p0` de Go) no se compara.
- Los lectores guardan `constructores` (Java, C#, TypeScript, Python `__init__`, Kotlin primario y secundarios, Go
  `NewX`); la extracción marca `es_constructor` (nombre de la clase, `__init__` o «create») y la multiplicidad de un
  parámetro lo vuelve `List<>`. Sin constructor escrito vale el implícito sin parámetros.
- Los generadores sacan los constructores del diagrama como constructores con su visibilidad; antes Java hacía un método
  `equipoBO()` y C# uno `EquipoBO_()`.
- `test_java_no_repite_los_get_set_del_modelo_y_compila` y `test_metodo_que_se_llama_como_un_campo_no_choca` pedían
  100 %: su modelo trae `getNombre()` sin retorno (el generador lo saca del campo, `String`) y dos `aplicar(int, int)`
  (queda uno). Ahora piden exactamente esos hallazgos. Lo cubre `tests/test_firmas.py`.

## 3k. StarUML 8 (2026-12-04)

- La 8 (8.1.0) es nativa (Metal/AppKit), no Electron: no trae `app.asar`. Su CLI tiene los mismos subcomandos y opciones
  (`image|pdf|html|exec|ejs`, `-f -s -o`). Se puede usar desde el `.dmg` montado.
- `staruml_cli()` busca también `/Volumes/*/StarUML.app` (`_STARUML_DMG`) y, en macOS, gana la versión más nueva
  (`version_staruml`, del `Info.plist`); `staruml_estado` la reporta.
- SVG de la 8: sin `transform` (coordenadas ya corridas), línea base `alphabetic`, `rotate(-90 cx cy)`, cajas y
  activaciones con `<path>`, sombras con `fill-opacity`, colores `rgb()` y tema del sistema. `revisar_svg` calcula el
  desfase (`_desfase_sin_transform`: rectángulos contra vistas o borde del modelo) y la línea tapada por el fondo de su
  propia etiqueta no cuenta (`_lineas_bajo_su_etiqueta`, solo sin `transform`). Con el CU-02 (31 diagramas) y la galería,
  la 7 y la 8 dan lo mismo. La marca `UNREGISTERED` (7 sin licencia) ya no se revisa: con ella fallaban 11 pruebas.
- `.mdj` guardado por la 8: `documentVersion: 8` en la raíz, colores como variables (`$gray5`), `EdgeLabelView.visible`
  explícito. El MCP lo lee, valida y edita sin cambios; lo que dibuja se ve bien en la 8.
- Lo cubre `tests/test_staruml8.py` (sin StarUML).

## 3l. Modo en vivo con la API de StarUML (2026-12-13)

- Idea tomada del MCP oficial (`staruml/staruml-mcp-server`): StarUML 8.1 trae una API local (`127.0.0.1:58321`,
  Preferencias > API Server) con `request_api_token` (diálogo Allow; 401 si StarUML se reinició, 404 en la 7),
  `execute_script` (QuickJS de la Script Console, 30 s), `get_all_diagrams_info` y `get_diagram_image_by_id`.
- `staruml_mcp/vivo.py` la usa sin dependencias (urllib). `Doc.save()`: si StarUML está abierto con ese mismo archivo
  y sin cambios sin guardar, escribe y lo carga en StarUML con `app.project.loadFromJson` (mismo contenido) y revisa
  que StarUML tenga todos los ids del archivo (`doc.vivo`, `staruml_en_vivo` en la respuesta). Con cambios sin guardar
  u otro archivo no escribe; sin API, como antes.
- Probado con StarUML 8.1.0 real (2026-12-13): los resultados de `execute_script` llegan como texto de consola (un
  texto entre comillas: `JSON.stringify` llega con doble comilla y `vivo.script` lo decodifica); `get_all_diagrams_info`
  da `[{id, type, name, description}]`. `project:open` **ignora la ruta**: abre el selector de archivos y la API no
  contesta mientras está abierto, así que no se usa. `app.project` solo tiene getFilename, newProject, closeProject,
  loadFromJson e importFromJson (sin loadFromFile). Tras `loadFromJson` el proyecto puede quedar sin archivo
  (`getFilename()` null) y asignar `app.project.filename` solo crea una propiedad suelta (no se usa): el proceso
  recuerda ruta e id del Project (`vivo._cargado`) para reconocerlo en la siguiente escritura; la respuesta avisa que
  guardar desde StarUML pide Save As. Después de `app.repository.undo()` StarUML deja `isModified()` en true: con
  cambios sin guardar el MCP no escribe salvo con `forzar`, que respalda lo que StarUML tiene en memoria
  (`writeObject`, `respaldos/<nombre>_staruml_sin_guardar_*.mdj`), escribe y vuelve a cargar.
  `get_diagram_image_by_id` da el PNG a resolución Retina (un diagrama grande, ~15 MB): `render.reducir_png` lo baja a
  `max_lado` con Chrome.
- `staruml_ver_visual` pide la imagen a StarUML cuando tiene ese archivo sin cambios (`fuente`). Herramientas nuevas:
  `staruml_vivo_info`, `staruml_vivo_imagen`, `staruml_vivo_script`.
- Pruebas: `tests/test_vivo.py` con `tests/staruml_api_falsa.py` (imita lo visto en la 8.1). `conftest.py` pone
  `STARUML_MCP_API=0` en las demás para no hablarle al StarUML de quien corre la suite.

## 3m. Lo que el MCP dejaba pasar en el CU-02 (2026-12-14)

Comparando el modelo que dejó el MCP (7 dic) con el que el dueño corrigió a mano, el MCP aceptaba sin decir nada:

- Pantallas que el actor usa sin que el control las haya abierto (mensajes 8, 17 y 31 del flujo básico). Revisión
  `pantallas` de `mdj_secuencia_revisar` (`coherencia._pantallas`): sigue por actor la pantalla a la vista. La de
  entrada pide una nota arriba del primer mensaje (en un alterno, vale la del paso del básico donde empieza); luego
  cuenta la que muestra el control (`_muestra`: llamada a una boundary de alguien que no es actor) y la del paso.
  Marca el mensaje a otra pantalla y la vuelta de un loop que termina en otra. `_duenos` dice qué actor ve cada
  boundary (los que le hablan, a los que ella les habla y los que el modelo asocia con su tipo): la interfaz de un
  sistema externo no cambia lo que ve el actor; sin nada de eso, la ve el actor del paso en curso.
- `opt` en el flujo básico y `alt`/`else` en los alternos: `reglas_oose` marca cualquier fragmento que no sea `loop`
  en una secuencia de análisis (`fragmentos_combinados`); en diseño se permiten.
- Alternos que repetían el básico desde el paso 1 (dos con los pasos 1 a 7, uno con los mensajes 1 a 24) y uno que
  se saltaba `validarSeleccion`: revisión `alternos` (`_alterno`), contra el básico del mismo paquete
  (`_Flujos.basico_de`; `tipo_de_flujo` los reconoce por el nombre: FB/básico, FA/alterno).
- Flechas en los dos sentidos entre el control y las pantallas: las provocaba el propio aviso de navegación contraria
  de `mdj_secuencia_revisar` en cada `mostrarX`. Ya no se pide del control a una boundary ni de una pantalla al actor
  que la usa, y `reglas_oose` avisa de una asociación con boundary o control con flecha en los dos extremos.
- Un paquete repetido (StarUML: UML002): `revisar_modelo` (en `validar`, clave `modelo`) marca dos elementos del
  mismo tipo con el mismo nombre en un contenedor (`ownedElements`, `attributes`, `literals`; no las relaciones ni
  los roles de una colaboración).
- La carpeta del caso de uso que faltaba en Diseño: aviso de `_carpetas_de_diseno`.
- Operaciones que se veían sin parámetros: `vista_nueva` copiaba `showOperationSignature: false` de la plantilla. Ya
  no lo copia si alguna operación recibe datos, y `_firmas_ocultas` avisa de las vistas así.
- Falsos positivos que tapaban lo anterior: las clases de una carpeta de diseño (`en_diseno`) ya no siguen las reglas
  de clases de robustez (las ventanas `...Frame` con ícono de boundary llevan métodos) y quien empieza la
  interacción no necesita activación.
- `mdj_secuencia_generar` devuelve `flujo`, con las mismas revisiones de flujo.
- Con el modelo final como `STARUML_MCP_MODELO_REAL` salieron cuatro fallas que ya estaban antes
  (`tests/test_fase_de_diseno.py`):
  - El Java de la capa de presentación usaba Swing y AWT sin importarlos: `_IMPORTS_JAVA` los trae, salvo si una clase
    del modelo se llama igual (`del_modelo`).
  - El Java de un Singleton cambiaba su `getInstance()` de clase por el get de su campo `instance` (sin `static` y con
    el tipo de la clase, no el de su interfaz) y le agregaba `setInstance`. La extracción guarda `estatico` y el
    generador de Java lo usa: un campo de clase no lleva get/set.
  - `generar_secuencia` exigía una colaboración: StarUML guarda la interacción de un diagrama creado en un subsistema
    directo en él, con los roles entre sus atributos. Ahora el contexto puede ser cualquier clasificador y solo se
    reusan como rol los atributos que ya representa una lifeline.
  - `_regenerar` (`tests/test_correcciones_robustez.py`) buscaba el control por nombre y el modelo tiene dos (el de
    análisis y el de diseño): ahora toma el que está dibujado.
- Pendiente: comparar el diagrama de componentes con los proyectos reales (módulos de Maven y sus dependencias).
- Lo cubren `tests/test_flujos.py`, `tests/test_revision_modelo.py` y `tests/test_fase_de_diseno.py` (fallan sin
  estos cambios);
  `test_modelo_de_ejemplo_sin_problemas_y_no_escribe` ya no espera el aviso de navegación del control a la pantalla.

## 3n. Pruebas de todo el MCP (2026-12-14)

- Escenario nuevo (rentar películas: dos actores, un loop, cuatro alternos y carpetas de Análisis y Diseño) por las
  herramientas: sin falsos positivos y las seis reglas del curso se marcan (opt en el básico, alt/else en un alterno,
  alterno desde el paso 1, pantalla sin abrir, paquete repetido, carpeta del caso de uso que falta en Diseño).
- Las carpetas de análisis y de diseño de un caso de uso se llaman igual, y `dentro_de`/`paquete` por nombre daban
  "es ambiguo" con solo ids y un `Tipo:Nombre` que no sirve (los dos son UMLPackage). `Doc.find` y `Doc.diagram`
  aceptan la ruta con sus carpetas (`Diseño/CU-01`, también con espacios alrededor de `/`; `_por_ruta`, solo si el
  nombre tal cual no existe) y el error de ambiguo dice dónde está cada uno y propone la ruta (`opciones`, `ruta_corta`).
- Un alterno que empieza con un paso que no está en el básico (el usuario cancela) en una pantalla que el básico abre
  pedía "si es la pantalla de entrada, pon una nota... si no, falta el mensaje del control": ahora dice qué mensaje del
  básico la abre y pide la nota del paso de donde sale.
- `tipo_de_flujo` normaliza a NFC: "básico" con el acento aparte (macOS) no se reconocía como flujo básico.
- Lo cubre `tests/test_rutas_y_alternos.py` (fallan sin estos cambios).
- Prueba con StarUML real en la Mac del dueño (14 dic, con su CU-02 como modelo real: 551 pasan) y reconstrucción
  del CU-02 solo con el MCP. Lo que impedía armar un modelo desde cero:
  - `mdj_proyecto_crear` (nuevo): proyecto como File > New, con el perfil estándar (`staruml_mcp/proyecto.py`: los 36
    estereotipos, metaclases y extensiones de `UMLStandardProfile.mfj` de StarUML 7/8, ids nuevos en cada proyecto,
    diagramas de perfil sin vistas). `Doc.stereotype_id` agrega el perfil si falta y se pide boundary/control/entity
    (antes: "No hay estereotipo boundary en el perfil").
  - `mdj_operaciones` (nuevo) y miembros escritos como en UML (`leer_miembro`): `-idUnidad: Long`,
    `+getInstance(): EquipoBO {static}`. Antes "idLibro: Long" quedaba como nombre con tipo vacío. Un tipo que es una
    sola clase/interfaz/enumeración del modelo queda como referencia (`tipo_de_texto`).
  - `mdj_fragmento` (nuevo): `mdj_dibujar` creaba el Combined Fragment con `seq` y no había forma de cambiarlo.
- Secuencias de diseño: los argumentos de quien empieza la secuencia (nadie lo llamó: le llegan de la vista) no se
  revisan, y la variable de un loop sale de su guarda (`coherencia`, revisión 4).
- `staruml_cli` busca `StarUML*.app` (la 8.1 instalada junto a la 7 queda como "StarUML 2.app").
- Imagen en vivo: StarUML 8.1 la da sin fondo y con los colores de su tema; en el oscuro, sobre blanco solo se veían
  notas y multiplicidades. `reducir_png` la pone sobre el fondo del tema (`tema_oscuro`: `AppleInterfaceStyle`, o
  `STARUML_MCP_TEMA`).
- Tras `loadFromJson` StarUML queda sin archivo; otro proceso del MCP decía "otro archivo (sin guardar)". El recuerdo
  de lo cargado se guarda también en `STARUML_MCP_VIVO_ESTADO` y el error, cuando no hay recuerdo, explica el caso.
- No se quita la marca UNREGISTERED de los PNG de la 7 sin licencia: es la licencia de StarUML.
- Lo cubren `tests/test_desde_cero.py`, y nuevas pruebas en `test_staruml8.py` y `test_vivo.py`.
- Segunda vuelta de la reconstrucción del CU-02 (lo que el MCP no podía dejar igual al original):
  - Nombres que se confundían: el modelo y su diagrama del mismo nombre en `dentro_de`, una clase y su constructor en
    una ruta, `Tipo:Nombre` en diagramas. `set_operaciones` escribe `: void` como lo guarda StarUML.
  - `mdj_diff` empareja por lugar en el árbol (campo, tipo y nombre, orden) dos archivos hechos por separado: los ids
    nunca coinciden (`emparejar`).
  - `generar_secuencia`: liga cada mensaje (no respuesta) a la operación de su destino o de sus superiores con ese
    nombre y número de argumentos (`signature`, `arguments`, `showType: false` en la vista; `ligar_mensaje`). Las
    lifelines de diseño van sin ícono, como las deja StarUML (sin `stereotypeDisplay`, nombre en 47, compartimento de
    40, línea desde 81); las de análisis y los actores con ícono como antes.
  - `fragmentos` en `mdj_secuencia_generar` (`_normalizar_fragmentos`): operandos con su primer mensaje, anidados (el
    modelo queda plano en `interaction.fragments`, como StarUML), espacio para cabecera (50), separador (34) y cierre
    (24); en cada operando se cierra lo abierto en el anterior y vuelve la pila de activaciones de la entrada, así la
    activación de quien llama cruza las ramas y `mdj_secuencia_revisar` no marca replies. El ancho es el de los
    mensajes que encierra más 14 por nivel de anidamiento. `uml.dibujar_fragmento` los dibuja; `mdj_fragmento` acepta
    `operandos` (sin mover mensajes). `notas` reserva un hueco antes o después de un mensaje, arriba de las cabeceras.
  - `mdj_diagrama_crear` de secuencia en un subsistema o clase pone la interacción directo en él (antes creaba una
    colaboración), y en una colaboración agrega otra interacción que comparte sus roles.
  - `mdj_operaciones` con `throws A, B` (`raisedExceptions`); `mdj_vista_opciones` (nueva: suppressAttributes,
    suppressOperations, showOperationSignature, stereotypeDisplay y containerView solo en el dibujo);
    `mdj_asociacion_crear` acepta casos de uso y nombre.
  - Lo cubren `tests/test_secuencias_completas.py`, y nuevas pruebas en `test_desde_cero.py` y `test_robustez.py`.
- Tercera vuelta (la segunda reconstrucción ya deja el modelo y las 11 secuencias iguales al original; lo que quedaba
  era del dibujo):
  - `vista_nueva` copiaba con la plantilla su `containerView`: vistas metidas en un paquete de otro diagrama (las 6 de
    Vistas del CU-02 original traen ese defecto, hecho por este mismo error). Ahora la copia no lo lleva.
  - Alto de cajas sin ícono (`alto_vista`): nombre 25, más 15 si muestra el estereotipo arriba (label con estereotipo
    o interfaz), más sus compartimentos. Antes se usaba la fórmula de íconos y quedaban 25-40 px de más.
  - Fragmentos: si la lifeline de la izquierda solo llama y recibe respuestas dentro, el fragmento empieza a la
    derecha de su activación (+12 por nivel) y se separan las lifelines para que la etiqueta no cruce el borde; antes
    las guardas quedaban sobre la línea de vida o la activación. La guarda queda a 36 px del mensaje (cabecera 56,
    separador 40): se encimaba con la etiqueta.
  - Notas de `notas`: 13 px por renglón y 24 de margen (StarUML 8 dibuja Arial 11 más grande y el texto se salía) y
    se corren a la derecha de las activaciones que taparían.
  - `throws` acepta ruta o `Tipo:Nombre`; un mensaje sin argumentos no guarda `arguments`; `mdj_robustez_generar`
    con `mostrar_operaciones` mide y acomoda con los métodos.
  - Pendiente: `mdj_vista_agregar` no respeta el primer tramo de una línea (90 en el CU-02); los tipos escritos que
    son una clase del modelo quedan como referencia (el original los guarda como texto: a propósito).
- Cuarta vuelta, medidas tomadas del CU-02 real exportado con StarUML 8.1:
  - Fragmento: el compartimento empieza 23 abajo del borde y la guarda va en (left + 20, top + 15); ahora se guarda
    como `guardLabel` del operando. Al primer mensaje de un operando se deja 50 si su etiqueta va arriba (hacia la
    derecha) y 32 si va abajo; la guarda del loop de cu_2_FB se encimaba con la etiqueta del 19.
  - La lifeline de la izquierda que solo llama y recibe respuestas se busca entre origen y destino
    (`_izquierda_que_solo_llama`): en guardarTrabajo el control solo recibe respuestas dentro del alt y no se veía. El
    fragmento empieza en su centro + 10, como en StarUML.
  - Notas: dentro de un fragmento quedan dentro de su borde; las anchas buscan el lugar que cruce menos lineas de vida
    sin tapar activaciones (`_x_nota`).
  - Altos: `rehacer_atributos_vista` usaba la fórmula de íconos (DTO +40); una interfaz con ícono mide 24 + 25.
- CI: los trabajos de macOS se cancelaban a los 15 min sin runner ("not acquired by Runner", cupo de macOS arm64 de
  GitHub), sobre todo porque cada commit de una rama con PR corría dos veces (push y pull_request). Ahora push solo
  corre en main, cada PR una vez, y un commit nuevo cancela la corrida anterior (`concurrency`). macOS corre solo con
  Python 3.12 (3.9 se prueba en Linux y Windows): un solo trabajo de macOS por commit.

## 4. Convenciones y Reglas Inquebrantables

1. **Reglas de Git:**
   - Mensajes de commit claros, concisos y sin mencionar herramientas externas no relacionadas.
   - **Claude no figura como autor ni coautor:** nada de líneas `Co-Authored-By` ni `Claude-Session` en los commits; el autor es el dueño del repositorio.
   - Mantener `pruebas/`, `respaldos/` y `salidas/` fuera del control de versiones. `tests/` sí se versiona, solo con modelos sintéticos y genéricos; no hay CI (decisión del dueño, 2026-10-11).
   - Todo cambio de comportamiento lleva su prueba en `tests/` y la suite completa debe pasar antes del PR.
   - Los cambios entran por pull request a `main`; si cambia una herramienta, se actualiza su fila del README.
2. **Seguridad en `.mdj`:**
   - Antes de escribir en un `.mdj`, verificar que StarUML no esté corriendo con ese archivo abierto para evitar que sobreescriba cambios (usar `forzar: true` solo si se sabe seguro).
   - Siempre respaldar antes de guardar (`doc.save(backup=True)`).
   - Indentación por tabuladores y `ensure_ascii=False` para mantener paridad byte a byte con StarUML.
3. **Reglas de Robustez OOSE (Jacobson):**
   - Exactamente **1 clase control** por caso de uso.
   - Actores solo interactúan con Boundary.
   - Boundary solo interactúa con Actores y Control (nunca boundary con boundary ni boundary con entity).
   - Control interactúa con Boundary y Entity.
   - Entity solo interactúa con Entity si existe asociación explícita.
   - Boundary y Control **sin atributos ni métodos** en fase de análisis (la regla de métodos aplica a las clases de robustez y actores; las de diseño sí llevan métodos). Con `metodos` se admiten los del control (`control_getset`, entity solo get/set) o los del control y las entity (`control_entidad`).

---

## 5. Comandos de Verificación Local

Antes de proponer un cambio:

```bash
# 1. Errores de sintaxis, nombres sin definir e imports sin usar
ruff check --select F,E9 .

# 2. Suite completa (protocolo, integridad, edición, código, render, plataforma, robustez y secuencias).
#    Con StarUML instalado, tests/test_staruml_real.py además exporta con el CLI verdadero.
#    Para las pruebas del modelo real: STARUML_MCP_MODELO_REAL=/ruta/a/una/copia.mdj
python3 -m pytest tests -q

# 3. Que el servidor arranque y publique sus herramientas
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"x","version":"1"}}}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | python3 server.py
```
