"""
Testes da matemática de zoom, deslocamento e ajuste de tela (sem janela).
"""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vista import FATOR_LIMITE, PASSO_ZOOM, Vista, zoom_limites  # noqa: E402

CAIXA = (0.0, 10.0, 0.0, 4.0)        # conteúdo: 10 de largura por 4 de altura
RAZAO = 2.0                          # área de desenho com o dobro da largura da altura


def test_vista_automatica_mostra_a_caixa_inteira():
    v = Vista()
    assert v.automatica
    x0, x1, y0, y1 = v.limites(CAIXA, RAZAO)
    assert x0 <= 0 and x1 >= 10 and y0 <= 0 and y1 >= 4                 # a caixa cabe
    assert math.isclose((x1 - x0) / (y1 - y0), RAZAO)                    # proporção da tela (sem distorção)


def test_ajuste_usa_a_dimensao_que_limita():
    """Caixa larga (10 × 4) em área 2:1 → a largura manda: altura = 10/2 = 5. Caixa alta → a altura manda."""
    assert Vista.ajuste((0, 10, 0, 4), 2.0)[2] == pytest.approx(5.0)
    assert Vista.ajuste((0, 2, 0, 8), 2.0)[2] == pytest.approx(8.0)


def test_zoom_in_reduz_a_regiao_visivel_e_out_aumenta():
    v = Vista()
    _, _, antes = v.parametros(CAIXA, RAZAO)
    v.zoom(PASSO_ZOOM, CAIXA, RAZAO)
    assert v.altura == pytest.approx(antes / PASSO_ZOOM)
    assert not v.automatica                                              # zoom passa para o modo manual
    v.zoom(1 / PASSO_ZOOM, CAIXA, RAZAO)
    assert v.altura == pytest.approx(antes)


def test_zoom_mantem_o_ponto_sob_o_cursor_no_mesmo_lugar_da_tela():
    v = Vista()
    ponto = (8.0, 1.0)                                                   # perto de um canto
    x0, x1, y0, y1 = v.limites(CAIXA, RAZAO)
    rel_antes = ((ponto[0] - x0) / (x1 - x0), (ponto[1] - y0) / (y1 - y0))   # posição relativa na tela
    v.zoom(2.0, CAIXA, RAZAO, ponto=ponto)
    x0, x1, y0, y1 = v.limites(CAIXA, RAZAO)
    rel_depois = ((ponto[0] - x0) / (x1 - x0), (ponto[1] - y0) / (y1 - y0))
    assert rel_depois == pytest.approx(rel_antes)


def test_zoom_sem_ponto_ampliando_ao_redor_do_centro_nao_o_move():
    v = Vista()
    cx, cy, _ = v.parametros(CAIXA, RAZAO)
    v.zoom(3.0, CAIXA, RAZAO)
    assert v.centro == pytest.approx((cx, cy))


def test_zoom_respeita_os_limites_e_informa_o_fator_aplicado():
    v = Vista()
    _, _, auto = v.parametros(CAIXA, RAZAO)
    for _ in range(100):
        v.zoom(PASSO_ZOOM, CAIXA, RAZAO)                                 # aproxima até o limite
    assert v.altura == pytest.approx(auto / FATOR_LIMITE)
    assert v.zoom(PASSO_ZOOM, CAIXA, RAZAO) == pytest.approx(1.0)        # já no limite: nada muda
    for _ in range(200):
        v.zoom(1 / PASSO_ZOOM, CAIXA, RAZAO)                             # afasta até o limite
    assert v.altura == pytest.approx(auto * FATOR_LIMITE)


def test_altura_minima_impede_aproximar_demais():
    v = Vista()
    for _ in range(100):
        v.zoom(PASSO_ZOOM, CAIXA, RAZAO, altura_minima=1.0)
    assert v.altura == pytest.approx(1.0)


def test_deslocar_move_o_centro_e_passa_para_manual():
    v = Vista()
    cx, cy, altura = v.parametros(CAIXA, RAZAO)
    v.deslocar(1.5, -0.5, CAIXA, RAZAO)
    assert v.centro == pytest.approx((cx + 1.5, cy - 0.5)) and v.altura == pytest.approx(altura)
    assert not v.automatica


def test_ajustar_volta_ao_automatico_e_acompanha_o_conteudo_de_novo():
    v = Vista()
    v.zoom(4.0, CAIXA, RAZAO, ponto=(9, 3))
    v.deslocar(2, 2, CAIXA, RAZAO)
    v.ajustar()
    assert v.automatica
    outra_caixa = (0.0, 40.0, 0.0, 4.0)                                  # o conteúdo cresceu
    x0, x1, _, _ = v.limites(outra_caixa, RAZAO)
    assert x0 <= 0 and x1 >= 40                                          # a vista automática acompanha


def test_vista_manual_nao_acompanha_o_conteudo():
    v = Vista()
    v.zoom(2.0, CAIXA, RAZAO)
    antes = v.limites(CAIXA, RAZAO)
    assert v.limites((0.0, 100.0, 0.0, 50.0), RAZAO) == pytest.approx(antes)


def test_nivel_e_um_no_ajuste_e_sobe_com_o_zoom():
    v = Vista()
    assert v.nivel(CAIXA, RAZAO) == pytest.approx(1.0)
    v.zoom(2.0, CAIXA, RAZAO)
    assert v.nivel(CAIXA, RAZAO) == pytest.approx(2.0)
    v.zoom(0.25, CAIXA, RAZAO)
    assert v.nivel(CAIXA, RAZAO) == pytest.approx(0.5)


def test_mudar_a_proporcao_da_janela_mantem_a_altura_e_muda_a_largura():
    v = Vista()
    v.zoom(2.0, CAIXA, 2.0)
    _, _, h1 = v.parametros(CAIXA, 2.0)
    x0, x1, _, _ = v.limites(CAIXA, 3.0)                                 # janela mais larga
    assert (x1 - x0) == pytest.approx(h1 * 3.0)


def test_zoom_limites_para_eixo_generico_mantem_o_ponto_fixo():
    xlim, ylim = (0.0, 10.0), (0.0, 5.0)
    novo_x, novo_y = zoom_limites(xlim, ylim, 2.0, ponto=(8.0, 1.0))
    assert (novo_x[1] - novo_x[0]) == pytest.approx(5.0) and (novo_y[1] - novo_y[0]) == pytest.approx(2.5)
    assert (8.0 - novo_x[0]) / (novo_x[1] - novo_x[0]) == pytest.approx((8.0 - 0.0) / 10.0)
    assert (1.0 - novo_y[0]) / (novo_y[1] - novo_y[0]) == pytest.approx((1.0 - 0.0) / 5.0)
