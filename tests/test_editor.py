"""
Testes do editor gráfico: operações do estado (sem janela) e simulação de cliques (backend Agg).
"""

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import matplotlib

matplotlib.use("Agg")                 # sem janela: só simulamos os eventos
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from editor_estado import EstadoEditor  # noqa: E402
from modelo import Apoio, calcular, estrutura_de_dict, estrutura_para_dict  # noqa: E402
from validacao import validar  # noqa: E402


def _viga_editada() -> EstadoEditor:
    """Viga de 4 m com dois trechos, apoio articulado à esquerda, rolete à direita e 10 kN no meio."""
    e = EstadoEditor(grade=0.5)
    e.adicionar_barra((0, 0), (2, 0))
    e.adicionar_barra((2, 0), (4, 0))
    e.definir_apoio((0, 0), Apoio("articulado"))
    e.definir_apoio((4, 0), Apoio("rolete", direcao="vertical"))
    e.adicionar_carga({"tipo": "concentrada", "ponto": (2, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    return e


def test_viga_desenhada_no_editor_bate_com_o_calculo():
    res = calcular(_viga_editada().para_estrutura())
    assert abs(res.reacoes[1]["Fy"] - 5) < 1e-6
    assert abs(res.maximos["M"] - 10) < 1e-6


def test_mover_no_leva_apoio_e_carga_junto():
    e = _viga_editada()
    e.mover_no((2, 0), (2.5, 0))
    assert e.barras[0].fim == (2.5, 0) and e.barras[1].inicio == (2.5, 0)
    assert e.cargas[0]["ponto"] == (2.5, 0)
    assert calcular(e.para_estrutura()).equilibrio["ok"]


def test_apagar_barra_renumera_cargas_e_remove_orfaos():
    e = _viga_editada()
    e.adicionar_carga({"tipo": "distribuida", "barra": 2, "valor": -1, "referencia": "vertical", "caso": "Padrão"})
    e.remover_barra(1)                                   # apaga a barra 2 (a da direita)
    assert len(e.barras) == 1
    assert all(c["tipo"] != "distribuida" for c in e.cargas)           # carga da barra apagada some
    assert (4, 0) not in e.apoios                                       # apoio do ponto que sumiu
    assert any(c.get("ponto") == (2, 0) for c in e.cargas)              # carga no nó (2,0) continua: o nó ainda existe


def test_rotula_liga_e_desliga_na_extremidade_mais_proxima():
    e = _viga_editada()
    assert e.alternar_rotula(0, 0.9) == "fim"             # clique perto do fim da barra 1
    assert e.barras[0].rotula_fim is True
    e.alternar_rotula(0, 0.9)
    assert e.barras[0].rotula_fim is False


def test_estado_vira_projeto_e_volta_sem_perder_nada():
    e = _viga_editada()
    dados = estrutura_para_dict(e.para_estrutura())
    est = estrutura_de_dict(dados)
    volta = EstadoEditor.de_estrutura(est)
    assert volta.para_estrutura().barras == e.para_estrutura().barras
    assert [c["valor"] for c in volta.cargas] == [10]


def test_barra_nula_nao_e_criada():
    e = EstadoEditor()
    assert e.adicionar_barra((1, 1), (1, 1)) is False
    assert e.barras == []


def test_cliques_simulados_criam_barras_e_calculam():
    from editor import EditorGUI

    g = EditorGUI()

    def ev(x, y, button=1):
        return NS(inaxes=g.ax, xdata=x, ydata=y, button=button)

    def arrastar(a, b):
        g._on_press(ev(*a))
        g._on_motion(ev(*b))
        g._on_release(ev(*b))

    g._trocar_ferramenta("Barra")
    arrastar((0, 0), (2, 0))
    arrastar((2.1, 0.05), (4, 0))                       # começa perto de (2, 0): deve reaproveitar o nó
    assert [(b.inicio, b.fim) for b in g.est.barras] == [((0, 0), (2, 0)), ((2, 0), (4, 0))]

    # as janelinhas (menus) são substituídas por respostas prontas, como se o usuário preenchesse e desse OK
    g._trocar_ferramenta("Apoio")
    g._dados_apoio = lambda: {"tipo": "articulado", "direcao": "vertical", "rigidez": None}
    g._on_press(ev(0, 0))
    g._dados_apoio = lambda: {"tipo": "rolete", "direcao": "vertical", "rigidez": None}
    g._on_press(ev(4, 0))

    g._trocar_ferramenta("Carga")
    g._dados_carga_no = lambda: {"tipo": "concentrada", "valor": 10.0, "angulo": 270.0}
    g._on_press(ev(2, 0))

    g._calcular()
    assert "Cálculo feito" in g.msg.get_text()
    plt.close("all")


def test_calcular_com_erro_mostra_mensagem_e_nao_calcula():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (2, 0))
    g._calcular()                                       # sem apoios: erro de validação
    assert "Erro" in g.msg.get_text() or "apoio" in g.msg.get_text().lower()
    assert validar(g.est.para_estrutura())               # há problemas, e o cálculo foi barrado
    plt.close("all")


def test_ctrl_z_desfaz_a_ultima_acao():
    from editor import EditorGUI

    g = EditorGUI()
    g._trocar_ferramenta("Barra")
    g._on_press(NS(inaxes=g.ax, xdata=0, ydata=0, button=1))
    g._on_release(NS(inaxes=g.ax, xdata=2, ydata=0, button=1))
    assert len(g.est.barras) == 1
    g._on_key(NS(key="ctrl+z"))
    assert g.est.barras == []
    plt.close("all")


def test_painel_nao_tem_mais_campos_de_apoio_e_carga():
    """Esses valores agora são pedidos na janelinha, na hora de colocar o apoio ou a carga."""
    from editor import EditorGUI

    g = EditorGUI()
    for nome in ("tb_valor", "tb_angulo", "tb_k", "tb_caso", "radio_apoio", "radio_carga", "radio_dir"):
        assert not hasattr(g, nome)
    plt.close("all")


def test_carga_nodal_usa_os_valores_da_janelinha_e_cancelar_nao_coloca():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (2, 0))
    g.redesenhar()
    g._trocar_ferramenta("Carga")
    ev = NS(inaxes=g.ax, xdata=2, ydata=0, button=1)

    g._dados_carga_no = lambda: None                    # usuário cancelou a janelinha
    g._on_press(ev)
    assert g.est.cargas == []

    g._dados_carga_no = lambda: {"tipo": "momento", "valor": 7.5, "angulo": 270.0}    # a janelinha não pede caso
    g._on_press(ev)
    assert g.est.cargas == [{"tipo": "momento", "ponto": (2, 0), "valor": 7.5, "angulo": 270.0,
                             "caso": "Padrão"}]                                        # o editor usa o caso único
    plt.close("all")


def test_carga_distribuida_em_barra_pede_valor_e_direcao():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (4, 0))
    g.redesenhar()
    g._trocar_ferramenta("Carga")
    g._dados_carga_barra = lambda numero: {"tipo": "distribuida", "valor": -3.0, "referencia": "barra"}
    g._on_press(NS(inaxes=g.ax, xdata=2, ydata=0, button=1))     # meio da barra: longe dos nós
    assert g.est.cargas == [{"tipo": "distribuida", "barra": 1, "valor": -3.0, "referencia": "barra",
                             "caso": "Padrão"}]
    plt.close("all")


