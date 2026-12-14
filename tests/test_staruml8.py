# StarUML 8: se usa sin instalar (desde el .dmg montado en /Volumes) y gana sobre la 7 instalada; su SVG ya no trae el
# desfase en el transform de cada texto (las coordenadas vienen corridas), su linea base es alphabetic, dibuja cajas y
# activaciones con <path> y pone sombras transparentes. svg_revisar debe dar lo mismo con el SVG de la 7 y el de la 8.
# La marca UNREGISTERED de StarUML sin licencia tampoco es parte del diagrama.
import os
import plistlib
import sys

import pytest

from staruml_mcp import render as R
from apoyo import M, ok, tool


# --- donde esta StarUML ---

def _app(raiz, version):
    """Un StarUML.app falso con su Info.plist; regresa la ruta de su ejecutable."""
    contenido = os.path.join(raiz, 'StarUML.app', 'Contents')
    os.makedirs(os.path.join(contenido, 'MacOS'))
    exe = os.path.join(contenido, 'MacOS', 'StarUML')
    with open(exe, 'w') as f:
        f.write('#!/bin/sh\n')
    with open(os.path.join(contenido, 'Info.plist'), 'wb') as f:
        plistlib.dump({'CFBundleShortVersionString': version, 'CFBundleIdentifier': 'io.staruml.staruml'}, f)
    return exe


@pytest.fixture
def apps(tmp_path, monkeypatch):
    monkeypatch.delenv('STARUML_MCP_STARUML_BIN', raising=False)
    instalada = str(tmp_path / 'Applications' / 'StarUML.app' / 'Contents' / 'MacOS' / 'StarUML')
    monkeypatch.setattr(M, '_STARUML_MAC', (str(tmp_path / 'home' / 'StarUML.app/Contents/MacOS/StarUML'), instalada))
    monkeypatch.setattr(M, '_STARUML_DMG', str(tmp_path / 'Volumes' / '*' / 'StarUML.app' / 'Contents' / 'MacOS' / 'StarUML'))
    return tmp_path


def test_staruml_8_de_un_dmg_montado_gana_sobre_la_7_instalada(apps):
    siete = _app(str(apps / 'Applications'), '7.0.0')
    assert M.staruml_cli() == siete and M.version_staruml() == '7.0.0'
    ocho = _app(str(apps / 'Volumes' / 'StarUML 8.1.0-arm64'), '8.1.0')
    assert M.staruml_cli() == ocho and M.version_staruml() == '8.1.0'
    assert ok(tool('staruml_estado'))['version_staruml'] == '8.1.0'


def test_a_la_par_gana_la_instalada_y_la_variable_de_entorno_manda(apps, monkeypatch):
    instalada = _app(str(apps / 'Applications'), '8.1.0')
    _app(str(apps / 'Volumes' / 'StarUML 8.1.0'), '8.1.0')
    assert M.staruml_cli() == instalada
    nueva = _app(str(apps / 'Volumes' / 'StarUML 8.10.0'), '8.10.0')  # se compara por numeros, no como texto
    assert M.staruml_cli() == nueva
    monkeypatch.setenv('STARUML_MCP_STARUML_BIN', sys.executable)
    assert M.staruml_cli() == sys.executable and M.version_staruml() is None


def test_app_sin_info_plist_cuenta_como_la_mas_vieja(apps):
    vieja = str(apps / 'Applications' / 'StarUML.app' / 'Contents' / 'MacOS' / 'StarUML')
    os.makedirs(os.path.dirname(vieja))
    open(vieja, 'w').close()
    ocho = _app(str(apps / 'Volumes' / 'StarUML 8'), '8.1.0')
    assert M.version_staruml(vieja) is None and M.staruml_cli() == ocho


# --- svg_revisar con el SVG de la 7 y el de la 8 ---

def _clases(vacio):
    """Tres clases en fila y una nota; el diagrama empieza en (40, 100), asi que StarUML lo corre (-30, -90)."""
    dg = ok(tool('mdj_diagrama_crear', archivo=vacio, tipo='clases', nombre='Fila'))['diagrama']
    for n, x in (('Origen', 40), ('Medio', 300), ('Destino', 560)):
        ok(tool('mdj_dibujar', archivo=vacio, diagrama=dg, simbolo='Class', nombre=n, x=x, y=100, ancho=140, alto=80))
    doc = M.Doc(vacio)
    return dg, {doc.name_of(v['model']['$ref']): v for v in doc.diagram(dg)['ownedViews'] if 'left' in v}


