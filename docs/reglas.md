# Reglas y Convenciones de Modelado StarUML (.mdj)

Convenciones y estándares de buenas prácticas de análisis, diseño y arquitectura para proyectos StarUML (`.mdj`). El servidor MCP las aplica automáticamente para garantizar la integridad referencial, consistencia visual y cumplimiento de patrones de ingeniería de software (UML y OOSE).

## Archivo

- El `.mdj` es JSON. Se lee y se guarda con Python, siempre así:
  `json.dump(d, f, ensure_ascii=False, indent='\t')`. Con eso el archivo queda igual
  que como lo guarda StarUML.
- Antes de escribir se hace un respaldo (carpeta `respaldos/` del MCP, o la que diga
  `STARUML_MCP_BACKUP_DIR`) y se compara byte por byte con el original.
- Antes de escribir se valida el modelo en memoria: si el cambio dejaría ids duplicados,
  referencias colgantes, `_parent` incoherentes o números NaN/infinito, no se escribe nada.
- **Si la aplicación de StarUML está abierta (o no se puede comprobar), no se escribe.** Si tiene cargada una
  versión vieja y alguien guarda desde ahí, pisa los cambios. Se pide cerrarla (sin
  guardar) o se usa `forzar` solo si se sabe que no tiene ese archivo abierto.
- Para probar un cambio sin tocar el original, las herramientas de edición aceptan
  `salida` (otro archivo).
- Borrar una vista no borra el elemento: quedan relaciones fantasma. `mdj_borrar`
  quita el elemento, lo que contiene, sus relaciones y todas sus vistas.
- IDs con el formato de StarUML: 4 bytes cero + 6 bytes de timestamp en ms + 4
  aleatorios, en base64 (20 caracteres).
- Estereotipos de robustez como referencia (`$ref`) al estereotipo del perfil
  (`boundary`, `control`, `entity`). Si van como texto, StarUML dibuja una caja tachada.
- El diagrama que abre al cargar es el que tiene `defaultDiagram: true`.
- Dos elementos del mismo tipo con el mismo nombre en un contenedor (dos paquetes `objetosNegocio` en la
  misma carpeta, un atributo repetido) son un error en StarUML (UML002, el nombre ya está definido).
  `mdj_validar` los marca en `modelo.problemas`; las relaciones con el mismo nombre (varias dependencias
  "utiliza") no cuentan. Las herramientas de creación no los duplican; quedan si se pega o se edita el archivo.
- Si el modelo separa las fases (una carpeta de análisis y una de diseño hermanas: `Analisis`, `Análisis` o
  `Modelo de análisis`, y `Diseño`, `Design` o `Modelo de diseño`), cada carpeta de análisis con diagramas
  (la de un caso de uso) lleva una carpeta con el mismo nombre, con diagramas, dentro de la de diseño (puede
  ir dentro de otra carpeta suya). `mdj_validar` avisa si falta o está vacía.
- Una vista que muestra las operaciones con `showOperationSignature: false` las enseña sin lo que reciben
  (`buscar()` en lugar de `buscar(estado, nombre)`). `mdj_validar` lo avisa si alguna operación recibe datos,
  y `mdj_vista_agregar` copia el estilo de otra vista sin esconder esa firma.

## Diagramas de clases

- StarUML recalcula el primer y el último punto de cada línea: quedan donde la recta
  del centro de la caja hacia el punto vecino cruza el borde. Para que un tramo salga
  recto, el punto vecino tiene que alinearse con el centro de la caja.
  `mdj_linea_ruta` calcula esos extremos igual que StarUML.
- Si una línea tiene puntos puestos a mano por el equipo, no se recalculan: se mueven
  solo sus etiquetas (`mdj_linea_etiqueta`, con `alpha` y `distance`).
- Nada de espaciados idénticos ni alineaciones perfectas repetidas: se ve hecho por
  máquina. Variar un poco posiciones y separaciones.
- Notas: cada renglón de Arial 11 ocupa 11 px. `mdj_nota` calcula el alto solo. Note y Note Link (de la nota a lo que
  comenta) son de la paleta común: `mdj_dibujar` los pone en cualquier tipo de diagrama.
