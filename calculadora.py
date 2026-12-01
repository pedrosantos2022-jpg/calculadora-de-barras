"""
Calculadora estrutural: perguntas no terminal e resultados em uma janela única.

Para rodar (na pasta do projeto):  python calculadora.py

Fluxo:
  1. Abrir um projeto salvo (.json) ou começar um novo.
  2. Unidades, barras (com propriedades e rótulas opcionais), apoios e cargas (com caso de carga).
  3. Validação: erros podem ser corrigidos item a item, sem recomeçar.
  4. Cálculo, resumo no terminal, opção de salvar, exportar PDF/PNG e janela com as visões.
"""

import json          # ler e gravar projetos
import unicodedata   # remove acentos para comparar respostas digitadas
from pathlib import Path

from modelo import (
    CASO_PADRAO,
    DIRECOES,
    TIPOS_APOIO,
    TIPOS_CARGA,
    Apoio,
    Barra,
    Carga,
    ErroCalculo,
    Estrutura,
    Unidades,
    agrupar_nos,
    calcular,
    casos_de_carga,
    estrutura_de_dict,
    estrutura_para_dict,
)
from validacao import validar
from visual import exportar_imagens, gerar_relatorio_pdf, mostrar


TEXTO_AJUDA = """
Convenção de sinais (os resultados já saem assim):
  Reações e deslocamentos: sentido físico. +x para a direita, +y para cima.
  M (momento fletor): positivo quando traciona a face de baixo da barra (flexão "de vão").
  Q (cortante): positivo quando a reação do apoio esquerdo da barra aponta para cima.
  N (normal): positivo quando traciona a barra; negativo, comprime.

Nós: são numerados pelo programa, na ordem em que aparecem nas barras.
Ângulo das cargas concentradas: 0 = +x, 90 = +y, 270 = para baixo.
Carga distribuída "vertical": q negativo = para baixo. "barra": perpendicular à barra.
Rótula: articulação na extremidade da barra (momento zero ali). Precisa de restrição suficiente.
Casos de carga: cargas com o mesmo nome formam um caso; você escolhe os fatores de combinação.
"""


# ---------------------------------------------------------------------------
# Leitura de respostas (com repetição até a resposta ser válida)
# ---------------------------------------------------------------------------

def normalizar(texto: str) -> str:
    """Minúsculas, sem espaços nas bordas e sem acentos: 'Rôlete ' vira 'rolete'."""
    texto = texto.strip().casefold()
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def pedir_inteiro(mensagem: str, minimo=None, validos=None) -> int:
    """Pede um inteiro até a resposta ser válida (dentro do mínimo e, se houver, em 'validos')."""
    while True:
        try:
            valor = int(input(mensagem).strip())
        except ValueError:
            print("  Digite um número inteiro.")
            continue
        if minimo is not None and valor < minimo:
            print(f"  O valor deve ser no mínimo {minimo}.")
            continue
        if validos is not None and valor not in validos:
            print(f"  Valor inexistente. Opções: {sorted(validos)}")
            continue
        return valor


def pedir_real(mensagem: str) -> float:
    """Pede um número real. Aceita vírgula ou ponto como separador decimal."""
    while True:
        try:
            return float(input(mensagem).strip().replace(",", "."))
        except ValueError:
            print("  Digite um número.")


def pedir_real_opcional(mensagem: str, padrao: float | None = None):
    """Pede um número real; Enter devolve o padrão (que pode ser None)."""
    while True:
        bruto = input(mensagem).strip()
        if bruto == "":
            return padrao
        try:
            return float(bruto.replace(",", "."))
        except ValueError:
            print("  Digite um número, ou Enter para deixar o padrão.")


def pedir_opcao(mensagem: str, validas) -> str:
    """Pede uma opção de uma lista fixa; devolve a opção normalizada."""
    while True:
        escolha = normalizar(input(mensagem))
        if escolha in validas:
            return escolha
        print(f"  Use uma destas opções: {', '.join(validas)}")


