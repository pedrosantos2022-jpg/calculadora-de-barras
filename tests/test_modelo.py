"""
Testes do núcleo de cálculo: casos com solução analítica e verificação de equilíbrio.

Rodar na pasta do projeto:  pytest -q
"""

import math
import sys
from pathlib import Path

import pytest

# Permite importar os módulos da pasta do projeto quando o pytest roda de outra pasta
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exemplos import EXEMPLOS, balanco, viga_biapoiada_central, viga_distribuida  # noqa: E402
from modelo import (  # noqa: E402
    Propriedades,
    Unidades,
    Apoio,
    Barra,
    Carga,
    ErroCalculo,
    Estrutura,
    calcular,
    estrutura_de_dict,
    estrutura_para_dict,
)


def _barras_viga():
    """Viga de 4 m dividida em duas barras, com o nó central no meio."""
    return [Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))]


# ---------------------------------------------------------------------------
# Casos analíticos
# ---------------------------------------------------------------------------

def test_viga_biapoiada_carga_central():
    """Teórico: R = P/2 = 5 em cada apoio; M máximo = P·L/4 = 10."""
    res = calcular(viga_biapoiada_central())
    assert abs(abs(res.reacoes[1]["Fy"]) - 5) < 1e-6
    assert abs(abs(res.reacoes[3]["Fy"]) - 5) < 1e-6
    assert abs(res.maximos["M"] - 10) < 1e-6
    assert res.equilibrio["ok"]


def test_viga_biapoiada_carga_distribuida():
    """Teórico: R = q·L/2 = 10 em cada apoio; M máximo = q·L²/8 = 10 (q = 5 kN/m, L = 4 m)."""
    res = calcular(viga_distribuida())
    assert abs(abs(res.reacoes[1]["Fy"]) - 10) < 1e-6
    assert abs(abs(res.reacoes[3]["Fy"]) - 10) < 1e-6
    assert abs(res.maximos["M"] - 10) < 1e-6
    assert res.equilibrio["ok"]


def test_balanco_carga_na_ponta():
    """Teórico: R = P = 10; momento no engaste P·L = 20."""
    res = calcular(balanco())
    assert abs(abs(res.reacoes[1]["Fy"]) - 10) < 1e-6
    assert abs(abs(res.reacoes[1]["Tz"]) - 20) < 1e-6
    assert res.equilibrio["ok"]


def test_momento_aplicado_respeita_equilibrio():
    """Momento Tz aplicado em nó interno deve ser equilibrado pelas reações."""
    est = Estrutura(_barras_viga(), {1: Apoio("articulado"), 3: Apoio("rolete")},
                    [Carga("momento", no=2, valor=5)])
    assert calcular(est).equilibrio["ok"]


def test_carga_perpendicular_respeita_equilibrio():
    """Carga distribuída perpendicular à barra precisa fechar o equilíbrio."""
    est = Estrutura(_barras_viga(), {1: Apoio("articulado"), 3: Apoio("rolete")},
                    [Carga("distribuida", barra=1, valor=-5, referencia="barra")])
    assert calcular(est).equilibrio["ok"]


def test_triangulo_com_mola_e_cargas_combinadas():
    """Triângulo fechado com mola, carga e momento: deve calcular e fechar o equilíbrio."""
    res = calcular(EXEMPLOS["Triângulo com mola e momento"]())
    assert res.equilibrio["ok"]


def test_portico_calcula_e_fecha_equilibrio():
    res = calcular(EXEMPLOS["Pórtico retangular"]())
    assert res.equilibrio["ok"]


# ---------------------------------------------------------------------------
# Falhas tratadas no cálculo
# ---------------------------------------------------------------------------

def test_mecanismo_com_restricoes_suficientes_gera_erro_amigavel():
    """Três restrições bem somadas, mas mal posicionadas: a viga pode girar em torno do nó central.

    Roletes horizontais nas pontas impedem só o deslocamento em x; a mola vertical
    no centro impede só y ali. A viga ainda gira, então é um mecanismo.
    """
    est = Estrutura(
        barras=[Barra((0, 0), (4, 0)), Barra((4, 0), (8, 0))],
        apoios={1: Apoio("rolete", direcao="horizontal"),
                3: Apoio("rolete", direcao="horizontal"),
                2: Apoio("mola", direcao="vertical", rigidez=10)},
        cargas=[Carga("concentrada", no=1, valor=-10)],
    )
    with pytest.raises(ErroCalculo, match="instável"):
        calcular(est)