- Revisar siempre con `svg_revisar` después de exportar: líneas que cruzan notas o
  cajas, líneas sobre etiquetas, etiquetas encimadas y texto que se sale de las notas.
- StarUML 7 y 8 exportan con el mismo CLI, pero el SVG cambia y `svg_revisar` lee los dos:
  - La 7 pone el desfase del dibujo en el `transform` de cada texto; la 8 escribe las
    coordenadas ya corridas. El desfase de la 8 sale de emparejar sus rectángulos con las
    vistas del modelo o, sin cajas, del borde del dibujo (10 px de margen).
  - La 8 usa la línea base `alphabetic` (el centro del texto queda 0.275 em arriba de `y`),
    gira con `rotate(...)`, dibuja cajas y activaciones con `<path>` y pone sombras
    transparentes, que no cuentan.
  - La 8 dibuja el nombre de un flujo de datos al centro de su línea y el de un mensaje de
    comunicación junto a su flecha, con un fondo opaco encima: la línea que su propia
    etiqueta tapa no es una línea sobre un texto.
  - La marca `UNREGISTERED` de StarUML sin licencia no se revisa.
  - La 8 exporta con el tema del sistema (en modo oscuro, cajas oscuras) y en un `.mdj`
    que ella guarda los colores son variables (`$gray5`) y la raíz lleva
    `documentVersion: 8`; el MCP lo lee, lo valida y lo edita igual.
  - Cada exportación por CLI (7 u 8) aparece en los archivos recientes de StarUML.

## Robustez (OOSE)

- Un solo control por caso de uso.
- actor -> boundary; boundary <-> control; control -> entity; entity -> entity solo si
  existe la asociación; boundary -> actor externo (p. ej. un servicio de correo).
- Los mensajes entre boundary y control van en los dos sentidos, pero la asociación lleva una sola flecha, en
  el sentido en que se navega (actor -> boundary -> control -> entity): que el control abra una pantalla
  (`mostrarX`) o le regrese datos no necesita la flecha de regreso, y `mdj_secuencia_revisar` no la pide.
  `mdj_validar` avisa de una asociación con boundary o control que tenga flecha en los dos extremos.
- Control -> actor no es válido: se pone una boundary en medio.
- Una boundary no habla con otra boundary ni con una entity.
- Boundary y control sin atributos. Por omisión, en análisis ninguna clase lleva métodos: `mdj_validar`
  lo revisa en las clases con estereotipo de robustez (boundary, control, entity) y en los actores; las
  clases de diseño, sin esos estereotipos, sí llevan métodos. Si el equipo pone métodos en el análisis,
  `metodos` dice cuáles se admiten (en las boundary y los actores, ninguno):
  - `"control_getset"`: el control puede tener métodos y cada entity solo `getX`/`setX`/`isX` de sus
    propios atributos.
  - `"control_entidad"`: el control y las entity pueden tener métodos, sin exigir que sean get/set; por
    ejemplo, los de persistencia que el control le pide a cada entity (`guardarX`, `consultarX`,
    `actualizarX`). Que los mensajes a cada entity sean operaciones suyas lo revisa
    `mdj_secuencia_revisar` con `metodos: "todos"`, que también avisa de las operaciones que ningún
    mensaje usa.
- Las reglas de clases (métodos, atributos, un control por paquete, asociaciones) son del análisis: las clases
  dentro de una carpeta de diseño no las siguen aunque lleven el ícono de boundary, control o entity (p. ej.
  las ventanas `...Frame` de la capa de presentación sí llevan métodos).
- Una sola notación (la de íconos) en todo el proyecto. `mdj_validar` avisa de las vistas de
  robustez que no la usan, de los estereotipos guardados como texto y de las cajas encimadas.
- Cada caso de uso se analiza en un paquete con su mismo nombre (sin importar acentos ni mayúsculas).
  Si el modelo sigue esa convención, `mdj_validar` avisa cuando el paquete no tiene control o
  boundaries, cuando un actor del caso de uso no tiene boundary en el paquete, cuando una boundary
  atiende a un actor que no participa en el caso de uso (la herencia entre actores cuenta) y qué
  casos de uso aún no tienen paquete.
