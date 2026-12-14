# Modo en vivo: StarUML abierto con su API local (simulada en staruml_api_falsa.py).
import json
import os
import socket

import pytest

from apoyo import M, S, ok, tool
from staruml_api_falsa import StarUMLFalso
from staruml_mcp import render as R
from staruml_mcp import vivo as V


@pytest.fixture
def api(monkeypatch):
    """Enciende el modo en vivo contra un StarUML simulado. StarUML 'abierto' para la deteccion por procesos."""
    creados = []

    def crear(**kw):
        f = StarUMLFalso(**kw)
        creados.append(f)
        monkeypatch.setenv('STARUML_MCP_API', '1')
        monkeypatch.setenv('STARUML_MCP_API_PORT', str(f.puerto))
        monkeypatch.setattr(M, 'staruml_gui_abierto', lambda: True)
        V.olvidar_token()
        return f
    yield crear
    for f in creados:
        f.cerrar()


def _puerto_libre():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _texto(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


# --- cliente de la API ---

def test_pide_token_una_vez_y_otro_si_staruml_se_reinicio(api, modelo):
    f = api(archivo=modelo)
    assert V.estado()['archivo'] == os.path.abspath(modelo)
    V.estado()
    assert f.tokens_dados == 1
    f.reiniciar()
    assert V.estado()['version'] == '8.1.0'
    assert f.tokens_dados == 2


def test_sin_staruml_da_sin_conexion(monkeypatch):
    monkeypatch.setenv('STARUML_MCP_API', '1')
    monkeypatch.setenv('STARUML_MCP_API_PORT', str(_puerto_libre()))
    with pytest.raises(V.SinConexion, match='API Server'):
        V.estado()
    assert V.abierto_en_vivo('x.mdj') is None


def test_apagado_con_variable_no_llama_a_staruml(api, modelo, monkeypatch):
    f = api(archivo=modelo)
    monkeypatch.setenv('STARUML_MCP_API', '0')
    assert V.abierto_en_vivo(modelo) is None
    assert f.llamadas == []


def test_puerto_no_valido(monkeypatch):
    monkeypatch.setenv('STARUML_MCP_API_PORT', 'abc')
    with pytest.raises(V.VivoError, match='no es un numero'):
        V.puerto()


def test_staruml7_sin_execute_script(api, modelo):
    api(archivo=modelo, version7=True)
    with pytest.raises(V.VivoError, match='8.1'):
        V.estado()
    assert V.abierto_en_vivo(modelo) is None  # se trata como sin modo en vivo


def test_script_con_error_y_consola(api, modelo):
    f = api(archivo=modelo)
    f.scripts = lambda c: json.dumps([1, 2])
    r = ok(tool('staruml_vivo_script', codigo='JSON.stringify([1,2])'))
    assert r['resultado'] == [1, 2] and r['consola'] == ['[log] hola']

    def falla(c):
        raise RuntimeError('TypeError: x is undefined')
    f.scripts = falla
    assert 'x is undefined' in tool('staruml_vivo_script', codigo='x.y')['error']


# --- escribir con StarUML abierto ---

def test_escribe_y_staruml_recarga_el_archivo(api, modelo):
    f = api(archivo=modelo)
    r = ok(tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity'))
    v = r['staruml_en_vivo']
    assert v['recargado'] is True and v['metodo'] == 'loadFromJson'
    assert 'Bitacora' in _texto(modelo)
    assert '"Bitacora"' in json.dumps(f.modelo, ensure_ascii=False)  # StarUML tiene lo que se escribio
    assert not f.selector_abierto  # nunca project:open: en StarUML 8.1 abre su selector y cuelga la API
    assert 'Save As' in v['aviso']  # StarUML quedo sin archivo asociado y se avisa


def test_despues_de_recargar_se_puede_seguir_escribiendo(api, modelo):
    f = api(archivo=modelo)
    ok(tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity'))
    assert f.archivo is None  # StarUML 8.1 deja el proyecto sin archivo tras loadFromJson
    r = ok(tool('mdj_renombrar', archivo=modelo, elemento='Bitacora', nuevo_nombre='Historial'))
    assert r['staruml_en_vivo']['recargado'] is True
    assert '"Historial"' in json.dumps(f.modelo, ensure_ascii=False)


def test_sin_archivo_asociado_y_sin_recuerdo_del_mcp_no_escribe(api, modelo, monkeypatch):
    f = api(archivo=modelo)
    ok(tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity'))
    monkeypatch.setattr(V, '_cargado', {})  # otro proceso del MCP: no sabe que cargo ese modelo
    r = tool('mdj_renombrar', archivo=modelo, elemento='Bitacora', nuevo_nombre='Historial')
    assert 'otro archivo (sin guardar)' in r['error']
    assert f.archivo is None


def test_no_escribe_si_staruml_tiene_cambios_sin_guardar(api, modelo):
    api(archivo=modelo, modificado=True)
    antes = _texto(modelo)
    r = tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity')
    assert 'cambios sin guardar' in r['error']
    assert _texto(modelo) == antes


def test_con_forzar_y_cambios_sin_guardar_respalda_la_memoria_y_recarga(api, modelo):
    f = api(archivo=modelo, modificado=True)
    r = ok(tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity', forzar=True))
    v = r['staruml_en_vivo']
    assert v['recargado'] is True and f.modificado is False
    respaldo = v['descartado_en_staruml'].split('respaldo: ')[1]
    assert os.path.dirname(respaldo) == M.BACKUP_DIR and 'staruml_sin_guardar' in respaldo
    with open(respaldo, encoding='utf-8') as g:
        assert json.load(g)['_en_memoria'] is True  # lo que StarUML tenia en memoria, no el archivo del disco


def test_cambios_sin_guardar_explica_forzar(api, modelo):
    api(archivo=modelo, modificado=True)
    r = tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity')
    assert 'forzar=true' in r['error'] and 'deshagan' in r['error']


def test_no_escribe_si_staruml_tiene_otro_archivo(api, modelo, dominio):
    api(archivo=dominio)
    antes = _texto(modelo)
    r = tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity')
    assert 'otro archivo' in r['error'] and 'dominio.mdj' in r['error']
    assert _texto(modelo) == antes


def test_sin_api_sigue_pidiendo_cerrar_staruml(modelo, monkeypatch):
    monkeypatch.setenv('STARUML_MCP_API', '1')
    monkeypatch.setenv('STARUML_MCP_API_PORT', str(_puerto_libre()))
    monkeypatch.setattr(M, 'staruml_gui_abierto', lambda: True)
    r = tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity')
    assert 'StarUML esta abierto' in r['error'] and 'API Server' in r['error']


def test_salida_a_otro_archivo_no_recarga(api, modelo, tmp_path):
    f = api(archivo=modelo)
    otro = str(tmp_path / 'copia.mdj')
    r = tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity', salida=otro)
    assert 'otro archivo' in r['error']  # StarUML tiene abierto el original, no la copia
    assert not os.path.exists(otro)
    assert f.archivo == os.path.abspath(modelo)


def test_avisa_si_staruml_no_cargo_todo(api, modelo, monkeypatch):
    f = api(archivo=modelo)
    monkeypatch.setattr(V, 'ESPERA_RECARGA', 0.5)
    doc = M.Doc(modelo)
    perdido = next(iter(doc.ids))
    f.perder_ids = {perdido}
    doc.save()
    assert doc.vivo['recargado'] is False
    assert doc.vivo['problema']['faltan'] == 1 and doc.vivo['problema']['ejemplos'] == [perdido]


# --- imagenes ---

def test_ver_visual_usa_staruml_abierto(api, modelo, tmp_path):
    api(archivo=modelo)
    salida = str(tmp_path / 'cu.png')
    r = R.ver_visual(modelo, 'cu_1', salida=salida)
    assert r['fuente'] == 'vivo' and r['tamano_original'] == [3, 2]
    with open(salida, 'rb') as f:
        assert f.read(8) == b'\x89PNG\r\n\x1a\n'


def test_ver_visual_en_vivo_pedido_sin_staruml_explica(api, modelo, dominio):
    api(archivo=dominio)
    with pytest.raises(M.MdjError, match='otro archivo'):
        R.ver_visual(modelo, 'cu_1', fuente='vivo')


def test_ver_visual_con_cambios_sin_guardar_no_usa_la_app(api, modelo):
    api(archivo=modelo, modificado=True)
    assert R._png_en_vivo(os.path.abspath(modelo), M.Doc(modelo).diagram('cu_1'), 'auto') is None
    with pytest.raises(M.MdjError, match='cambios sin guardar'):
        R._png_en_vivo(os.path.abspath(modelo), M.Doc(modelo).diagram('cu_1'), 'vivo')


def test_vivo_imagen_del_diagrama_en_pantalla_o_por_nombre(api, modelo):
    f = api(archivo=modelo)
    r = S.llamar_herramienta({'name': 'staruml_vivo_imagen', 'arguments': {}})
    assert not r['isError'] and r['content'][1]['type'] == 'image'
    info = json.loads(r['content'][0]['text'])
    assert info['id'] == f.diagrama_actual and info['tamano_px'] == [3, 2]
    assert ok(tool('staruml_vivo_imagen', diagrama='cu_1_FB'))['diagrama'] == 'cu_1_FB'
    assert 'no tiene un diagrama' in tool('staruml_vivo_imagen', diagrama='nada')['error']


def test_reducir_png_grande(chrome, monkeypatch):
    from staruml_api_falsa import png
    monkeypatch.setattr(M, 'chrome_bin', lambda: chrome)
    monkeypatch.setattr(R, 'chrome_bin', lambda: chrome)
    chico, tam = R.reducir_png(png(400, 200), 100)
    assert tam == [400, 200] and max(R._png_tamano(chico)) <= 100
    igual, _ = R.reducir_png(png(40, 20), 100)
    assert igual == png(40, 20)


def test_vivo_info_lista_diagramas(api, modelo):
    api(archivo=modelo)
    r = ok(tool('staruml_vivo_info'))
    assert r['archivo'] == os.path.abspath(modelo) and r['modificado'] is False
    assert {'cu_1', 'cu_1_FB'} <= {d['name'] for d in r['diagramas']}


def test_estado_reporta_en_vivo(api, modelo):
    api(archivo=modelo)
    r = ok(tool('staruml_estado'))
    assert r['en_vivo']['archivo'] == os.path.abspath(modelo)
