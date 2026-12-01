"""
Descobre quais nós estão "sem apoio" quando o cálculo não pode convergir.

Critério (o mesmo do anastruct): a estrutura é instável se algum autovalor da matriz de
rigidez reduzida (depois de aplicar os apoios) é menor ou igual a 1e-9. Cada autovalor nulo é
um MECANISMO: um movimento que a estrutura faz sem gastar energia (sem deformar). O
autovetor correspondente diz quanto cada nó se move nesse mecanismo.

Os nós que se movem no mecanismo são os candidatos a receber um apoio:
  - viga com só um apoio articulado numa ponta: ela gira em torno dele, então os outros nós
    (principalmente o mais distante) se movem;
  - nenhum apoio: todos os nós se movem;
  - parte desconectada e sem apoio: só os nós dela se movem.
Nós que não se movem em nenhum mecanismo (por exemplo, o próprio apoio) não aparecem.

A participação de cada nó vem da diagonal da projeção sobre o espaço dos mecanismos, que não
depende da base escolhida quando há mais de um mecanismo.
"""

from __future__ import annotations

import copy

import numpy as np
from anastruct.fem.system_components import assembly, util

from modelo import Estrutura, construir, escala

# Mesmo limite do SystemElements.validate() do anastruct
LIMITE_AUTOVALOR = 1e-9

# Um nó é destacado se participa pelo menos esta fração do que participa o nó que mais se move
FRACAO_DESTAQUE = 0.25


def participacao_nos(est: Estrutura) -> dict[int, float]:
    """Quanto cada nó se move nos mecanismos da estrutura (0 = não se move; vazio = estrutura estável).

    As chaves são os ids dos nós do modelo (os mesmos mostrados na tela, N1, N2...). O valor é
    o deslocamento relativo (a rotação entra multiplicada pelo tamanho da estrutura, para ter
    a mesma unidade dos deslocamentos). Com dados inválidos (ex.: mola sem rigidez) devolve vazio:
    esta análise é só uma ajuda visual e nunca deve derrubar quem a chama.
    """
    if not est.barras:
        return {}
    try:
        return _participacao(est)
    except Exception:
        return {}


def _participacao(est: Estrutura) -> dict[int, float]:
    """Corpo de participacao_nos, sem o tratamento de erros."""
    ss, mapa, _, _ = construir(est, validar_antes=False, com_cargas=False)

    # Reproduz SystemElements.solve() + validate(), sem exigir cargas e guardando os autovetores
    copia = copy.copy(ss)
    for no_interno in copia.node_map:                      # rótulas internas (molas de rotação nas barras)
        util.check_internal_hinges(copia, no_interno)
    if copia.system_displacement_vector is None:
        assembly.process_supports(copia)                   # marca com 0 os graus de liberdade apoiados
    if copia.system_displacement_vector is None:           # nenhum apoio: nada preso (NaN = livre)
        copia.system_displacement_vector = np.full(len(copia._vertices) * 3, np.nan)
    assembly.prep_matrix_forces(copia)
    copia._remainder_indexes = []
    assembly.assemble_system_matrix(copia)
    assembly.process_conditions(copia)
    rigidez = copia.reduced_system_matrix
    livres = copia._remainder_indexes           # posição de cada grau de liberdade livre na matriz completa
    if rigidez is None or rigidez.size == 0:
        return {}

    simetrica = (rigidez + rigidez.T) / 2       # elimina assimetria numérica antes de decompor
    autovalores, autovetores = np.linalg.eigh(simetrica)
    mecanismos = autovetores[:, autovalores <= LIMITE_AUTOVALOR]
    if mecanismos.shape[1] == 0:
        return {}

    posicao = {indice: k for k, indice in enumerate(livres)}
    inverso = {interno: no for no, interno in mapa.items()}   # id interno do anastruct -> id do modelo

    def pontuar(graus_e_pesos):
        """Participação de cada nó nos mecanismos, somando só os graus de liberdade pedidos."""
        pontos: dict[int, float] = {}
        for interno, no in inverso.items():
            soma = 0.0
            for grau, peso in graus_e_pesos:
                k = posicao.get((interno - 1) * 3 + grau)
                if k is not None:
                    soma += float(np.sum(mecanismos[k, :] ** 2)) * peso * peso
            pontos[no] = soma ** 0.5
        return pontos

    # Pontuação pelas TRANSLAÇÕES: o nó de um apoio articulado não translada, então não aparece
    # como "sem apoio" só porque pode girar. Giro entra apenas se o mecanismo for puro giro.
    pontos = pontuar(((0, 1.0), (1, 1.0)))
    if max(pontos.values(), default=0.0) <= 1e-9:
        pontos = pontuar(((2, escala(est.barras)),))     # rotação (rad) × tamanho = comprimento
    return pontos


def nos_sem_apoio(est: Estrutura, fracao: float = FRACAO_DESTAQUE) -> list[int]:
    """Ids dos nós a destacar quando falta apoio, ou lista vazia se a estrutura é estável.

    Entre os nós que se movem nos mecanismos, prefere os que ainda NÃO têm apoio definido (são os
    que o usuário esqueceu). Se todos já têm apoio (ex.: dois roletes verticais, que deixam a
    estrutura deslizar), devolve os que se movem, pois o apoio existente é que está insuficiente.

    fracao: um nó se move "o bastante" se participa ao menos esta fração do que mais participa.
    """
    participacao = participacao_nos(est)
    maior = max(participacao.values(), default=0.0)
    if maior <= 1e-12:
        return []
    moveis = [no for no, valor in participacao.items() if valor >= fracao * maior]
    com_apoio = {no for no, apoio in est.apoios.items() if apoio.tipo != "livre"}
    sem_apoio = [no for no in moveis if no not in com_apoio]
    return sorted(sem_apoio or moveis)