- Disposición del diagrama de análisis (`mdj_robustez_generar` la hace sola): actor a la izquierda,
  las pantallas (boundary) en columna con su nota debajo, el control a su derecha y a la
  derecha el modelo de dominio, por capas según la navegabilidad y con cada fila ordenada para que
  sus líneas se crucen lo menos posible. Actor → pantalla y pantalla →
  control son rectas con flecha; entre entidades, flecha de navegación, multiplicidad y rol en cada
  asociación. Las líneas control → entidad no se dibujan (con `lineas_control` sí).
- La dirección de cada asociación decide quién va arriba: escribirla en el sentido de la navegación
  (Cliente → Pedido, no Pedido → Cliente) evita ciclos que mandan una entidad al fondo con líneas largas.
- No usar `mdj_diagrama_generar` con Boundary, Control o Entity: sus íconos se estiran si se les da
  tamaño, no muestran los atributos y la paleta de clases no trae actor (la herramienta lo rechaza).

## Diagramas de secuencia

- Cada mensaje: `UMLMessage` + `UMLSeqMessageView` con 3 `EdgeLabelView` (nombre
  visible; estereotipo y propiedades ocultos) y 1 `UMLActivationView`. head = linePart
  del destino, tail = linePart del origen, points `"xo:y;xt:y"`.
- Sin `messageSort` es llamada síncrona; `"reply"` es respuesta. Sin replies de una
  boundary al actor. Toda consulta a una entity lleva su reply.
- StarUML numera por el orden del arreglo `messages`. Hacia la izquierda la etiqueta
  queda abajo de la línea; hacia la derecha, arriba.
- Espaciado entre mensajes: 29 a 36 px; 50 a 56 px cuando un mensaje a la izquierda va
  seguido de uno a la derecha (si no, se enciman); 22 a 34 px extra entre flujos.
- Activaciones con pila de llamadas: una lifeline sigue activa mientras atiende (manda
  mensajes o recibe replies). Así cada mensaje sale de una caja.
- Separación entre lifelines: al menos lo que mide la etiqueta más larga que viaja entre
  ellas, más un margen. Si una etiqueta cae sobre una activación abierta, se baja el
  mensaje. Una llamada hacia la derecha justo después de un auto-mensaje de quien llama
  deja además el ancho de la activación anidada (bajarla no la libra: esa activación
  termina justo antes de ella).
- Auto-mensaje (`de` igual a `a`): lazo de 30 × 15 px a la derecha de la activación que
  llama, activación anidada 7 px a la derecha y texto a la derecha del lazo. Se permite en
  control y entity (procesamiento interno); en una boundary es aviso (la lógica va en el
  control) y en un actor es error.
- Lifelines: height = fin - 40; linePart top = 106 y height = h - 66. El marco se ajusta
  al contenido.
- Una lifeline sin nombre con rol tipado se ve como ": Tipo".
- Si el diagrama de secuencia se crea en un paquete, StarUML pone la interacción en una colaboración y
  los roles de las lifelines son sus atributos. Si se crea en un clasificador (un subsistema, una
  clase), la interacción va directo en él y los roles son atributos del clasificador.
  `mdj_secuencia_generar` rehace las dos; en un clasificador solo reusa como rol un atributo que ya
  representa una lifeline (los demás son atributos suyos).
- Una secuencia de análisis es un solo camino: el flujo básico es el camino feliz y cada flujo alterno va en su
  propio diagrama. Solo se usa `loop`; `alt`, `opt`, `break`, `par`... reparten caminos en un diagrama y
  `mdj_validar` los marca como problema (en una secuencia de diseño sí se usan). Lo que depende de una condición
  se explica con una nota.
- El actor solo le habla a la pantalla que está a la vista:
  - La de entrada se explica con una nota al inicio que diga desde dónde se abre (p. ej. desde el menú
    principal); en un alterno es la del paso del flujo básico donde empieza.
  - Las demás las abre el control (`mostrarX`, o un mensaje de creación) antes de que el actor las use; para
    volver a una pantalla anterior, el control la vuelve a mostrar.
  - En un `loop`, cada vuelta termina con la pantalla donde empieza la siguiente.
  - La interfaz de un sistema externo (una boundary que el modelo asocia con otro actor) no cambia lo que ve
    el actor.
