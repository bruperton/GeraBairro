"""Write a standalone HTML report from the final GeoPackage."""
from datetime import datetime
from html import escape

from .gerar import CNEFE_SOURCE

STYLE = """
:root { color-scheme: light; --ink: #142c30; --muted: #445b60; --line: #d6e2e3; --teal: #0b625e; }
* { box-sizing: border-box; }
body { background: #f0f5f5; color: var(--ink); font: 16px/1.5 system-ui, sans-serif; margin: 0; }
main { max-width: 1120px; margin: 0 auto; padding: 32px 24px; }
header { background: #12383a; color: white; padding: 28px; border-radius: 12px; }
header p { margin: 0.4rem 0 0; overflow-wrap: anywhere; }
h1 { font-size: 2rem; line-height: 1.15; margin: 0; }
h2 { margin: 0 0 0.75rem; font-size: 1.25rem; }
nav { display: flex; gap: 1rem; flex-wrap: wrap; margin: 1.25rem 0; }
a { color: var(--teal); text-underline-offset: 0.2em; }
section { background: white; border: 1px solid var(--line); padding: 20px; margin: 16px 0; border-radius: 10px; }
section p { margin: 0.5rem 0; color: var(--muted); }
dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 0; }
dl div { background: #edf6f4; padding: 12px; border-radius: 8px; }
dt { color: var(--muted); }
dd { font-weight: 700; font-variant-numeric: tabular-nums; font-size: 1.4rem; margin: 0; }
.table-wrap { overflow: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 0.55rem 0.65rem; border-bottom: 1px solid var(--line); }
thead th { background: #e8f2f0; }
tbody th { font-weight: 500; }
td { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr:nth-child(even) { background: #f6f9f9; }
code { overflow-wrap: anywhere; }
@media print {
  body, section, header { background: white; color: black; }
  main { padding: 0; } nav { display: none; } thead { display: table-header-group; }
  tr, dl div { break-inside: avoid; }
}
"""


def number(value):
    return f'{(value or 0):,}'.replace(',', '.')


def share(part, total):
    return f'{100 * part / total:.1f}%'.replace('.', ',') if total else '0,0%'


def table(headers, rows):
    heading = ''.join(f'<th scope="col">{escape(label)}</th>' for label in headers)
    body = []
    for label, *values in rows:
        cells = ''.join(f'<td>{escape(str(value))}</td>' for value in values)
        body.append(f'<tr><th scope="row">{escape(str(label))}</th>{cells}</tr>')
    return f'<div class="table-wrap"><table><thead><tr>{heading}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def write_report(db, path, package, mesh, layer, addresses):
    sectors, linked, named, adjusted, zero_support = db.execute("""
        SELECT count(*), coalesce(sum(n_registros),0), coalesce(sum(n_com_nome),0),
               coalesce(sum(metodo_atribuicao = 'Ajuste por contiguidade'),0),
               coalesce(sum(n_votos_bairro_final = 0),0)
        FROM setores_classificados
    """).fetchone()
    areas, multipart = db.execute("""
        SELECT count(*), coalesce(sum(n_partes_geometria > 1),0) FROM bairros_por_setor
    """).fetchone()
    municipalities = db.execute('SELECT count(*) FROM cobertura_municipal').fetchone()[0]
    removed, impacted = db.execute("""
        SELECT coalesce(sum(n_votos_removidos),0), count(DISTINCT cd_setor)
        FROM votos_isolados_por_setor
    """).fetchone()
    metrics = (
        ('Municípios', municipalities), ('Setores com bairro atribuído', sectors),
        ('Áreas dissolvidas', areas), ('Setores ajustados por contiguidade', adjusted),
        ('Registros do CNEFE vinculados', linked), ('Votos válidos após o filtro', named),
        ('Votos isolados excluídos', removed), ('Setores com votos excluídos', impacted),
        ('Setores sem voto para o bairro final', zero_support), ('Áreas multipartes', multipart),
    )
    cards = ''.join(f'<div><dt>{label}</dt><dd>{number(value)}</dd></div>' for label, value in metrics)

    methods = db.execute("""
        SELECT metodo_atribuicao, count(*) FROM setores_classificados
        GROUP BY metodo_atribuicao ORDER BY count(*) DESC, metodo_atribuicao
    """)
    statuses = db.execute("""
        SELECT status, count(*) FROM setores_classificados
        GROUP BY status ORDER BY count(*) DESC, status
    """)

    def distribution(rows):
        return [(label or 'Sem informação', number(count), share(count, sectors))
                for label, count in rows]

    coverage = [
        (f'{city} ({code})', number(total), number(voted), number(changed),
         number(city_removed), number(city_areas))
        for city, code, total, voted, changed, city_removed, city_areas in db.execute("""
            SELECT municipio, cd_mun, n_setores, n_setores_por_voto,
                   n_setores_ajustados, n_votos_isolados, n_bairros
            FROM cobertura_municipal ORDER BY municipio COLLATE NOCASE, cd_mun
        """)
    ]
    date = datetime.now().strftime('%d/%m/%Y às %H:%M')
    path.write_text(f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>GeraBairro | Relatório de geração de bairros</title><style>{STYLE}</style></head>
<body><main>
<header><h1>Relatório de geração de bairros</h1>
<p>GeraBairro</p>
<p>GeoPackage <code>{escape(package)}</code> · {date}</p></header>
<nav aria-label="Seções do relatório"><a href="#resumo">Resumo</a> <a href="#atribuicao">Atribuição</a>
<a href="#diagnostico">Diagnóstico</a> <a href="#municipios">Municípios</a> <a href="#fontes">Fontes</a></nav>
<section id="resumo"><h2>Resumo da saída</h2><dl>{cards}</dl></section>
<section id="atribuicao"><h2>Método de atribuição final</h2>
{table(('Método', 'Setores', 'Participação'), distribution(methods))}</section>
<section id="diagnostico"><h2>Evidência antes do ajuste de contiguidade</h2>
<p>O diagnóstico registra a força da votação inicial. Um setor pode ter recebido outro bairro no ajuste por divisa.</p>
{table(('Diagnóstico inicial', 'Setores', 'Participação'), distribution(statuses))}</section>
<section id="municipios"><h2>Resultados por município</h2>
<p>A coluna “Por voto” conta os setores com eleição inicial pelo CNEFE. “Ajustados” conta as mudanças de bairro por contiguidade.</p>
{table(('Município (IBGE)', 'Setores', 'Por voto', 'Ajustados', 'Votos excluídos', 'Áreas'), coverage)}</section>
<section id="fontes"><h2>Fontes e interpretação</h2>
<p>Malha de entrada <code>{escape(mesh)}</code> · camada <code>{escape(layer)}</code></p>
<p>Arquivo de endereços <code>{escape(addresses)}</code></p>
<p>As áreas são estimativas baseadas na malha censitária. As estatísticas foram calculadas a partir do GeoPackage gerado.</p>
<p><a href="{escape(CNEFE_SOURCE, quote=True)}">CNEFE 2022 · IBGE</a></p>
</section></main></body></html>
""", encoding='utf-8')