def pedir_sim_nao(mensagem: str) -> bool:
    """Pergunta s/n; Enter conta como não."""
    return normalizar(input(mensagem)) in ("s", "sim", "y", "yes")


def pedir_texto(mensagem: str, padrao: str = "") -> str:
    """Pede um texto; Enter devolve o padrão."""
    bruto = input(mensagem).strip()
    return bruto or padrao


# ---------------------------------------------------------------------------
# Entrada de cada item (barra, apoio e carga). Usada na entrada inicial e nas correções.
# ---------------------------------------------------------------------------

def ler_barra(est: Estrutura, indice: int):
    """Pergunta uma barra e a grava na posição indice (base 1). Cria se não existir."""
    print(f"\nBarra {indice}:")
    while True:
        x1 = pedir_real("  x do ponto inicial: ")
        y1 = pedir_real("  y do ponto inicial: ")
        x2 = pedir_real("  x do ponto final: ")
        y2 = pedir_real("  y do ponto final: ")
        if (x1, y1) == (x2, y2):          # barra de comprimento zero não existe
            print("  Início e fim são iguais. Digite de novo.")
            continue
        break
    barra = Barra((x1, y1), (x2, y2))
    if pedir_sim_nao("  Propriedades próprias desta barra (EA, EI)? [s/N]: "):
        barra.EA = pedir_real_opcional(f"    EA (Enter = {est.propriedades.E * est.propriedades.A:g}): ",
                                       est.propriedades.E * est.propriedades.A)
        barra.EI = pedir_real_opcional(f"    EI (Enter = {est.propriedades.E * est.propriedades.I:g}): ",
                                       est.propriedades.E * est.propriedades.I)
    barra.rotula_inicio = pedir_sim_nao("  Rótula no início da barra? [s/N]: ")
    barra.rotula_fim = pedir_sim_nao("  Rótula no fim da barra? [s/N]: ")
    if indice <= len(est.barras):
        est.barras[indice - 1] = barra
    else:
        est.barras.append(barra)


def ler_apoio_no(est: Estrutura, no: int, coords):
    """Pergunta o apoio de um nó (ou livre) e atualiza est.apoios."""
    x, y = coords[no]
    tipo = pedir_opcao(f"Apoio do nó N{no} ({x:g}, {y:g}) [livre, articulado, fixo, rolete, mola]: ", list(TIPOS_APOIO))
    est.apoios.pop(no, None)
    if tipo == "livre":
        return
    apoio = Apoio(tipo=tipo)
    if tipo in ("rolete", "mola"):
        apoio.direcao = pedir_opcao("  Direção impedida [vertical, horizontal]: ", list(DIRECOES))
    if tipo == "mola":
        apoio.rigidez = pedir_real("  Rigidez k da mola (força por comprimento): ")
    est.apoios[no] = apoio


def ler_carga(est: Estrutura, indice: int, coords):
    """Pergunta uma carga (e o caso a que ela pertence) e a grava na posição indice (base 1)."""
    print(f"\nCarga {indice}:")
    caso = pedir_texto("  Caso de carga (ex.: Peso próprio, Sobrecarga; Enter = Padrão): ", CASO_PADRAO)
    tipo = pedir_opcao("  Tipo [concentrada, momento, distribuida]: ", list(TIPOS_CARGA))
    if tipo == "concentrada":
        no = pedir_inteiro("  Nó de aplicação: ", validos=set(coords))
        valor = pedir_real("  Intensidade F: ")
        angulo = pedir_real("  Ângulo em graus (0 = +x, 90 = +y, 270 = para baixo): ")
        carga = Carga("concentrada", no=no, valor=valor, angulo=angulo, caso=caso)
    elif tipo == "momento":
        no = pedir_inteiro("  Nó de aplicação: ", validos=set(coords))
        valor = pedir_real("  Intensidade do momento Tz: ")
        carga = Carga("momento", no=no, valor=valor, caso=caso)
    else:
        barra = pedir_inteiro("  Número da barra carregada: ", minimo=1,
                              validos=set(range(1, len(est.barras) + 1)))
        valor = pedir_real("  Intensidade q (força por comprimento; negativo = para baixo): ")
        referencia = pedir_opcao("  Referência [vertical, barra]: ", ["vertical", "barra"])
        carga = Carga("distribuida", barra=barra, valor=valor, referencia=referencia, caso=caso)
    if indice <= len(est.cargas):
        est.cargas[indice - 1] = carga
    else:
        est.cargas.append(carga)