- Cada flujo alterno empieza en el paso del flujo básico donde se desvía, con una nota que diga de qué paso
  sale: no repite los pasos de antes. Hasta el desvío sigue los mismos mensajes que el básico, sin saltarse
  ninguno. El básico de un alterno es el del mismo paquete; se reconocen por el nombre del diagrama o de su
  interacción (`FB`, "básico", "happy path"; `FA1`, "alterno").
- `mdj_secuencia_revisar` revisa las pantallas y los alternos, y `mdj_secuencia_generar` trae esa misma revisión
  en `flujo`.
- Quien empieza la interacción (el actor en análisis; en diseño, p. ej., la interfaz del subsistema o una
  fachada) llama sin activación mientras nadie le haya hecho una llamada: `mdj_validar` no lo cuenta entre las
  llamadas que salen de una lifeline sin activación.
- Las reglas de OOSE de los mensajes (actor → boundary → control → entity) son del análisis:
  `mdj_validar` las aplica solo a las secuencias cuyas lifelines son actores o clases de
  robustez. Una de diseño (interfaz del subsistema, fachada, objetos de negocio) no las sigue;
  la estructura de sus vistas sí se revisa. Lo mismo la notación de iconos: en un diagrama de
  clases de diseño el control puede ir en etiqueta junto a las demás clases.
- Con `mdj_dibujar`, `mdj_vista_agregar` y `mdj_diagrama_generar` los mensajes llegan a la
  línea punteada de la lifeline de destino (si llegan a la caja, StarUML corta la flecha en
  su borde y no dibuja la activación). La lifeline que crea un mensaje de creación empieza
  a la altura de ese mensaje.
- `mdj_diagrama_generar` con `disposicion='secuencia'`: las lifelines nuevas van a la
  derecha de las que ya tenga el diagrama, separadas según el nombre más largo (con su
  número) de los mensajes entre ellas; los mensajes nuevos van debajo del último que ya
  haya y las lifelines anteriores se alargan hasta ellos. Una restricción de tiempo sobre
  un mensaje va junto a su origen, del lado contrario a su nombre.
- `mdj_secuencia_revisar` cruza las secuencias con el modelo de clases: cada lifeline con un tipo
  que exista; cada mensaje entre tipos distintos con una asociación, herencia, dependencia o
  realización (aviso si la asociación solo navega al revés o no navega, salvo del control a una boundary y de una
  pantalla al actor que la usa); los mensajes al control con
  el nombre y los parámetros de una de sus operaciones (los `mostrarX` a una boundary no se exigen;
  si el control no tiene operaciones, solo da un aviso) y avisa de las operaciones del control que
  ningún mensaje usa (no los constructores ni los métodos de clase, como el `getInstance` de un
  Singleton); argumentos que no salen de ningún lado (aviso; un argumento que es un tipo, como
  `buscarCuenta(Long)`, muestra la firma y no se revisa); cada reply de regreso a quien
  llamó mientras esa llamada sigue abierta (cuando quien llamó manda otro mensaje, sus llamadas
  anteriores ya regresaron; en un fragmento `alt` o `par`, una reply en otra rama no cuenta como
  repetida). Con un diagrama de clases, también marca los tipos que no están dibujados en él y avisa
  de sus clases que no salen en ninguna secuencia. Lo que ya revisa `mdj_validar` no se repite.

## Diagramas de estados y de actividades

- `mdj_comportamiento` lee la máquina de estados o la actividad a la que pertenece el
  diagrama. `mdj_validar` revisa:
  - Estados: un solo estado inicial por región (la principal debe tenerlo), el inicial con
    una sola salida y sin entradas, finales sin salidas, estados inalcanzables desde el
    inicial o sin salida (las transiciones del estado compuesto cuentan para sus
    subestados), decisiones con al menos dos salidas y guardas, y transiciones ambiguas
    (mismo disparador y misma guarda desde un estado).
  - Actividades: un nodo inicial, finales sin salidas, decisiones con guardas distintas,
    fusión/bifurcación/unión con sus entradas y salidas, acciones con varias entradas
    (unión implícita: usa un nodo de fusión) o varias salidas (usa decisión o
    bifurcación), nodos inalcanzables y acciones que no llevan a un final.
  - Cajas encimadas (un subestado dentro de su estado compuesto no cuenta).
