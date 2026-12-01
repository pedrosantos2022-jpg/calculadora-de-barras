"""
Testes de fumaça da parte visual: cada visão desenha sem erro e gera um arquivo PNG.

Usa o backend 'Agg' (sem janela), então roda em qualquer computador.
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")                 # sem janela: só gera imagens
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exemplos import EXEMPLOS  # noqa: E402
from modelo import calcular  # noqa: E402
from validacao import validar  # noqa: E402
from visual import VISOES, configurar_estilo, desenhar_visao  # noqa: E402


def test_todas_as_visoes_desenham_e_geram_png(tmp_path):
    configurar_estilo()
    for nome_exemplo, construir in EXEMPLOS.items():
        est = construir()
        res = calcular(est)
        problemas = validar(est)
        for visao in VISOES:
            fig, ax = plt.subplots(figsize=(8, 6))
            desenhar_visao(ax, visao, est, res, problemas)
            arquivo = tmp_path / f"{nome_exemplo[:12]}_{visao[:6]}.png".replace(" ", "_")
            fig.savefig(arquivo, dpi=80)
            plt.close(fig)
            assert arquivo.exists() and arquivo.stat().st_size > 0


def test_exporta_imagens_e_relatorio_pdf(tmp_path):
    from visual import exportar_imagens, gerar_relatorio_pdf
    est = EXEMPLOS["Pórtico retangular"]()
    res = calcular(est)
    pngs = exportar_imagens(est, res, validar(est), tmp_path / "imagens")
    assert len(pngs) == len(VISOES) and all(p.exists() and p.stat().st_size > 0 for p in pngs)
    pdf = gerar_relatorio_pdf(est, res, validar(est), tmp_path / "relatorio.pdf")
    assert pdf.exists() and pdf.read_bytes().startswith(b"%PDF")
