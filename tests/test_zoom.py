"""
Testes do zoom, do deslocamento e do ajuste de tela no editor e na tela de resultados.

Sem Tk (backend Agg) para a lógica; um teste final usa o Tk de verdade num processo separado.
"""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import matplotlib

matplotlib.use("Agg")                 # sem janela: só simulamos os eventos
import matplotlib.pyplot as plt  # noqa: E402
import pytest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import editor  # noqa: E402
from modelo import Apoio, calcular  # noqa: E402
from visual import criar_janela_resultados  # noqa: E402
from vista import PASSO_ZOOM  # noqa: E402


@pytest.fixture
def g():
    """Editor (sem Tk) com uma barra de 4 m e uma coluna de 3 m, já desenhado."""
    gui = editor.EditorGUI()
    gui.est.adicionar_barra((0, 0), (4, 0))
    gui.est.adicionar_barra((4, 0), (4, 3))
    gui.redesenhar()
    yield gui
    plt.close("all")


def _largura(gui):
    x0, x1 = gui.ax.get_xlim()
    return x1 - x0


def test_zoom_in_e_zoom_out_mudam_a_regiao_visivel(g):
    inicial = _largura(g)
    g._zoom(PASSO_ZOOM)
    assert _largura(g) == pytest.approx(inicial / PASSO_ZOOM)
    g._zoom(1 / PASSO_ZOOM)
    assert _largura(g) == pytest.approx(inicial)
    assert "Zoom" in g.msg.get_text()


def test_zoom_mantem_o_ponto_sob_o_cursor(g):
    ponto = (3.0, 2.0)
    x0, x1 = g.ax.get_xlim()
    y0, y1 = g.ax.get_ylim()
    antes = ((ponto[0] - x0) / (x1 - x0), (ponto[1] - y0) / (y1 - y0))
    g._zoom(2.0, ponto)
    x0, x1 = g.ax.get_xlim()
    y0, y1 = g.ax.get_ylim()
    depois = ((ponto[0] - x0) / (x1 - x0), (ponto[1] - y0) / (y1 - y0))
    assert depois == pytest.approx(antes)


def test_a_vista_sempre_tem_a_proporcao_da_tela_sem_distorcer(g):
    for fator in (1.25, 1.25, 0.5, 3.0):
        g._zoom(fator, (2.0, 1.0))
        x0, x1 = g.ax.get_xlim()
        y0, y1 = g.ax.get_ylim()
        assert (x1 - x0) / (y1 - y0) == pytest.approx(g._razao_eixo())


def test_ajustar_tela_volta_a_mostrar_o_desenho_inteiro(g):
    inicial = g.ax.get_xlim()
    g._zoom(4.0, (4.0, 3.0))
    g._vista.deslocar(5, 5, g._caixa_conteudo(), g._razao_eixo())
    g._aplicar_limites()
    assert g._vista.automatica is False
    g._ajustar_tela()
    assert g._vista.automatica is True
    assert g.ax.get_xlim() == pytest.approx(inicial)
    assert "ajustada" in g.msg.get_text()


def test_roda_do_mouse_faz_zoom_no_ponto_do_cursor(g):
    inicial = _largura(g)
    g._on_scroll(NS(inaxes=g.ax, xdata=2.0, ydata=1.0, step=1))      # rolar para cima: aproxima
    assert _largura(g) < inicial
    g._on_scroll(NS(inaxes=g.ax, xdata=2.0, ydata=1.0, step=-1))     # rolar para baixo: afasta
    assert _largura(g) == pytest.approx(inicial)
    g._on_scroll(NS(inaxes=None, xdata=None, ydata=None, step=1))    # fora do desenho: nada
    assert _largura(g) == pytest.approx(inicial)


def test_arrastar_com_o_botao_direito_move_a_tela_sem_desenhar_nada(g):
    x0, x1 = g.ax.get_xlim()
    larg_px = g.ax.get_window_extent().width
    g._on_press(NS(inaxes=g.ax, xdata=2.0, ydata=1.0, button=3, x=400, y=300))
    g._on_motion(NS(inaxes=g.ax, xdata=2.0, ydata=1.0, button=3, x=500, y=300))   # 100 px para a direita
    novo0, novo1 = g.ax.get_xlim()
    assert novo0 == pytest.approx(x0 - 100 * (x1 - x0) / larg_px)        # o desenho foi para a direita
    assert (novo1 - novo0) == pytest.approx(x1 - x0)                     # sem mudar o zoom
    g._on_release(NS(inaxes=g.ax, xdata=2.0, ydata=1.0, button=3, x=500, y=300))
    assert g._pan is None and g._vista.automatica is False
    assert len(g.est.barras) == 2                                        # arrastar a tela não cria barras