- Una actividad anidada (p. ej. la actividad *do* de un estado) se valida por separado.

## Cualquier diagrama: componentes, despliegue y los demás

- Los 28 tipos de diagrama de StarUML y los símbolos de sus paletas están en
  `docs/catalogo.md` (y en `mdj_catalogo`). Un símbolo se dibuja con `mdj_dibujar` por
  su nombre en la paleta (`Node`, `Artifact`, `Deployment`...), y el archivo queda como
  si se hubiera dibujado en StarUML: se copia lo que StarUML crea para ese símbolo.
- Cada diagrama vive donde StarUML lo pone: estados dentro de su máquina de estados
  (los estados en su región), actividades dentro de su actividad, secuencia,
  comunicación y tiempos dentro de colaboración > interacción, bloque interno de SysML
  dentro de un bloque. `mdj_diagrama_crear` crea esos contenedores.
- Anidar es contener también en el modelo: un artefacto dibujado dentro de un nodo es
  del nodo, un subestado está en la región de su estado compuesto, una acción dentro de
  una partición está en la partición. `mdj_diagrama_generar` lo hace con `dentro`.
- `sobre` es para lo que va pegado a otra vista (puertos, pines, nodos de expansión,
  eventos de borde, invariantes de estado, auto-mensajes y auto-transiciones, lo de un
  diagrama de tiempos, restricciones de tiempo); la columna Notas de `docs/catalogo.md` dice
  sobre qué va cada símbolo. Las regiones de un estado se hacen con `Orthogonal State` y
  las particiones con `Swimlane (...)`, con lo de adentro en `dentro`.
- `mdj_elemento_crear` y `mdj_relacion_crear` guardan cada cosa donde la guarda StarUML:
  columnas en `columns`, atributos en `attributes`, literales en `literals`, estados en su
  región (`vertices`), lifelines y mensajes en la interacción (`participants`, `messages`),
  transiciones en la región (`transitions`) y flujos en la actividad (`edges`). Si un tipo
  cabe en varios campos igual de válidos (`entryActivities`, `doActivities` o
  `exitActivities` de un estado; `parts`, `values`... de un bloque SysML), se pide `campo`.
  Los diagramas se crean con `mdj_diagrama_crear`, que crea también su interacción, máquina
  de estados o actividad: `mdj_elemento_crear` no crea diagramas, el proyecto ni extremos
  de relación, y `mdj_dibujar` no dibuja en un diagrama que no está donde StarUML lo pondría.
- `mdj_vista_agregar` dibuja un elemento que ya existe con el símbolo que le corresponde
  (estado simple o compuesto, transición o auto-transición, mensaje según su `messageSort`,
  parte o propiedad de restricción...). Una relación se dibuja entre las vistas de sus
  extremos: `desde` y `hasta` se pueden omitir y, si se dan, deben ser esas vistas.
- El nombre de un símbolo va donde StarUML lo muestra: el rango `{min..max}` de las
  restricciones de tiempo y duración, la condición del invariante, el texto de la anotación
  BPMN, la descripción de la relación C4, la interacción de un uso de interacción. Si
  StarUML no lo muestra (nodos inicial y final, decisiones, pseudoestados, marcos...), se
  avisa: `avisos` en `mdj_dibujar` y `nombres_no_visibles` en `mdj_diagrama_generar`.