def test_estrutura_sem_apoios_nao_calcula():
    est = Estrutura(_barras_viga(), {}, [Carga("concentrada", no=2, valor=-10)])
    with pytest.raises(ErroCalculo, match="Nenhum apoio"):
        calcular(est)


def test_nos_quase_coincidentes_sao_unidos():
    """Dois pontos a 1e-9 um do outro são o mesmo nó: a estrutura continua conectada."""
    est = Estrutura(
        [Barra((0, 0), (2, 0)), Barra((2 + 1e-9, 0), (4, 0))],
        {1: Apoio("articulado"), 3: Apoio("rolete")},
        [Carga("concentrada", no=2, valor=-10)],
    )
    res = calcular(est)
    assert res.equilibrio["ok"]
    assert len(res.coords) == 3                       # 3 nós, não 4


# ---------------------------------------------------------------------------
# Projeto JSON (ida e volta)
# ---------------------------------------------------------------------------

def test_projeto_ida_e_volta_preserva_os_dados():
    est = EXEMPLOS["Triângulo com mola e momento"]()
    dados = estrutura_para_dict(est)
    assert estrutura_para_dict(estrutura_de_dict(dados)) == dados


@pytest.mark.parametrize("dados", [
    [],                                               # não é objeto
    {"barras": [{"inicio": [0], "fim": [1, 2]}]},     # ponto com uma coordenada só
    {"barras": [{"inicio": ["a", 0], "fim": [1, 2]}]},  # coordenada não numérica
    {"cargas": [{"tipo": "concentrada", "campo_inexistente": 1}]},  # campo desconhecido
])
def test_projeto_invalido_gera_valueerror(dados):
    with pytest.raises(ValueError):
        estrutura_de_dict(dados)


# ---------------------------------------------------------------------------
# Esforço normal nulo e deslocamentos (regressões de bugs encontrados na revisão)
# ---------------------------------------------------------------------------

def test_normal_e_zero_exato_em_viga_biapoiada():
    """Viga sem esforço axial: a normal deve ser exatamente zero (sem ruído numérico)."""
    res = calcular(viga_biapoiada_central())
    assert res.maximos["N"] == 0.0
    for dados in res.barras.values():
        assert all(v == 0.0 for v in dados["N"])


def test_flecha_da_ponta_do_balanco_bate_com_a_teoria():
    """Teórico: flecha na ponta = P·L³/(3·E·I) = 10·8/(3·2100) = 0,0127 m (com E·I = 2100)."""
    res = calcular(balanco())
    assert abs(abs(res.deslocamentos[2]["uy"]) - 10 * 8 / (3 * 2100)) < 1e-6


# ---------------------------------------------------------------------------
# Convenção de sinais de engenharia (saída já convertida)
# ---------------------------------------------------------------------------

def test_sinais_da_viga_central():
    """Reações para cima (+5); cortante +5 no apoio esquerdo; flexão +10 no meio (tração embaixo)."""
    res = calcular(viga_biapoiada_central())
    assert abs(res.reacoes[1]["Fy"] - 5) < 1e-6
    assert abs(res.reacoes[3]["Fy"] - 5) < 1e-6
    assert abs(res.barras[1]["Q"][0] - 5) < 1e-6
    assert abs(res.barras[1]["M"][-1] - 10) < 1e-6          # ponta da barra 1 = meio da viga
    assert res.barras[1]["M"][0] == 0.0


def test_sinais_do_balanco():
    """Engaste: reação +10 (para cima) e momento −20 (hogging). Ponta desce: deslocamento negativo."""
    res = calcular(balanco())
    assert abs(res.reacoes[1]["Fy"] - 10) < 1e-6
    assert abs(res.barras[1]["M"][0] + 20) < 1e-6
    assert res.deslocamentos[2]["uy"] < 0