def test_apoio_livre_remove_e_mola_guarda_a_rigidez():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (2, 0))
    g.redesenhar()
    g._trocar_ferramenta("Apoio")
    ev = NS(inaxes=g.ax, xdata=0, ydata=0, button=1)
    g._dados_apoio = lambda: {"tipo": "mola", "direcao": "horizontal", "rigidez": 250.0}
    g._on_press(ev)
    apoio = g.est.apoios[(0, 0)]
    assert (apoio.tipo, apoio.direcao, apoio.rigidez) == ("mola", "horizontal", 250.0)
    g._dados_apoio = lambda: {"tipo": "livre", "direcao": "vertical", "rigidez": None}
    g._on_press(ev)
    assert (0, 0) not in g.est.apoios
    plt.close("all")


def _tk_raiz_ou_pular():
    """Cria uma raiz Tk escondida, ou pula o teste se o computador não tiver tela."""
    import pytest
    import tkinter as tk

    try:
        raiz = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela para criar janelas Tk")
    raiz.withdraw()
    return raiz


def test_janelinha_de_carga_nodal_devolve_os_valores_digitados():
    from dialogos import DialogoCargaNo
    from modelo import Unidades

    raiz = _tk_raiz_ou_pular()
    try:
        d = DialogoCargaNo(raiz, {"tipo": "concentrada", "valor": 10.0, "angulo": 270.0}, Unidades())
        assert not hasattr(d, "caso")                    # a janelinha não pergunta mais o caso de carga
        d.tipo.set("concentrada")
        d.valor.set("12,5")                              # vírgula é aceita
        d.angulo.set("180")
        d._ok()
        assert d.resultado == {"tipo": "concentrada", "valor": 12.5, "angulo": 180.0}
    finally:
        raiz.destroy()