- `mdj_diagrama_generar` rutea las líneas de primer nivel para que eviten las cajas y lista
  en `lineas_que_cruzan_cajas` las que aun así cruzan alguna: no promete un diagrama sin
  cruces. A los íconos con el nombre abajo (eventos y compuertas BPMN, objetos de datos...)
  les reserva el ancho de su nombre, y las líneas que les llegan desde abajo entran por un
  costado. En los íconos que llevan el nombre dentro de su caja (actor, artefacto, bola de
  una interfaz) la caja es tan ancha como el nombre: las líneas que les llegan por arriba
  entran sobre el dibujo, no en el resto de la caja. Un elemento `dentro` o `sobre` de sí
  mismo, o un ciclo de contención, es un error. Las relaciones pueden ir en cualquier orden:
  la que usa a otra como extremo (un mensaje de comunicación sobre su conector) se dibuja
  después de ella.
- Despliegue: los nodos y entornos de ejecución se anidan (servidor > contenedor), los
  artefactos van en el nodo donde se despliegan o se unen con `Deployment`, y los nodos
  se comunican con `Communication Path`, con el protocolo como nombre.
- Componentes: las interfaces provistas son `Interface Realization` del componente a la
  interfaz y las requeridas `Dependency`; los puertos van sobre el componente (`sobre`).
- Lo de adentro de un contenedor que encapsula (componente, clase o bloque con partes,
  actividad estructurada, región de expansión) se comunica hacia afuera por el
  contenedor o por un puerto o pin suyo, no con una línea directa que atraviese el
  borde. `mdj_diagrama_generar` y `mdj_validar` lo avisan. En los demás contenedores
  (sujeto de casos de uso, carril, pool, paquete, estado compuesto, nodo, marco) cruzar
  el borde es lo normal.
- Carriles (swimlanes, pools, lanes): contiguos y del mismo largo, con el flujo en un
  solo sentido (hacia abajo en verticales, hacia la derecha en horizontales). Lo que
  pertenece a un carril va `dentro` de él, también los nodos de objeto y almacenes.
- `mdj_validar` revisa el metamodelo de StarUML en todos los diagramas: tipos que
  StarUML no conoce, elementos en campos que no existen, vistas que el diagrama no
  admite y líneas sin extremos válidos. Las anotaciones (nota, enlace de nota, texto,
  cuadro de texto, rectángulo, elipse, hipervínculo, imagen y línea libre) valen en
  cualquier diagrama.

## Exportar y revisar
 
- `staruml_exportar` usa el CLI (`StarUML image ... -f svg -s selector`) con límite de
  tiempo. Diagramas con el mismo nombre se sobrescriben entre sí al exportar todos; al
  exportar uno solo (por nombre o id) se resuelve la ambigüedad automáticamente.
- `svg_recortar` usa Chrome headless con un perfil propio y lo cierra al terminar;
  funciona con rutas con espacios.
- `staruml_ver_visual` genera una imagen PNG optimizada (1600 px máx.) y la devuelve
  directamente en el protocolo para inspección visual.

## Inspección y sincronización con código