def _svg(version, cajas, lineas, textos, activaciones=(), marca=False):
    """El mismo dibujo como lo exporta StarUML 7 o StarUML 8. cajas: (x, y, w, h) y textos: (texto, x de inicio,
    y del centro) en coordenadas del modelo; StarUML corre todo (dx, dy) = (-30, -90)."""
    dx, dy = -30, -90
    partes = []
    if version == 7:
        cabeza = '<svg version="1.1" xmlns="http://www.w3.org/2000/svg" width="700" height="120"><defs/><g>'
        if marca:  # StarUML 7 sin licencia llena el fondo de esta marca
            partes += [f'<text fill="#cfcfcf" stroke="none" font-family="Arial" font-size="8px" x="{x}" y="{y}" '
                       f'text-anchor="start" dominant-baseline="alphabetic" transform="matrix(1 0 0 1 0 0)">UNREGISTERED</text>'
                       for x in range(0, 700, 60) for y in range(0, 120, 12)]
        for x, y, w, h in cajas:
            partes.append(f'<path fill="#ffffff" stroke="none" d=" M {x + dx} {y + dy} L {x + w + dx} {y + dy} '
                          f'L {x + w + dx} {y + h + dy} L {x + dx} {y + h + dy} L {x + dx} {y + dy}"/>')
        for x, y, h in activaciones:
            partes.append(f'<rect fill="#ffffff" stroke="none" x="{x}" y="{y}" width="14" height="{h}" '
                          f'transform="matrix(1 0 0 1 {dx} {dy})"/>')
        for t, x, y in textos:
            partes.append(f'<text fill="#000000" font-family="Arial" font-size="13px" x="{x}" y="{y}" text-anchor="start" '
                          f'dominant-baseline="central" transform="matrix(1 0 0 1 {dx} {dy})">{t}</text>')
        color = '#000000'
    else:
        cabeza = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" '
                  '"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n<svg xmlns="http://www.w3.org/2000/svg" '
                  'width="700" height="120"><defs/><g>')
        for x, y, w, h in list(cajas) + [(x, y, 14, h) for x, y, h in activaciones]:
            for corr, relleno in ((7, 'fill="rgb(22,22,24)" fill-opacity="0.2"'), (0, 'fill="rgb(255,255,255)"')):
                a, b = x + dx + corr, y + dy + corr  # primero la sombra, 7 px abajo y a la derecha
                partes.append(f'<path {relleno} stroke="none" d="M {a} {b} L {a + w} {b} L {a + w} {b + h} L {a} {b + h} Z"/>')
            partes.append(f'<path fill="none" stroke="rgb(0,0,0)" stroke-width="1" stroke-miterlimit="10" '
                          f'd="M {x + dx} {y + dy} L {x + w + dx} {y + dy} L {x + w + dx} {y + h + dy} L {x + dx} {y + h + dy} Z"/>')
        for t, x, y in textos:
            partes.append(f'<text fill="rgb(0,0,0)" stroke="none" font-family="Arial" font-size="13px" x="{x + dx}" '
                          f'y="{y + dy + 0.275 * 13}" text-anchor="start" dominant-baseline="alphabetic" '
                          f'xml:space="preserve">{t}</text>')
        color = 'rgb(0,0,0)'
    for pts in lineas:
        d = 'M ' + ' L '.join(f'{x + dx} {y + dy}' for x, y in pts)
        partes.append(f'<path fill="none" stroke="{color}" stroke-width="1" stroke-miterlimit="10" d="{d}"/>')
    return cabeza + ''.join(partes) + '</g></svg>'


def _revisar(tmp_path, mdj, dg, texto, nombre):
    p = tmp_path / nombre
    p.write_text(texto, encoding='utf-8')
    return R.revisar_svg(str(p), mdj, dg)