def test_janelinha_rejeita_texto_que_nao_e_numero_e_momento_ignora_angulo():
    from dialogos import DialogoCargaNo
    from modelo import Unidades

    raiz = _tk_raiz_ou_pular()
    try:
        d = DialogoCargaNo(raiz, {"tipo": "concentrada", "valor": 10.0, "angulo": 270.0}, Unidades())
        d.valor.set("abc")
        d._ok()
        assert d.resultado is None and d.erro.get()      # continua aberta, com mensagem de erro
        d.valor.set("4")
        d.tipo.set("momento")
        d.angulo.set("lixo")                             # ignorado para momento
        d._ok()
        assert d.resultado["tipo"] == "momento" and d.resultado["valor"] == 4.0
    finally:
        raiz.destroy()


def test_janelinha_de_apoio_valida_a_rigidez_da_mola():
    from dialogos import DialogoApoio

    raiz = _tk_raiz_ou_pular()
    try:
        d = DialogoApoio(raiz, {"tipo": "articulado", "direcao": "vertical", "rigidez": None})
        d.tipo.set("mola")
        d.rigidez.set("0")
        d._ok()
        assert d.resultado is None and d.erro.get()      # rigidez deve ser positiva
        d.rigidez.set("500")
        d._ok()
        assert d.resultado == {"tipo": "mola", "direcao": "vertical", "rigidez": 500.0}
    finally:
        raiz.destroy()


def test_arrasto_de_no_mantem_a_estrutura_coerente():
    from editor import EditorGUI

    g = EditorGUI()
    for i in range(3):
        g.est.adicionar_barra((i * 2, 0), ((i + 1) * 2, 0))
    g.redesenhar()
    g._trocar_ferramenta("Mover")
    g._on_press(NS(inaxes=g.ax, xdata=2, ydata=0, button=1))
    for x in (2.5, 3, 3.5):
        g._on_motion(NS(inaxes=g.ax, xdata=x, ydata=0.5))
    g._on_release(NS(inaxes=g.ax, xdata=3.5, ydata=0.5, button=1))
    assert len(g.est.barras) == 3
    assert (3.5, 0.5) in g.est.pontos()
    plt.close("all")


# ---------------------------------------------------------------------------
# Painel, unidades, engaste e botões (regressões da última revisão)
# ---------------------------------------------------------------------------

def test_nao_ha_ferramenta_de_rotula_nem_campo_de_grade():
    import editor
    from editor import EditorGUI

    assert "Rótula" not in editor.FERRAMENTAS
    g = EditorGUI()
    for nome in ("tb_grade", "tb_unid", "tb_arq"):
        assert not hasattr(g, nome)
    assert g.est.grade == editor.GRADE_PADRAO               # encaixe com passo fixo
    plt.close("all")


def test_lista_de_unidades_tem_combinacoes_e_aplica_a_escolhida():
    import editor
    from editor import EditorGUI

    assert ("kN", "m") in editor.COMBINACOES_UNIDADES and ("kgf", "cm") in editor.COMBINACOES_UNIDADES
    assert len(set(editor.COMBINACOES_UNIDADES)) == len(editor.COMBINACOES_UNIDADES)    # sem repetidas
    g = EditorGUI()
    g.unidades_texto = "N e cm"
    g._aplicar_configuracoes()
    assert (g.est.unidades.forca, g.est.unidades.comprimento) == ("N", "cm")
    assert g.est.unidades.momento == "N·cm"
    g.unidades_texto = "texto sem o formato"                # formato errado: mantém as anteriores
    g._aplicar_configuracoes()
    assert (g.est.unidades.forca, g.est.unidades.comprimento) == ("N", "cm")
    plt.close("all")


def test_engaste_acompanha_a_direcao_das_barras():
    from visual import direcao_externa

    balanco = [((0, 0), (3, 0))]                              # barra para a direita: parede à esquerda
    assert direcao_externa((0, 0), balanco) == (-1.0, 0.0)
    coluna = [((0, 0), (0, 3))]                               # barra para cima: parede embaixo
    assert direcao_externa((0, 0), coluna) == (0.0, -1.0)
    canto = [((0, 0), (3, 0)), ((0, 0), (0, 3))]              # canto: empate resolve para baixo
    assert direcao_externa((0, 0), canto) == (0.0, -1.0)
    assert direcao_externa((5, 5), balanco) == (0.0, -1.0)    # nó sem barras: padrão para baixo