def test_viga_engastada_dos_dois_lados_carga_uniforme():
    """Teórico (q = −5, L = 4): M nas extremidades = −qL²/12 = −6,67; no meio = +qL²/24 = +3,33; R = qL/2 = 10."""
    est = Estrutura(
        barras=[Barra((0, 0), (4, 0))],
        apoios={1: Apoio("fixo"), 2: Apoio("fixo")},
        cargas=[Carga("distribuida", barra=1, valor=-5, referencia="vertical")],
    )
    res = calcular(est)
    assert abs(res.reacoes[1]["Fy"] - 10) < 1e-6
    assert abs(res.barras[1]["M"][0] + 5 * 16 / 12) < 1e-3
    assert abs(res.barras[1]["M"][len(res.barras[1]["M"]) // 2] - 5 * 16 / 24) < 1e-2
    assert res.equilibrio["ok"]


def test_rotula_na_extremidade_zera_o_momento_ali():
    """Viga de duas barras com rótula no fim da barra 1 (nó 2): momento zero ali."""
    est = Estrutura(
        barras=[Barra((0, 0), (2, 0), rotula_fim=True), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 2: Apoio("rolete"), 3: Apoio("rolete")},
        cargas=[Carga("distribuida", barra=1, valor=-5, referencia="vertical")],
    )
    res = calcular(est)
    assert abs(res.barras[1]["M"][-1]) < 1e-6
    assert res.equilibrio["ok"]


def test_combinacao_e_superposicao_linear():
    """Dois casos: a combinação 1,5·A + 0·B deve dar 1,5 vezes o resultado do caso A sozinho."""
    base = viga_biapoiada_central()
    caso_a = Carga("concentrada", no=2, valor=10, angulo=270, caso="A")
    caso_b = Carga("concentrada", no=2, valor=3, angulo=270, caso="B")
    est = Estrutura(barras=base.barras, apoios=base.apoios, cargas=[caso_a, caso_b],
                    combinacao={"A": 1.5, "B": 0.0})
    res = calcular(est)
    assert abs(res.reacoes[1]["Fy"] - 1.5 * 5) < 1e-6
    assert abs(res.barras[1]["M"][-1] - 1.5 * 10) < 1e-6
    assert res.equilibrio["ok"]


def test_projeto_guarda_rotulas_EA_EI_unidades_e_combinacao():
    est = Estrutura(
        barras=[Barra((0, 0), (2, 0), EA=1e5, EI=2e3, rotula_inicio=True), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 3: Apoio("rolete")},
        cargas=[Carga("concentrada", no=2, valor=10, angulo=270, caso="Sobrecarga")],
        unidades=Unidades(forca="N", comprimento="cm"),
        combinacao={"Sobrecarga": 1.4},
    )
    ida = estrutura_para_dict(estrutura_de_dict(estrutura_para_dict(est)))
    assert ida == estrutura_para_dict(est)
    volta = estrutura_de_dict(estrutura_para_dict(est))
    assert volta.barras[0].EA == 1e5 and volta.barras[0].rotula_inicio is True
    assert volta.unidades.momento == "N·cm"
    assert volta.combinacao == {"Sobrecarga": 1.4}


# ---------------------------------------------------------------------------
# Esforço normal: regressões (mola que travava a outra direção) e equilíbrio dos nós
# ---------------------------------------------------------------------------

def _forcas_nos(est, res):
    """Soma, em cada nó, as forças das barras (N e Q nas pontas), as reações e as cargas concentradas.

    Verificação INDEPENDENTE de N e Q: com a convenção do programa (N: tração positiva;
    Q: positivo quando a reação do apoio esquerdo da barra sobe), a soma em cada nó deve ser zero.
    Força da barra sobre o nó inicial: N·e − Q·n; sobre o nó final: −N·e + Q·n.
    """
    import math

    soma = {no: [0.0, 0.0] for no in res.coords}
    for i, (a, b) in enumerate(res.pares, start=1):
        d = res.barras[i]
        (xa, ya), (xb, yb) = res.coords[a], res.coords[b]
        comp = math.hypot(xb - xa, yb - ya)
        e = ((xb - xa) / comp, (yb - ya) / comp)            # direção da barra
        n = (-e[1], e[0])                                    # normal à barra
        n0, q0, n1, q1 = d["N"][0], d["Q"][0], d["N"][-1], d["Q"][-1]
        soma[a][0] += n0 * e[0] - q0 * n[0]
        soma[a][1] += n0 * e[1] - q0 * n[1]
        soma[b][0] += -n1 * e[0] + q1 * n[0]
        soma[b][1] += -n1 * e[1] + q1 * n[1]
    for no, r in res.reacoes.items():
        soma[no][0] += r["Fx"]
        soma[no][1] += r["Fy"]
    for c in est.cargas:
        if c.tipo == "concentrada":
            rad = math.radians(c.angulo)
            soma[c.no][0] += c.valor * math.cos(rad)
            soma[c.no][1] += c.valor * math.sin(rad)
    return soma


@pytest.mark.parametrize("nome", ["Viga biapoiada com carga central", "Viga em balanço", "Pórtico retangular",
                                  "Triângulo com mola e momento"])
def test_equilibrio_de_cada_no_com_os_esforcos_das_barras(nome):
    est = EXEMPLOS[nome]()
    res = calcular(est)
    for no, (fx, fy) in _forcas_nos(est, res).items():
        assert abs(fx) < 1e-6 and abs(fy) < 1e-6, f"nó {no} fora de equilíbrio: ({fx}, {fy})"


def test_mola_horizontal_nao_segura_a_direcao_vertical():
    """Regressão: sem roll=True o anastruct prendia rigidamente a outra translação da mola."""
    est = Estrutura(
        barras=[Barra((0, 0), (2, 0))],
        apoios={1: Apoio("fixo"), 2: Apoio("mola", direcao="horizontal", rigidez=1000)},
        cargas=[Carga("concentrada", no=2, valor=10, angulo=270)],
        propriedades=Propriedades(E=2.1e8, A=1e-3, I=1e-5),
    )
    res = calcular(est)
    assert abs(res.reacoes[2]["Fy"]) < 1e-9                  # a mola horizontal não tem reação vertical
    # a ponta desce livremente: flecha de balanço P·L³/(3·E·I) = 10·8/(3·2100)
    assert abs(res.deslocamentos[2]["uy"] + 10 * 8 / (3 * 2100)) < 1e-6


def test_barra_vertical_do_triangulo_recebe_a_carga_como_normal():
    """No exemplo do triângulo, os 10 kN no vértice descem pela barra vertical: N ≈ −10 (compressão)."""
    res = calcular(EXEMPLOS["Triângulo com mola e momento"]())
    assert res.barras[3]["N"][0] < -9.5
    assert res.maximos["N"] > 9.5


def test_carga_horizontal_gera_normal_so_no_trecho_entre_o_apoio_e_a_carga():
    """Articulado à esquerda, rolete vertical à direita e 10 kN horizontal no meio: B1 traciona 10, B2 zero."""
    est = Estrutura(
        barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")},
        cargas=[Carga("concentrada", no=2, valor=10, angulo=0)],
    )
    res = calcular(est)
    assert abs(res.barras[1]["N"][0] - 10) < 1e-6
    assert res.barras[2]["N"][0] == 0.0


def test_trelica_triangular_tem_normal_proxima_da_solucao_de_articulacoes():
    """Triângulo (4 m de base, 2 m de altura), 10 kN no vértice. Articulações ideais: banzo +5 e inclinadas −7,07.

    Com ligações rígidas o resultado difere pouco, então a tolerância é de 5 %.
    """
    est = Estrutura(
        barras=[Barra((0, 0), (4, 0)), Barra((4, 0), (2, 2)), Barra((2, 2), (0, 0))],
        apoios={1: Apoio("articulado"), 2: Apoio("rolete", direcao="vertical")},
        cargas=[Carga("concentrada", no=3, valor=10, angulo=270)],
    )
    res = calcular(est)
    assert abs(res.barras[1]["N"][0] - 5) < 0.25
    assert abs(res.barras[2]["N"][0] + 7.07) < 0.36
    assert abs(res.barras[3]["N"][0] + 7.07) < 0.36