def test_o_alcance_do_clique_e_constante_em_pixels_em_qualquer_zoom(g):
    for fator in (1.0, 4.0, 0.25):
        g._zoom(fator)
        px_por_unidade = g.ax.get_window_extent().width / _largura(g)
        assert g._tol() * px_por_unidade == pytest.approx(editor.TOLERANCIA_PIXELS)


def test_acertar_um_no_com_zoom_depende_da_distancia_em_pixels(g):
    g._zoom(8.0, (4.0, 0.0))                                             # muito perto do nó (4, 0)
    unidades_por_pixel = _largura(g) / g.ax.get_window_extent().width
    perto = (4.0 + 10 * unidades_por_pixel, 0.0)                         # a 10 px do nó
    longe = (4.0 + 40 * unidades_por_pixel, 0.0)                         # a 40 px do nó
    assert g.est.no_proximo(*perto, g._tol()) == (4.0, 0.0)
    assert g.est.no_proximo(*longe, g._tol()) is None


def test_teclas_mais_menos_e_zero_sem_tk(g):
    inicial = _largura(g)
    g._on_key(NS(key="+"))
    assert _largura(g) < inicial
    g._on_key(NS(key="-"))
    assert _largura(g) == pytest.approx(inicial)
    g._on_key(NS(key="+"))
    g._on_key(NS(key="0"))
    assert g._vista.automatica is True and _largura(g) == pytest.approx(inicial)


def test_zoom_e_bloqueado_durante_o_arrasto_de_uma_barra(g):
    g.arrasto = {"tipo": "barra", "inicio": (0, 0), "cursor": (1, 1)}
    inicial = _largura(g)
    g._zoom(2.0)
    g._on_scroll(NS(inaxes=g.ax, xdata=1.0, ydata=1.0, step=1))
    assert _largura(g) == pytest.approx(inicial)
    g.arrasto = None


def test_vista_manual_nao_segue_o_desenho_mas_ajustar_inclui_o_que_foi_adicionado(g):
    g._zoom(2.0, (2.0, 1.0))
    travada = g.ax.get_xlim()
    g.est.adicionar_barra((4, 3), (30, 3))                               # algo bem fora da vista
    g.redesenhar()
    assert g.ax.get_xlim() == pytest.approx(travada)                     # a vista manual continua onde estava
    g._ajustar_tela()
    assert g.ax.get_xlim()[1] >= 30                                      # o ajuste de tela inclui a barra nova


def test_o_zoom_tem_limite_e_avisa_quando_chega_nele(g):
    for _ in range(60):
        g._zoom(PASSO_ZOOM)
    assert "limite" in g.msg.get_text()
    menor = _largura(g)
    g._zoom(PASSO_ZOOM)
    assert _largura(g) == pytest.approx(menor)                           # não passa do limite


def test_o_desenho_continua_certo_depois_do_zoom(g):
    """Com zoom, desenhar uma barra por arraste usa as coordenadas da vista atual."""
    g._zoom(2.0, (2.0, 1.0))
    g._trocar_ferramenta("Barra")
    g._on_press(NS(inaxes=g.ax, xdata=2.0, ydata=1.5, button=1, x=0, y=0))
    g._on_release(NS(inaxes=g.ax, xdata=3.0, ydata=1.5, button=1, x=0, y=0))
    assert ((2.0, 1.5), (3.0, 1.5)) in [(b.inicio, b.fim) for b in g.est.barras]