def ler_combinacao(est: Estrutura):
    """Se há mais de um caso de carga, pergunta o fator de cada um (Enter = 1)."""
    casos = casos_de_carga(est)
    if len(casos) <= 1:
        est.combinacao = None
        return
    print("\nCasos de carga encontrados. Fator de cada caso na combinação (Enter = 1):")
    est.combinacao = {c: pedir_real_opcional(f"  Fator de '{c}': ", 1.0) for c in casos}


def ler_todas_as_entradas(est: Estrutura):
    """Entrada completa: unidades, barras, apoios, cargas e combinação."""
    print("\nUnidades (Enter = padrão):")
    est.unidades = Unidades(
        forca=pedir_texto("  Unidade de força [kN]: ", "kN"),
        comprimento=pedir_texto("  Unidade de comprimento [m]: ", "m"),
    )
    n = pedir_inteiro("\nQuantas barras (elementos) tem o sistema? ", minimo=1)
    est.barras = []
    for i in range(1, n + 1):
        ler_barra(est, i)

    coords, _, _ = agrupar_nos(est.barras)
    print("\nNós encontrados:")
    for no, (x, y) in coords.items():
        print(f"  N{no}: ({x:g}, {y:g})")
    print()
    est.apoios = {}
    for no in coords:
        ler_apoio_no(est, no, coords)

    n_cargas = pedir_inteiro("\nQuantas cargas a estrutura recebe? (0 para nenhuma): ", minimo=0)
    est.cargas = []
    for k in range(1, n_cargas + 1):
        ler_carga(est, k, coords)
    ler_combinacao(est)


# ---------------------------------------------------------------------------
# Validação com correção item a item
# ---------------------------------------------------------------------------

def mostrar_problemas(problemas):
    """Imprime erros e avisos da validação."""
    for p in problemas:
        marca = "ERRO " if p.nivel == "erro" else "AVISO"
        print(f"[{marca}] {p.mensagem}")


def corrigir(est: Estrutura):
    """Menu de correção: repete até não haver erros, ou até o usuário sair.

    Devolve True se a estrutura ficou sem erros, False se o usuário saiu.
    """
    while True:
        problemas = validar(est)
        if problemas:
            print()
            mostrar_problemas(problemas)
        if not any(p.nivel == "erro" for p in problemas):
            return True
        print("\nCorrigir: [b] uma barra, [a] apoio de um nó, [c] uma carga, [r] recomeçar tudo, [s] sair")
        escolha = normalizar(input("Opção: "))
        if escolha == "s":
            return False
        if escolha == "r":
            ler_todas_as_entradas(est)
        elif escolha == "b":
            indice = pedir_inteiro("  Número da barra: ", minimo=1, validos=set(range(1, len(est.barras) + 1)))
            ler_barra(est, indice)
        elif escolha == "a":
            coords, _, _ = agrupar_nos(est.barras)
            no = pedir_inteiro("  Número do nó: ", validos=set(coords))
            ler_apoio_no(est, no, coords)
        elif escolha == "c":
            if not est.cargas:
                print("  Não há cargas para corrigir.")
                continue
            coords, _, _ = agrupar_nos(est.barras)
            indice = pedir_inteiro("  Número da carga: ", minimo=1, validos=set(range(1, len(est.cargas) + 1)))
            ler_carga(est, indice, coords)
        else:
            print("  Opção inválida.")


