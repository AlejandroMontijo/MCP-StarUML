# Cambios

Los cambios importantes de cada versión. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y las versiones, [versionado semántico](https://semver.org/lang/es/). La versión que corre está en `VERSION`
(`staruml_mcp/servidor.py`) y la reporta `staruml_estado`.

## [Sin publicar]

### Agregado

- `mdj_secuencia_revisar` revisa las pantallas a la vista (el actor solo le habla a la pantalla que abrió el control)
  y que cada flujo alterno empiece en el paso donde se desvía del básico, sin repetir los pasos de antes.
- `mdj_validar` marca nombres repetidos en un mismo contenedor (UML002 de StarUML), la carpeta de un caso de uso que
  falta en Diseño, vistas que esconden los parámetros de las operaciones, fragmentos que no son `loop` en una
  secuencia de análisis y asociaciones con boundary o control con flecha en los dos sentidos.
- `mdj_secuencia_generar` devuelve la revisión del flujo (`flujo`).

### Corregido

- El Java de la capa de presentación importa Swing y AWT; el `getInstance()` de un Singleton sale `static` y sin
  get/set de su campo `instance`.
- `mdj_secuencia_generar` rehace secuencias que StarUML guarda dentro de un subsistema o una clase.
- Las clases de una carpeta de diseño ya no siguen las reglas de las clases de robustez.

## [2.3.0] - 2026-12-14

### Agregado

- Modo en vivo con la API local de StarUML 8.1: `staruml_vivo_info`, `staruml_vivo_imagen` y `staruml_vivo_script`.
  Al escribir un `.mdj` que StarUML tiene abierto sin cambios, el MCP lo recarga en StarUML; con `forzar` respalda
  primero lo que StarUML tiene en memoria.
- `staruml_ver_visual` pide la imagen a StarUML abierto cuando puede (`fuente`).
- Compatibilidad con StarUML 8: su CLI, su `.dmg` montado sin instalar y su SVG.
- `staruml_comparar_codigo` compara parámetros, retorno y constructores (`discrepancias_firma`).
- `mdj_secuencia_revisar`: revisa las secuencias contra el modelo de clases.
- `mdj_robustez_generar`: diagrama de análisis (robustez) de un caso de uso.
- Opciones `metodos: "control_getset"` y `metodos: "control_entidad"` para la regla de métodos en análisis.
- `server.py` como punto de entrada y el código ordenado en el paquete `staruml_mcp/`.

### Corregido

- Más de 40 fallas de una auditoría con StarUML real (ids duplicados, archivos que se podían pisar, exportar por id,
  importador de código que solo agrega, entre otras).
- Menos cruces de líneas y etiquetas encimadas en los diagramas de dominio y de programas.
- Las secuencias de diseño ya no se revisan con las reglas de análisis.
- El código de un diagrama toma las relaciones de sus clases por id, no por nombre.

## [2.2.0] - 2026-10-01

### Agregado

- Los 28 tipos de diagrama de StarUML y los símbolos de sus paletas: `mdj_diagrama_crear`, `mdj_dibujar`,
  `mdj_diagrama_generar`, `mdj_elemento_crear`, `mdj_relacion_crear` y `mdj_catalogo`.
- Metamodelo y plantillas de vistas tomados del propio StarUML (`herramientas/`) y el catálogo `docs/catalogo.md`.

## [2.1.0] - 2026-09-29

### Agregado

- `staruml_programa_a_diagrama`: diagrama de clases de un programa ya hecho, uno por paquete si es grande.
- Generador de C#, lectores de Kotlin y Go, auto-mensajes en secuencias y lectura de diagramas de estados y de
  actividades (`mdj_comportamiento`).
- Bitácora por `stderr` (`STARUML_MCP_LOG_LEVEL`).

### Corregido

- La regla "sin métodos en análisis" aplica solo a las clases de robustez.

## [2.0.0] - 2026-09-29

### Agregado

- Suite de pruebas con pytest y CI en macOS, Linux y Windows.
- Guardado transaccional: no se escribe un cambio que deje ids duplicados, referencias colgantes o `_parent`
  incoherente.

### Corregido

- Las 56 fallas del plan de mejora, entre ellas pérdida de datos al guardar y detección de StarUML abierto en los tres
  sistemas.

## [1.0.0] - 2026-09-28

- Primera versión: consulta, validación OOSE, edición segura con respaldos, exportación e inspección visual, y
  comparación con código en Java, Python y TypeScript.

[Sin publicar]: https://github.com/AlejandroMontijo/MCP-StarUML/compare/ac5ee92...main
[2.3.0]: https://github.com/AlejandroMontijo/MCP-StarUML/compare/a91db50...ac5ee92
[2.2.0]: https://github.com/AlejandroMontijo/MCP-StarUML/compare/6fbcf80...a91db50
[2.1.0]: https://github.com/AlejandroMontijo/MCP-StarUML/compare/39a763e...6fbcf80
[2.0.0]: https://github.com/AlejandroMontijo/MCP-StarUML/compare/5b21f6e...39a763e
[1.0.0]: https://github.com/AlejandroMontijo/MCP-StarUML/commit/5b21f6e
