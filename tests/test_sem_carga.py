"""
Estrutura sem carga: o anastruct se recusa a resolver ("There are no forces on the structure"),
mas a validação só avisa "resultados serão zero". O cálculo deve devolver zeros exatos.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modelo import Apoio, Barra, Carga, ErroCalculo, Estrutura, calcular  # noqa: E402

BARRAS = [Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))]
APOIOS_ESTAVEIS = {1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")}


@pytest.mark.parametrize("cargas", [
    [],                                                                   # nenhuma carga
    [Carga("concentrada", no=2, valor=0, angulo=270)],                    # carga de valor zero
    [Carga("momento", no=2, valor=0), Carga("distribuida", barra=1, valor=0)],
])
def test_sem_carga_efetiva_devolve_resultados_zerados_e_equilibrio_ok(cargas):
    res = calcular(Estrutura(barras=BARRAS, apoios=APOIOS_ESTAVEIS, cargas=cargas))
    assert all(float(v) == 0.0 for v in res.maximos.values())
    assert all(d["ux"] == 0.0 and d["uy"] == 0.0 for d in res.deslocamentos.values())
    assert res.equilibrio["ok"]


def test_sem_carga_mas_instavel_continua_dando_erro_de_mecanismo():
    est = Estrutura(barras=BARRAS, apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="horizontal")})
    with pytest.raises(ErroCalculo, match="instável"):
        calcular(est)


def test_uma_carga_real_depois_continua_funcionando_normalmente():
    est = Estrutura(barras=BARRAS, apoios=APOIOS_ESTAVEIS, cargas=[Carga("concentrada", no=2, valor=10, angulo=270)])
    res = calcular(est)
    assert res.maximos["M"] == pytest.approx(10.0)