def test_botoes_do_painel_funcionam_com_o_tk_de_verdade(tmp_path):
    """Regressão: botões não guardados em variável deixavam de responder (Calcular, Salvar...)."""
    import os
    import subprocess

    import pytest

    projeto = tmp_path / "teste.json"
    script = f"""
import sys, tkinter
try:
    import editor
    g = editor.EditorGUI()
except tkinter.TclError:
    sys.exit(77)
from modelo import Apoio
import matplotlib.pyplot as plt
e = g.est
e.adicionar_barra((0, 0), (2, 0)); e.adicionar_barra((2, 0), (4, 0))
e.definir_apoio((0, 0), Apoio("articulado")); e.definir_apoio((4, 0), Apoio("rolete"))
e.adicionar_carga({{"tipo": "concentrada", "ponto": (2, 0), "valor": 10, "angulo": 270, "caso": "Padrao"}})
g.redesenhar()
janela = g._janela_tk()
g.arquivo = r"{projeto}"
g.fig.canvas.manager.show()                               # sem isso a janela fica escondida e nada está "visível"
for _ in range(8): janela.update()
painel_antes = bool(g._painel.winfo_ismapped())
g._botoes_acao["Calcular"].invoke()
for _ in range(8): janela.update()
calculou = g._quadro_resultados is not None
# os resultados ficam na MESMA janela: uma só figura do pyplot, e o painel do editor sai de cena
visivel = plt.get_fignums() == [1] and painel_antes and not g._painel.winfo_ismapped()
g._botao_voltar.invoke()                                  # "Voltar ao cálculo"
for _ in range(5): janela.update()                        # o Tk só mostra o painel depois de processar eventos
voltou =(g._quadro_resultados is None and bool(g._painel.winfo_ismapped()) and len(g.est.barras) == 2
          and len(g.est.apoios) == 2 and len(g.est.cargas) == 1)
g._botoes_acao["Salvar"].invoke()
g._botoes_acao["Limpar"].invoke()
limpou = g.est.barras == []
g._botoes_acao["Abrir"].invoke()
abriu = len(g.est.barras) == 2
print("calculou", calculou, "mesma_janela", visivel, "voltou", voltou, "limpou", limpou, "abriu", abriu)
"""
    ambiente = {**os.environ, "MPLBACKEND": "TkAgg"}
    pasta = Path(__file__).resolve().parents[1]
    resultado = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                               env=ambiente, cwd=pasta, timeout=120)
    if resultado.returncode == 77:
        pytest.skip("sem tela para abrir o editor com o Tk")
    assert resultado.returncode == 0, resultado.stderr
    assert "calculou True mesma_janela True voltou True limpou True abriu True" in resultado.stdout


# ---------------------------------------------------------------------------
# Apagar cargas e destaque amarelo dos nós sem apoio
# ---------------------------------------------------------------------------

def _editor_com_viga_carregada():
    """Editor (sem Tk) com uma viga de 4 m com 3 nós, apoios e as três famílias de carga."""
    from editor import EditorGUI

    g = EditorGUI()
    e = g.est
    e.adicionar_barra((0, 0), (2, 0))
    e.adicionar_barra((2, 0), (4, 0))
    from modelo import Apoio
    e.definir_apoio((0, 0), Apoio("articulado"))
    e.definir_apoio((4, 0), Apoio("rolete", direcao="vertical"))
    g.redesenhar()
    g._trocar_ferramenta("Apagar")
    return g


def _clicar(g, x, y):
    g._on_press(NS(inaxes=g.ax, xdata=x, ydata=y, button=1))


def test_apagar_remove_so_a_forca_clicada_no_corpo_da_seta():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "concentrada", "ponto": (2, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    g.est.adicionar_carga({"tipo": "momento", "ponto": (0, 0), "valor": 4, "angulo": 270, "caso": "Padrão"})
    g.redesenhar()
    h = 0.04 * g._ext
    _clicar(g, 2.0, 1.4 * h)                              # no corpo da seta, longe do nó e das barras
    assert [c["tipo"] for c in g.est.cargas] == ["momento"]
    assert "apagada" in g.msg.get_text() and "Força" in g.msg.get_text()
    assert len(g.est.barras) == 2 and len(g.est.apoios) == 2          # nada além da carga sumiu
    plt.close("all")


def test_apagar_remove_o_momento_clicando_no_arco():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "momento", "ponto": (2, 0), "valor": 4, "angulo": 270, "caso": "Padrão"})
    g.redesenhar()
    raio = 1.6 * 0.04 * g._ext
    _clicar(g, 2.0, raio)                                  # em cima do arco, acima do nó
    assert g.est.cargas == []
    assert "Momento" in g.msg.get_text()
    plt.close("all")


