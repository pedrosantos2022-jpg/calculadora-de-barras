"""
Modelos prontos para carregar na interface.

Cada função devolve uma Estrutura nova. Os resultados esperados (teóricos)
estão no comentário, para conferência.
"""

from modelo import Apoio, Barra, Carga, Estrutura


def viga_biapoiada_central() -> Estrutura:
    """Viga de 4 m, apoio articulado e rolete nas pontas, carga de 10 kN para baixo no meio.

    Teórico: R = 5 kN em cada apoio; momento máximo P·L/4 = 10 kN·m no meio.
    """
    return Estrutura(
        barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")},
        cargas=[Carga("concentrada", no=2, valor=10, angulo=270)],
    )


def viga_distribuida() -> Estrutura:
    """Viga biapoiada de 4 m com carga uniforme de 5 kN/m para baixo.

    Teórico: R = q·L/2 = 10 kN em cada apoio; momento máximo q·L²/8 = 10 kN·m.
    """
    return Estrutura(
        barras=[Barra((0, 0), (2, 0)), Barra((2, 0), (4, 0))],
        apoios={1: Apoio("articulado"), 3: Apoio("rolete", direcao="vertical")},
        cargas=[
            Carga("distribuida", barra=1, valor=-5, referencia="vertical"),
            Carga("distribuida", barra=2, valor=-5, referencia="vertical"),
        ],
    )


def balanco() -> Estrutura:
    """Viga em balanço de 2 m, engastada à esquerda, com 10 kN para baixo na ponta.

    Teórico: R = 10 kN; momento no engaste P·L = 20 kN·m.
    """
    return Estrutura(
        barras=[Barra((0, 0), (2, 0))],
        apoios={1: Apoio("fixo")},
        cargas=[Carga("concentrada", no=2, valor=10, angulo=270)],
    )


def portico() -> Estrutura:
    """Pórtico retangular: duas colunas de 3 m e uma viga de 4 m, engastes na base e carga horizontal no topo."""
    return Estrutura(
        barras=[
            Barra((0, 0), (0, 3)),       # coluna esquerda
            Barra((0, 3), (4, 3)),       # viga
            Barra((4, 3), (4, 0)),       # coluna direita
        ],
        # numeração: nó 1 = (0,0); nó 2 = (0,3); nó 3 = (4,3); nó 4 = (4,0)
        apoios={1: Apoio("fixo"), 4: Apoio("fixo")},
        cargas=[Carga("concentrada", no=2, valor=5, angulo=0)],
    )


def treliça_triangular() -> Estrutura:
    """Triângulo fechado com articulado, rolete e mola, e um momento e uma carga no vértice.

    Serve para testar nós unidos em ciclo, mola e cargas combinadas.
    """
    return Estrutura(
        barras=[Barra((0, 0), (3, 0)), Barra((3, 0), (0, 3)), Barra((0, 3), (0, 0))],
        apoios={
            1: Apoio("articulado"),
            2: Apoio("rolete", direcao="vertical"),
            3: Apoio("mola", direcao="horizontal", rigidez=1000),
        },
        cargas=[Carga("concentrada", no=3, valor=10, angulo=270), Carga("momento", no=1, valor=2)],
    )


EXEMPLOS = {
    "Viga biapoiada com carga central": viga_biapoiada_central,
    "Viga biapoiada com carga distribuída": viga_distribuida,
    "Viga em balanço": balanco,
    "Pórtico retangular": portico,
    "Triângulo com mola e momento": treliça_triangular,
}