def test_svg_de_la_8_da_lo_mismo_que_el_de_la_7(vacio, tmp_path):
    dg, v = _clases(vacio)
    cajas = [(x['left'], x['top'], x['width'], x['height']) for x in v.values()]
    # una linea de Origen a Destino que cruza Medio, otra que pasa sobre el nombre de Destino y una limpia por arriba
    lineas = [[(180, 140), (560, 140)], [(600, 60), (600, 112)], [(110, 100), (110, 60), (630, 60), (630, 100)]]
    textos = [('Origen', 85, 112), ('Medio', 348, 112), ('Destino', 585, 112), ('Nombre largo encima', 20, 60)]
    r7 = _revisar(tmp_path, vacio, dg, _svg(7, cajas, lineas, textos), 'siete.svg')
    r8 = _revisar(tmp_path, vacio, dg, _svg(8, cajas, lineas, textos), 'ocho.svg')
    assert r8['problemas'] == r7['problemas'] and r8['segmentos'] == r7['segmentos'] and r8['textos'] == r7['textos']
    assert (r8['desfase_svg']['x'], r8['desfase_svg']['y']) == (-30, -90)
    assert r8['problemas'] == [
        'LINEA CRUZA CAJA Medio [180, 140]-[560, 140]', 'LINEA SOBRE TEXTO "Destino" [600, 60]-[600, 112]',
        'LINEA SOBRE TEXTO "Nombre largo encima" [110, 100]-[110, 60]',
        'LINEA SOBRE TEXTO "Nombre largo encima" [110, 60]-[630, 60]']


def test_svg_de_la_8_sin_cajas_toma_el_desfase_del_borde_del_modelo(vacio, tmp_path):
    """En un diagrama de iconos (robustez, casos de uso) no hay rectangulos que emparejar: el desfase sale del borde
    del dibujo, con 10 px de margen, como lo calcula StarUML."""
    dg, v = _clases(vacio)
    lineas = [[(180, 140), (560, 140)]]
    textos = [('Medio', 348, 140)]  # la linea pasa encima del nombre
    r8 = _revisar(tmp_path, vacio, dg, _svg(8, [], lineas, textos), 'ocho.svg')
    assert (r8['desfase_svg']['x'], r8['desfase_svg']['y']) == (-30, -90)
    assert [p.split(' [')[0] for p in r8['problemas']] == ['LINEA CRUZA CAJA Medio', 'LINEA SOBRE TEXTO "Medio"']
    # un SVG hecho a mano sin transform, sin cajas y sin las marcas de la 8 se lee en coordenadas del modelo
    sin = _revisar(tmp_path, vacio, dg, '<svg xmlns="http://www.w3.org/2000/svg"><path stroke="#000" fill="none" '
                   'd="M 180 140 L 560 140"/></svg>', 'mano.svg')
    assert sin['desfase_svg'] == {'x': 0, 'y': 0} and [p.split(' [')[0] for p in sin['problemas']] == ['LINEA CRUZA CAJA Medio']


def test_activaciones_de_la_8_con_path(vacio, tmp_path):
    dg, v = _clases(vacio)
    cajas = [(x['left'], x['top'], x['width'], x['height']) for x in v.values()]
    acts = [(250, 200, 60)]
    textos = [('mensaje()', 240, 230)]  # sobre la activacion
    r7 = _revisar(tmp_path, vacio, dg, _svg(7, cajas, [], textos, acts), 'siete.svg')
    r8 = _revisar(tmp_path, vacio, dg, _svg(8, cajas, [], textos, acts), 'ocho.svg')
    assert r7['activaciones'] == r8['activaciones'] == 1  # la sombra de la 8 no es otra activacion
    assert r8['problemas'] == r7['problemas'] == ['ETIQUETA SOBRE ACTIVACION "mensaje()" [250, 200]']


def test_la_marca_unregistered_no_se_revisa(vacio, tmp_path):
    dg, v = _clases(vacio)
    cajas = [(x['left'], x['top'], x['width'], x['height']) for x in v.values()]
    lineas = [[(180, 140), (300, 140)]]
    limpio = _revisar(tmp_path, vacio, dg, _svg(7, cajas, lineas, [('Medio', 348, 112)]), 'limpio.svg')
    marcado = _revisar(tmp_path, vacio, dg, _svg(7, cajas, lineas, [('Medio', 348, 112)], marca=True), 'marca.svg')
    assert limpio['problemas'] == marcado['problemas'] == [] and marcado['textos'] == limpio['textos'] == 1


CABEZA_8 = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="700" '
            'height="400"><defs/><g>')
TEXTO_8 = ('<text fill="rgb(0,0,0)" stroke="none" font-family="Arial" font-size="13px" x="{x}" y="{y}" text-anchor="start" '
           'dominant-baseline="alphabetic" xml:space="preserve"{extra}>{t}</text>')


def _linea8(*pts):
    return ('<path fill="none" stroke="rgb(0,0,0)" stroke-width="1" stroke-miterlimit="10" d="M '
            + ' L '.join(f'{x} {y}' for x, y in pts) + '"/>')