def test_apagar_remove_a_carga_distribuida_clicando_na_faixa_das_setas():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "distribuida", "barra": 1, "valor": -5, "referencia": "vertical",
                           "caso": "Padrão"})
    g.est.adicionar_carga({"tipo": "distribuida", "barra": 2, "valor": -3, "referencia": "vertical",
                           "caso": "Padrão"})
    g.redesenhar()
    h = 0.04 * g._ext
    _clicar(g, 3.0, 1.2 * h)                               # faixa da barra 2
    assert [c["barra"] for c in g.est.cargas] == [1]        # só a da barra 2 foi apagada
    assert len(g.est.barras) == 2
    plt.close("all")


def test_clicar_na_barra_apaga_a_barra_mesmo_com_carga_distribuida():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "distribuida", "barra": 1, "valor": -5, "referencia": "vertical",
                           "caso": "Padrão"})
    g.redesenhar()
    _clicar(g, 1.0, 0.0)                                   # sobre a barra 1
    assert len(g.est.barras) == 1
    assert g.est.cargas == []                              # a carga da barra apagada some junto
    plt.close("all")


def test_clicar_no_no_apaga_apoio_e_cargas_do_no_e_avisa_o_que_foi():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "concentrada", "ponto": (0, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    g.redesenhar()
    _clicar(g, 0.0, 0.0)
    assert (0, 0) not in g.est.apoios and g.est.cargas == []
    assert "apoio" in g.msg.get_text() and "carga" in g.msg.get_text()
    _clicar(g, 0.0, 0.0)                                   # nó agora vazio: orienta em vez de apagar a barra
    assert len(g.est.barras) == 2 and "não tem apoio nem cargas" in g.msg.get_text()
    plt.close("all")


def test_apagar_carga_pode_ser_desfeito_com_ctrl_z():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "concentrada", "ponto": (2, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    g.redesenhar()
    _clicar(g, 2.0, 1.4 * 0.04 * g._ext)
    assert g.est.cargas == []
    g._on_key(NS(key="ctrl+z"))
    assert len(g.est.cargas) == 1 and g.est.cargas[0]["valor"] == 10
    plt.close("all")


def test_clique_longe_de_tudo_nao_apaga_nada():
    g = _editor_com_viga_carregada()
    g.est.adicionar_carga({"tipo": "concentrada", "ponto": (2, 0), "valor": 10, "angulo": 270, "caso": "Padrão"})
    g.redesenhar()
    _clicar(g, 3.0, 2.5)
    assert len(g.est.cargas) == 1 and len(g.est.barras) == 2
    assert "Nada aqui" in g.msg.get_text()
    plt.close("all")


def test_nos_sem_apoio_ficam_em_amarelo_e_o_titulo_avisa():
    from editor import EditorGUI
    from modelo import Apoio

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (2, 0))
    g.est.adicionar_barra((2, 0), (4, 0))
    g.redesenhar()
    assert g._nos_amarelos == [1, 2, 3]                    # sem apoio nenhum: todos
    assert "Falta apoio" in g.ax.get_title(loc="left") and "N1" in g.ax.get_title(loc="left")

    g.est.definir_apoio((0, 0), Apoio("articulado"))
    g.redesenhar()
    assert g._nos_amarelos == [2, 3]                       # o articulado gira: faltam os outros

    g.est.definir_apoio((4, 0), Apoio("rolete", direcao="vertical"))
    g.redesenhar()
    assert g._nos_amarelos == []                           # estável: sem destaque
    assert "Falta apoio" not in g.ax.get_title(loc="left")
    plt.close("all")


def test_o_destaque_some_ao_colocar_o_apoio_pela_ferramenta_e_volta_ao_desfazer():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (4, 0))
    g.redesenhar()
    assert g._nos_amarelos == [1, 2]
    g._trocar_ferramenta("Apoio")
    g._dados_apoio = lambda: {"tipo": "fixo", "direcao": "vertical", "rigidez": None}
    _clicar(g, 0.0, 0.0)                                   # engaste: estabiliza sozinho
    assert g._nos_amarelos == []
    g._on_key(NS(key="ctrl+z"))
    assert g._nos_amarelos == [1, 2]
    plt.close("all")


def test_calcular_sem_apoio_nomeia_os_nos_em_amarelo_na_mensagem():
    from editor import EditorGUI

    g = EditorGUI()
    g.est.adicionar_barra((0, 0), (2, 0))
    g.est.adicionar_barra((2, 0), (4, 0))
    g._calcular()
    texto = g.msg.get_text()
    assert "Não dá para calcular" in texto and "N1" in texto and "N3" in texto and "amarelo" in texto
    plt.close("all")
