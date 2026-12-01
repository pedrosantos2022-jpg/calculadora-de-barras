"""
Um teste por item do catálogo de falhas (G = geometria, A = apoios, C = cargas, M = material).

Cada teste confere o nível (erro ou aviso) e uma palavra-chave da mensagem.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modelo import Apoio, Barra, Carga, Estrutura, Propriedades  # noqa: E402
from validacao import validar  # noqa: E402


def _viga_base(**kwargs):
    """Viga de duas barras com apoios e carga válidos; campos podem ser trocados por kwargs."""
    dados = dict(
        barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 3: Apoio("rolete")},
        cargas=[Carga("concentrada", no=2, valor=-10)],
        propriedades=Propriedades(),
    )
    dados.update(kwargs)
    return Estrutura(**dados)


def _achados(problemas, nivel):
    """Mensagens do nível pedido, em minúsculas, para checagem por palavra-chave."""
    return [p.mensagem.lower() for p in problemas if p.nivel == nivel]


def test_base_valida_sem_problemas():
    assert validar(_viga_base()) == []


# ----- Geometria -----

def test_G1_inicio_e_fim_coincidentes_gera_erro():
    est = _viga_base(barras=[Barra((0, 0), (0, 0)), Barra((0, 0), (4, 0))])
    assert any("coincidentes" in m for m in _achados(validar(est), "erro"))


def test_G1_quase_coincidentes_tambem_geram_erro():
    est = _viga_base(barras=[Barra((0, 0), (1e-9, 0)), Barra((0, 0), (4, 0))])
    assert any("coincidentes" in m for m in _achados(validar(est), "erro"))


def test_G2_barra_repetida_gera_erro():
    est = _viga_base(barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (0, 0))])
    assert any("repete" in m for m in _achados(validar(est), "erro"))


def test_G3_ponto_muito_proximo_e_unido_com_aviso():
    est = _viga_base(barras=[Barra((0, 0), (2, 0)), Barra((2 + 1e-7, 0), (4, 0))])
    assert any("unido" in m for m in _achados(validar(est), "aviso"))


def test_G4_estrutura_desconectada_gera_erro():
    est = _viga_base(barras=[Barra((0, 0), (2, 0)), Barra((10, 0), (12, 0))],
                     apoios={1: Apoio("articulado"), 3: Apoio("rolete")})
    assert any("desconectadas" in m for m in _achados(validar(est), "erro"))


def test_G5_barras_que_se_cruzam_geram_aviso():
    est = _viga_base(barras=[Barra((0, 0), (4, 4)), Barra((0, 4), (4, 0))],
                     apoios={1: Apoio("articulado"), 2: Apoio("rolete")})
    assert any("se cruzam" in m for m in _achados(validar(est), "aviso"))


def test_G6_no_sobre_barra_nao_dividida_gera_aviso():
    est = _viga_base(barras=[Barra((0, 0), (4, 0)), Barra((2, 0), (2, 3))],
                     apoios={1: Apoio("articulado"), 2: Apoio("rolete")})
    assert any("não foi dividida" in m or "nao foi dividida" in m for m in _achados(validar(est), "aviso"))


def test_G7_coordenada_nan_gera_erro():
    est = _viga_base(barras=[Barra((float("nan"), 0), (2, 0)), Barra((2, 0), (4, 0))])
    assert any("não é um número" in m for m in _achados(validar(est), "erro"))


def test_G8_escalas_muito_diferentes_geram_aviso():
    # barra de 1 cm ao lado de uma de 1 km: acima da tolerância, então não é unida
    est = _viga_base(barras=[Barra((0, 0), (1e-2, 0)), Barra((1e-2, 0), (1e3, 0))])
    assert any("comprimentos muito diferentes" in m for m in _achados(validar(est), "aviso"))


# ----- Apoios -----

def test_A1_sem_apoios_gera_erro():
    est = _viga_base(apoios={})
    assert any("nenhum apoio" in m for m in _achados(validar(est), "erro"))


def test_A2_menos_de_tres_restricoes_gera_erro():
    est = _viga_base(apoios={1: Apoio("rolete")})
    assert any("pelo menos 3" in m for m in _achados(validar(est), "erro"))


def test_A5_mola_com_rigidez_nao_positiva_gera_erro():
    est = _viga_base(apoios={1: Apoio("articulado"), 3: Apoio("mola", direcao="vertical", rigidez=0)})
    assert any("rigidez" in m for m in _achados(validar(est), "erro"))


def test_A6_direcao_invalida_gera_erro():
    est = _viga_base(apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="diagonal")})
    assert any("direção inválida" in m for m in _achados(validar(est), "erro"))


def test_apoio_em_no_inexistente_gera_erro():
    est = _viga_base(apoios={1: Apoio("articulado"), 3: Apoio("rolete"), 99: Apoio("fixo")})
    assert any("não existe" in m for m in _achados(validar(est), "erro"))


# ----- Cargas -----

def test_C1_carga_em_no_inexistente_gera_erro():
    est = _viga_base(cargas=[Carga("concentrada", no=99, valor=-10)])
    assert any("não existe" in m for m in _achados(validar(est), "erro"))


def test_C1_carga_em_barra_inexistente_gera_erro():
    est = _viga_base(cargas=[Carga("distribuida", barra=5, valor=-2)])
    assert any("inexistente" in m for m in _achados(validar(est), "erro"))


def test_C2_sem_cargas_gera_aviso():
    est = _viga_base(cargas=[])
    assert any("nenhuma carga" in m for m in _achados(validar(est), "aviso"))


def test_C3_carga_zero_gera_aviso():
    est = _viga_base(cargas=[Carga("concentrada", no=2, valor=0)])
    assert any("valor zero" in m for m in _achados(validar(est), "aviso"))


def test_C3_carga_nan_gera_erro():
    est = _viga_base(cargas=[Carga("concentrada", no=2, valor=float("nan"))])
    assert any("valor não é" in m for m in _achados(validar(est), "erro"))


# ----- Material -----

def test_M1_propriedade_nao_positiva_gera_erro():
    est = _viga_base(propriedades=Propriedades(E=0))
    assert any("propriedade e" in m for m in _achados(validar(est), "erro"))


def test_sem_barras_gera_erro():
    est = Estrutura(barras=[], apoios={1: Apoio("articulado")}, cargas=[])
    assert any("pelo menos uma barra" in m for m in _achados(validar(est), "erro"))


# ----- Novas verificações: propriedades por barra e direções de restrição -----

def test_EA_propria_negativa_gera_erro():
    est = _viga_base(barras=[Barra((0, 0), (2, 0), EA=-1.0), Barra((2, 0), (4, 0))])
    assert any("ea própria" in m for m in _achados(validar(est), "erro"))   # _achados devolve em minúsculas


def test_sem_apoio_horizontal_gera_erro_especifico():
    """Três restrições, mas todas verticais: nada impede o deslizamento em x."""
    est = _viga_base(barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
                     apoios={1: Apoio("rolete", direcao="vertical"), 2: Apoio("rolete", direcao="vertical"),
                             3: Apoio("mola", direcao="vertical", rigidez=10)})
    assert any("horizontal" in m for m in _achados(validar(est), "erro"))


def test_sem_apoio_vertical_gera_erro_especifico():
    est = _viga_base(barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
                     apoios={1: Apoio("rolete", direcao="horizontal"), 2: Apoio("rolete", direcao="horizontal"),
                             3: Apoio("mola", direcao="horizontal", rigidez=10)})
    assert any("vertical" in m for m in _achados(validar(est), "erro"))
