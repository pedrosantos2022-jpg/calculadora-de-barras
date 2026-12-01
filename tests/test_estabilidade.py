"""
Testes da detecção de nós sem apoio (os que o editor destaca em amarelo).

O critério é o do próprio anastruct (autovalor da rigidez reduzida <= 1e-9). Para cada caso, o
teste também confere com o solver real: estrutura instável só quando a lista não está vazia.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estabilidade import nos_sem_apoio, participacao_nos  # noqa: E402
from exemplos import EXEMPLOS  # noqa: E402
from modelo import Apoio, Barra, Carga, ErroCalculo, Estrutura, calcular  # noqa: E402


def _viga():
    """Viga de 4 m com três nós (N1, N2 e N3, em x = 0, 2 e 4)."""
    return [Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))]


def test_sem_nenhum_apoio_todos_os_nos_sao_destacados():
    assert nos_sem_apoio(Estrutura(barras=_viga())) == [1, 2, 3]


def test_so_um_articulado_destaca_os_nos_que_giram_e_nao_o_proprio_apoio():
    """A viga gira em torno do articulado: N1 não se move, N2 e N3 se movem."""
    est = Estrutura(barras=_viga(), apoios={1: Apoio("articulado")})
    assert nos_sem_apoio(est) == [2, 3]


def test_estrutura_estavel_nao_destaca_nada():
    est = Estrutura(barras=_viga(), apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")})
    assert nos_sem_apoio(est) == []
    assert participacao_nos(est) == {}


def test_engaste_sozinho_basta():
    assert nos_sem_apoio(Estrutura(barras=_viga(), apoios={1: Apoio("fixo")})) == []


def test_dois_roletes_verticais_destacam_o_unico_no_sem_apoio():
    """Eles só impedem y: a viga desliza em x. O nó sem apoio (N2) é o candidato a receber um."""
    est = Estrutura(barras=_viga(), apoios={1: Apoio("rolete", direcao="vertical"),
                                            3: Apoio("rolete", direcao="vertical")})
    assert nos_sem_apoio(est) == [2]


def test_quando_todos_ja_tem_apoio_mas_a_estrutura_e_instavel_destaca_os_que_se_movem():
    est = Estrutura(barras=[Barra((0, 0), (4, 0))],
                    apoios={1: Apoio("rolete", direcao="vertical"), 2: Apoio("rolete", direcao="vertical")})
    assert nos_sem_apoio(est) == [1, 2]


def test_parte_desconectada_sem_apoio_destaca_so_os_nos_dela():
    est = Estrutura(barras=[Barra((0, 0), (2, 0)), Barra((5, 0), (7, 0))], apoios={1: Apoio("fixo")})
    assert nos_sem_apoio(est) == [3, 4]


def test_mola_conta_como_restricao_so_na_sua_direcao():
    """Articulado + mola horizontal em N3: a viga ainda gira em torno do articulado (mola só em x)."""
    est = Estrutura(barras=_viga(), apoios={1: Apoio("articulado"),
                                            3: Apoio("mola", direcao="horizontal", rigidez=1000)})
    assert nos_sem_apoio(est) == [2]
    est.apoios[3] = Apoio("mola", direcao="vertical", rigidez=1000)     # com mola vertical, fica estável
    assert nos_sem_apoio(est) == []


def test_sem_barras_ou_com_dados_invalidos_devolve_lista_vazia_sem_erro():
    assert nos_sem_apoio(Estrutura()) == []
    # mola sem rigidez: a montagem do anastruct falha; a análise não pode propagar o erro
    est = Estrutura(barras=_viga(), apoios={1: Apoio("mola", direcao="vertical", rigidez=None)})
    assert nos_sem_apoio(est) == []


def test_tipo_de_apoio_desconhecido_e_ignorado_e_o_no_conta_como_sem_apoio_efetivo():
    est = Estrutura(barras=_viga(), apoios={1: Apoio("tipo_inexistente")})
    assert nos_sem_apoio(est) == [2, 3]          # N1 "tem apoio" na lista, então não é o candidato


@pytest.mark.parametrize("nome", list(EXEMPLOS))
def test_todos_os_exemplos_prontos_sao_estaveis(nome):
    assert nos_sem_apoio(EXEMPLOS[nome]()) == []


@pytest.mark.parametrize("apoios, destaca", [
    ({}, True),
    ({1: Apoio("articulado")}, True),
    ({1: Apoio("rolete", direcao="vertical"), 3: Apoio("rolete", direcao="vertical")}, True),
    ({1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")}, False),
    ({1: Apoio("fixo")}, False),
    ({3: Apoio("fixo")}, False),
])
def test_destaque_coincide_com_o_solver_real(apoios, destaca):
    """Há nós em amarelo exatamente quando o cálculo de verdade falharia por falta de apoio."""
    est = Estrutura(barras=_viga(), apoios=apoios, cargas=[Carga("concentrada", no=2, valor=10, angulo=270)])
    assert bool(nos_sem_apoio(est)) is destaca
    if destaca:
        with pytest.raises((ErroCalculo, AssertionError)):
            calcular(est)
    else:
        calcular(est)                                    # estável: calcula sem erro