def test_zoom_na_tela_de_resultados_pela_roda_pelo_arrasto_e_pelo_ajuste(g):
    g.est.definir_apoio((0, 0), Apoio("fixo"))
    est = g.est.para_estrutura()
    fig = criar_janela_resultados(est, calcular(est), [])
    from matplotlib.backend_bases import MouseEvent

    ax = fig._eixo_principal
    inicial = ax.get_xlim()
    px, py = ax.transData.transform((2.0, 1.0))                          # pixel de um ponto dentro do gráfico
    MouseEvent("scroll_event", fig.canvas, px, py, step=1)._process()    # evento real do matplotlib
    assert (ax.get_xlim()[1] - ax.get_xlim()[0]) < (inicial[1] - inicial[0])
    antes = ax.get_xlim()
    px, py = ax.transData.transform((2.0, 1.0))
    for nome, dx in (("button_press_event", 0), ("motion_notify_event", 80), ("button_release_event", 80)):
        MouseEvent(nome, fig.canvas, px + dx, py, button=3)._process()   # botão direito: arrastar para a direita
    assert ax.get_xlim() != antes                                        # o gráfico foi movido
    fig._ajustar_visao()
    assert ax.get_xlim() == pytest.approx(inicial)                       # Ajustar volta ao enquadramento


def test_zoom_e_ajuste_funcionam_com_o_tk_de_verdade():
    """Botões Zoom +/−/Ajustar do painel e da tela de resultados, e o atalho de teclado (pula sem tela)."""
    script = """
import sys, tkinter
try:
    import editor
    g = editor.EditorGUI()
except tkinter.TclError:
    sys.exit(77)
from modelo import Apoio
e = g.est
e.adicionar_barra((0, 0), (4, 0)); e.adicionar_barra((4, 0), (4, 3))
e.definir_apoio((0, 0), Apoio("fixo"))
e.adicionar_carga({"tipo": "concentrada", "ponto": (4, 3), "valor": 10, "angulo": 270, "caso": "Padrão"})
g.redesenhar()
janela = g._janela_tk()
g.fig.canvas.manager.show()
for _ in range(8): janela.update()
def larg():
    x0, x1 = g.ax.get_xlim(); return x1 - x0
inicial = larg()
g._botoes_vista["ZoomMais"].invoke(); aproximou = larg() < inicial
g._botoes_vista["ZoomMenos"].invoke(); g._botoes_vista["ZoomMenos"].invoke(); afastou = larg() > inicial
g._botoes_vista["Ajustar"].invoke(); ajustou = abs(larg() - inicial) < 1e-9 and g._vista.automatica
g.fig.canvas.get_tk_widget().focus_force()
for _ in range(4): janela.update()
janela.event_generate("<KeyPress-plus>")
for _ in range(4): janela.update()
tecla = larg() < inicial
g._botoes_vista["Ajustar"].invoke()
entrada = [w for w in g._painel.winfo_children() if w.winfo_class() == "TEntry"][0]
entrada.focus_force()
for _ in range(4): janela.update()
antes = larg()
entrada.event_generate("<KeyPress-plus>")
for _ in range(4): janela.update()
ignora_campo = abs(larg() - antes) < 1e-9
g._botoes_acao["Calcular"].invoke()
for _ in range(8): janela.update()
ax = g._fig_resultados._eixo_principal
res0 = ax.get_xlim()
g._botoes_vista_resultados["ZoomMais"].invoke()
res_aproximou = (ax.get_xlim()[1] - ax.get_xlim()[0]) < (res0[1] - res0[0])
g._botoes_vista_resultados["Ajustar"].invoke()
ax = g._fig_resultados._eixo_principal
res_ajustou = abs((ax.get_xlim()[1] - ax.get_xlim()[0]) - (res0[1] - res0[0])) < 1e-9
print("aproximou", aproximou, "afastou", afastou, "ajustou", ajustou, "tecla", tecla,
      "ignora_campo", ignora_campo, "res_aproximou", res_aproximou, "res_ajustou", res_ajustou)
"""
    resultado = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                               env={**os.environ, "MPLBACKEND": "TkAgg"},
                               cwd=Path(__file__).resolve().parents[1], timeout=120)
    if resultado.returncode == 77:
        pytest.skip("sem tela para abrir o editor com o Tk")
    assert resultado.returncode == 0, resultado.stderr
    esperado = ("aproximou True afastou True ajustou True tecla True ignora_campo True "
                "res_aproximou True res_ajustou True")
    assert esperado in resultado.stdout, resultado.stdout + resultado.stderr


def test_rotulos_fora_da_vista_sao_cortados_e_nao_vazam_para_a_janela(g):
    """Regressão: com zoom, 'B1', 'F = 10' etc. apareciam por cima da barra de status."""
    g.est.adicionar_carga({"tipo": "concentrada", "ponto": (4, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    g._zoom(8.0, (4.0, 3.0))
    g.redesenhar()
    assert g.ax.texts and all(texto.get_clip_on() for texto in g.ax.texts)