# ---------------------------------------------------------------------------
# Projeto: abrir e salvar
# ---------------------------------------------------------------------------

def abrir_projeto(caminho: str) -> Estrutura:
    """Lê um projeto .json. Lança ValueError (formato) ou OSError (arquivo)."""
    with open(caminho, encoding="utf-8") as arquivo:
        return estrutura_de_dict(json.load(arquivo))


def salvar_projeto(est: Estrutura, caminho: str) -> Path:
    """Grava o projeto em .json e devolve o caminho gravado."""
    destino = Path(caminho)
    if destino.suffix.lower() != ".json":
        destino = destino.with_suffix(".json")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as arquivo:
        json.dump(estrutura_para_dict(est), arquivo, indent=2, ensure_ascii=False)
    return destino


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def imprimir_resumo(est: Estrutura, res):
    """Resumo numérico no terminal, com as unidades escolhidas."""
    m = res.maximos
    fu, mu, lu = est.unidades.forca, est.unidades.momento, est.unidades.comprimento
    print("\nResultados:")
    print(f"  Maior reação:   {m['R']:.4g} {fu}")
    print(f"  Momento máximo: {m['M']:.4g} {mu}")
    print(f"  Cortante máx.:  {m['Q']:.4g} {fu}")
    print(f"  Normal máxima:  {m['N']:.4g} {fu}")
    print(f"  Deslocamento:   {m['u']:.4g} {lu}")
    print(f"  Equilíbrio:     {'OK' if res.equilibrio['ok'] else 'NÃO OK'}")


def main():
    print("=== Calculadora estrutural ===")
    print("Digite 'ajuda' para ver a convenção de sinais, ou Enter para começar.")
    while normalizar(input("> ")) == "ajuda":
        print(TEXTO_AJUDA)
        print("Digite 'ajuda' de novo, ou Enter para começar.")

    est = Estrutura()
    caminho = pedir_texto("Abrir um projeto salvo (.json)? Caminho ou Enter para novo: ")
    if caminho:
        try:
            est = abrir_projeto(caminho)
            print(f"Projeto carregado: {len(est.barras)} barra(s), {len(est.cargas)} carga(s).")
        except (OSError, ValueError) as erro:
            print(f"Não foi possível abrir o projeto: {erro}. Começando um novo.")
            est = Estrutura()
            ler_todas_as_entradas(est)
    else:
        ler_todas_as_entradas(est)

    if not corrigir(est):
        print("Saindo sem calcular.")
        return

    try:
        res = calcular(est)
    except ErroCalculo as erro:
        print(f"\nNão foi possível calcular: {erro}")
        if pedir_sim_nao("Corrigir a estrutura e tentar de novo? [s/N]: "):
            if corrigir(est):
                res = calcular(est)
            else:
                return
        else:
            return

    problemas = validar(est)
    imprimir_resumo(est, res)

    destino = pedir_texto("\nSalvar o projeto em (.json, Enter = não salvar): ")
    if destino:
        print(f"  Projeto salvo em: {salvar_projeto(est, destino)}")

    relatorio = pedir_texto("Gerar relatório PDF em (caminho, Enter = não): ")
    if relatorio:
        print(f"  Relatório gerado em: {gerar_relatorio_pdf(est, res, problemas, Path(relatorio))}")

    pasta = pedir_texto("Salvar imagens PNG de cada visão em (pasta, Enter = não): ")
    if pasta:
        print("  Imagens salvas: " + ", ".join(str(p) for p in exportar_imagens(est, res, problemas, Path(pasta))))

    mostrar(est, res, problemas)


if __name__ == "__main__":
    import sys

    if "--terminal" in sys.argv:          # modo antigo: só perguntas no terminal
        main()
    else:                                 # padrão: editor gráfico (um .json na linha de comando é aberto)
        from editor import abrir_editor
        arquivo = next((a for a in sys.argv[1:] if a.lower().endswith(".json")), None)
        abrir_editor(arquivo)
