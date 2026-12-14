# Cómo contribuir

Gracias por querer mejorar MCP StarUML. Esta guía explica cómo preparar el entorno, qué se revisa en cada cambio y
cómo proponerlo.

## Reportar un error o pedir una mejora

Abre un [issue](https://github.com/AlejandroMontijo/MCP-StarUML/issues/new/choose) con la plantilla que corresponda.
Para un error ayuda mucho incluir:

- La herramienta y los argumentos que usaste.
- Lo que esperabas y lo que pasó (la respuesta del MCP o el mensaje de error).
- Tu sistema operativo, la versión de Python y la de StarUML (`staruml_estado` las reporta).
- Si se puede, un `.mdj` mínimo que lo reproduzca. No subas modelos con información privada.

## Preparar el entorno

```bash
git clone https://github.com/AlejandroMontijo/MCP-StarUML.git
cd MCP-StarUML
python3 -m pip install pytest ruff
```

El servidor no tiene dependencias: solo las pruebas usan `pytest` y `ruff`. Las que compilan el código generado
necesitan `javac` y `tsc`; si no están, se omiten.

## Antes de abrir un pull request

```bash
ruff check --select F,E9 .
python3 -m pytest tests -q
```

Y para comprobar que el servidor arranca y publica sus herramientas:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"x","version":"1"}}}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | python3 server.py
```

El CI corre lo mismo en macOS, Linux y Windows con Python 3.9 y 3.12. Las pruebas que necesitan StarUML se omiten
ahí; si lo tienes instalado, córrelas en local.

## Convenciones

- **Cada cambio de comportamiento lleva su prueba** en `tests/`, que falle sin el cambio.
- **Las pruebas usan modelos sintéticos** armados con `tests/apoyo.py`. Los modelos reales van en `pruebas/` (ignorada)
  o en `STARUML_MCP_MODELO_REAL`, nunca en el repositorio.
- **Si cambia una herramienta**, actualiza su fila en el README y, si aplica, `docs/reglas.md`.
- **Compatibilidad con StarUML:** el `.mdj` se guarda con tabuladores, UTF-8 y `ensure_ascii=False`, igual que StarUML.
  Nada debe escribir sin respaldo ni dejar el archivo con ids duplicados o referencias colgantes.
- **Sin dependencias nuevas** en el servidor: solo la biblioteca estándar de Python 3.9.
- **Commits** cortos, en español y con prefijo: `feat:`, `fix:`, `docs:`, `test:`, `ci:`, `refactor:` o `chore:`.
- **Ramas** con un nombre que diga lo que hacen (`modo-en-vivo`, `revisar-flujos`). Los cambios entran por pull
  request a `main`.
- Anota el cambio en [CHANGELOG.md](CHANGELOG.md), en la sección *Sin publicar*.

## Estructura

La sección [Estructura](README.md#estructura) del README dice qué hace cada módulo. Para un cambio en el formato de
StarUML (otra versión, otro símbolo), revisa también [Regenerar las tablas desde StarUML](README.md#regenerar-las-tablas-desde-staruml).