def test_texto_girado_de_la_8_con_rotate(vacio, tmp_path):
    """Los nombres de carriles y pools: la 7 los gira con matrix(...) y la 8 con rotate(-90 cx cy)."""
    dg, _ = _clases(vacio)
    w = R._ancho('Carril vertical', 13, False)
    linea = '<path fill="none" stroke="{c}" d="M 520 60 L 520 400"/>'
    siete = ('<svg version="1.1" xmlns="http://www.w3.org/2000/svg"><g>'
             '<text fill="#000000" font-family="Arial" font-size="13px" x="0" y="0" text-anchor="middle" '
             'dominant-baseline="text-before-edge" transform="matrix(6.123233995736766e-17 -1 1 6.123233995736766e-17 '
             '515 230)">Carril vertical</text>' + linea.format(c='#000000') + '</g></svg>')
    ocho = CABEZA_8 + TEXTO_8.format(x=515 - w / 2, y=230 + 0.775 * 13, t='Carril vertical',
                                     extra=' transform="rotate(-90 515 230)"') + linea.format(c='rgb(0,0,0)') + '</g></svg>'
    r7 = _revisar(tmp_path, vacio, dg, siete, 'siete.svg')
    r8 = _revisar(tmp_path, vacio, dg, ocho, 'ocho.svg')
    assert [p.split(' [')[0] for p in r7['problemas']] == ['LINEA SOBRE TEXTO "Carril vertical"']
    assert [p.split(' [')[0] for p in r8['problemas']] == ['LINEA SOBRE TEXTO "Carril vertical"']


def test_la_8_tapa_su_propia_linea_con_el_fondo_de_su_etiqueta(vacio, tmp_path):
    """La 8 pone el nombre de un flujo de datos al centro de su linea, sobre un fondo blanco que dibuja despues de
    ella: la linea queda tapada y no es un cruce. Otra linea que pase por ahi, dibujada antes, si lo es."""
    dg, _ = _clases(vacio)
    w = R._ancho('monto', 13, False)
    x, yc = 360 - w / 2, 300  # en coordenadas del SVG; el diagrama empieza en (40, 100): desfase (-30, -90)
    fondo = (f'<path fill="rgb(255,255,255)" stroke="none" d="M {x} {yc - 6.5} L {x + w} {yc - 6.5} L {x + w} {yc + 6.5} '
             f'L {x} {yc + 6.5} Z"/>')
    texto = TEXTO_8.format(x=x, y=yc + 0.275 * 13, t='monto', extra='')
    propia = _linea8((360, 250), (360, 350))
    ajena = _linea8((300, 300), (420, 300))
    otra = TEXTO_8.format(x=40, y=40, t='Otro', extra='')
    # la ajena se dibuja antes del texto anterior: no es de la etiqueta
    r = _revisar(tmp_path, vacio, dg, CABEZA_8 + ajena + otra + propia + fondo + texto + '</g></svg>', 'flujo.svg')
    assert r['desfase_svg'] == {'x': -30, 'y': -90}
    assert [p.split(' [')[0] for p in r['problemas']] == ['LINEA SOBRE TEXTO "monto"'] and '[330, 390]-[450, 390]' in r['problemas'][0]
    # sin fondo, la propia tambien pasa sobre el texto
    r = _revisar(tmp_path, vacio, dg, CABEZA_8 + otra + propia + texto + '</g></svg>', 'sin_fondo.svg')
    assert [p.split(' [')[0] for p in r['problemas']] == ['LINEA SOBRE TEXTO "monto"']


def test_staruml_instalada_con_otro_nombre_tambien_cuenta(apps, monkeypatch):
    # macOS nombra "StarUML 2.app" a la 8.1 instalada junto a la 7
    siete = _app(str(apps / 'Applications'), '7.0.0')
    otra = str(apps / 'Applications' / 'StarUML 2.app' / 'Contents' / 'MacOS' / 'StarUML')
    os.makedirs(os.path.dirname(otra))
    open(otra, 'w').close()
    with open(os.path.join(os.path.dirname(os.path.dirname(otra)), 'Info.plist'), 'wb') as f:
        plistlib.dump({'CFBundleShortVersionString': '8.1.0'}, f)
    monkeypatch.setattr(M, '_STARUML_MAC', (str(apps / 'home' / 'StarUML*.app/Contents/MacOS/StarUML'),
                                            str(apps / 'Applications' / 'StarUML*.app' / 'Contents' / 'MacOS' / 'StarUML')))
    assert M.staruml_cli() == otra and M.version_staruml() == '8.1.0'
    os.remove(otra)
    assert M.staruml_cli() == siete