- `staruml_comparar_codigo`: escanea código fuente (Java, Python, TypeScript/JavaScript,
  C#, Kotlin, Go) y
  compara contra las clases o secuencias del diagrama:
  - En clases: compara nombres, atributos, tipos de datos normalizados, métodos y
    asociaciones reflejadas como campos o colecciones (`List<T>`).
  - Firma de cada método que está en el código: cuántos parámetros tiene, cómo se llama y
    de qué tipo es cada uno (por posición, también genéricos: `List<X>`, `Map<Long, X>`) y
    qué regresa. Lo que cambia va en `discrepancias_firma` (firma del diagrama, firma del
    código y cada diferencia) y cuenta la mitad en `porcentaje_sincronizacion`. Un método
    sin retorno en el diagrama es `void`. No se compara lo que el código no dice: un
    parámetro sin tipo en Python o JavaScript, el retorno sin anotación, un parámetro del
    diagrama sin nombre o los de Go sin nombre.
  - Sobrecargas: las del diagrama se emparejan con las del código que se llaman igual, de
    la más parecida a la menos. La que no tiene pareja falta (o sobra) y se nombra con su
    firma.
  - Constructores: una operación que se llama como su clase (o `__init__`, o con el
    estereotipo «create») es constructor y se busca entre los del código, también privados
    (el de un Singleton): Java y C# (con `: this(...)`), `constructor` de TypeScript,
    `__init__` de Python, el primario y los secundarios de Kotlin y `NewX` de Go. Una clase
    sin constructor escrito tiene el implícito sin parámetros. Los constructores del código
    que el diagrama no muestra no sobran.
  - Kotlin: las propiedades `val`/`var` del constructor primario cuentan como atributos;
    `companion object` e `init` no. Go: los campos embebidos cuentan como herencia, los
    métodos con receptor se asignan a su tipo y `type X int` con constantes `iota` es una
    enumeración. Los archivos `_test.go` no se escanean.
  - En secuencias: verifica que las clases receptoras tengan implementado el método
    invocado y calcula el porcentaje de cobertura.
- `staruml_diagrama_a_codigo`: genera esqueletos limpios y tipados (Java, Python,
  TypeScript, C#) respetando el estándar del lenguaje: getters y setters en Java,
  dataclasses en Python, propiedades automáticas en PascalCase y `namespace` en C#.
  Los constructores del diagrama salen como constructores con su visibilidad (no como
  métodos); sin ninguno, Java lleva uno vacío.
  - Java: los atributos y las operaciones de clase (`isStatic`) salen con `static`. Un atributo de
    clase (la instancia de un Singleton) no lleva get/set: su `getInstance()` es la operación del
    diagrama, de clase y con el tipo que diga (la interfaz del BO, no la clase). Un método de
    clase de una interfaz lleva cuerpo y las clases que la implementan no lo repiten.
  - Java: se importan los tipos que usa el código fuera de `java.lang` y `java.util`: de
    `java.math` y `java.time`, y de Swing y AWT (`JFrame`, `JPanel`, `AbstractButton`,
    `CardLayout`, `ActionEvent`...). No se importa uno que se llama como una clase del modelo.
- `staruml_programa_a_diagrama`: dibuja el diagrama de clases de un programa ya hecho.
  - Modelo: un paquete del programa con sus paquetes (anidados como en Java), clases,
    interfaces, enumeraciones y records; atributos y métodos con visibilidad, `static` y
    `abstract`; tipos del programa como referencias y los demás como se escribieron.
  - Relaciones: `extends` es generalización, `implements` es realización de interfaz y cada
    campo de instancia cuyo tipo es otra clase del programa es una asociación con el campo
    como rol (colecciones y `Map` con `0..*`, un solo objeto con `1`). Si dos clases se
    referencian una a otra con un campo cada una, queda una sola asociación navegable en
    ambos sentidos. Las constantes `static` quedan como atributos. Con `dependencias`, los
    tipos de parámetros y retornos que no estén ya relacionados dan dependencias.
  - Acomodo: la clase base arriba de sus derivadas y el dueño del campo arriba de la clase
    referida (mientras no alargue el diagrama de más); filas de hasta 7 cajas, ordenadas para
    que las líneas se crucen lo menos posible; cada línea que salta filas pasa por un hueco
    reservado y corre por el canal libre entre filas, así que ninguna cruza una caja. El
    resultado reporta `lineas_que_cruzan_cajas` (vacío). El mismo programa da siempre el mismo
    diagrama.
  - Líneas y etiquetas: varias asociaciones entre las mismas dos clases (campos del mismo tipo)
    van en paralelo, cada una con su puerto y su carril. La multiplicidad va a la derecha de la
    línea y el rol a la izquierda, junto a la caja, en el primer lugar que no toque otra
    etiqueta, una línea ni una caja; cada puerto deja el ancho de sus etiquetas y una caja con
    muchas líneas de un lado se ensancha (hasta 900 px) para que quepan.
  - Un diagrama para todo el programa o uno por paquete; sin indicarlo, por paquete cuando hay más de
    60 clases en varios paquetes. En cada diagrama por paquete, las clases de otros paquetes que se
    relacionan con las suyas aparecen compactas (solo nombre y "(from paquete)") con esas relaciones.
  - El diagrama coincide al 100 % con el programa en `staruml_comparar_codigo`.
- `staruml_codigo_a_diagrama`: extrae clases desde código existente y las incorpora al
  paquete del `.mdj` con su correspondiente vista.

