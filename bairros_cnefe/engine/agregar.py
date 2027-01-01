"""Aggregate CNEFE records of every type by tract and locality name."""
from collections import Counter, defaultdict
import csv
from functools import lru_cache
import re
import unicodedata

from osgeo import gdal

from .entrada import csv_members, csv_rows

gdal.UseExceptions()
GENERIC = set(
    'NA|N A|N I|NI|NULL|BAIRRO|LOCALIDADE|CIDADE|MUNICIPIO|SEDE|DISTRITO|'
    'URBANO|URBANA|RURAL|ZONA URBANA|ZONA RURAL|AREA URBANA|AREA RURAL|'
    'BAIRRO RURAL|SEM BAIRRO|SEM NOME|SEM INFORMACAO|IGNORADO|NAO INFORMADO|'
    'NAO IDENTIFICADO|NAO SE APLICA|NAO TEM|NAO CONSTA|NENHUM'.split('|')
)
PROPERTY_OR_STREET = re.compile(
    r'^(?:FAZ(?:ENDA)?|SITIO|CHACARA|GLEBA|RODOVIA|ESTRADA|TRAVESSA|RUA|AVENIDA|KM)\b'
    r'|^(?:SP|BR)[ -]?\d+'
)


@lru_cache(maxsize=100_000)
def normalize(label):
    folded = ''.join(char for char in unicodedata.normalize('NFKD', label.upper())
                     if not unicodedata.combining(char))
    folded = ' '.join(re.sub(r'[^A-Z0-9]+', ' ', folded).split())
    folded = re.sub(r'^BAIRRO (?:DO |DA |DOS |DAS |DE )?', '', folded)
    prefix, _, rest = folded.partition(' ')
    prefix = {'JD': 'JARDIM', 'VL': 'VILA', 'PQ': 'PARQUE', 'RES': 'RESIDENCIAL',
              'CJ': 'CONJUNTO'}.get(prefix, prefix)
    return f'{prefix} {rest}'.strip()


def run(args, check=lambda: None, pulse=lambda count: None):
    sectors = gdal.OpenEx(args.malha_setores, gdal.OF_VECTOR)
    municipal_names = {f['CD_MUN']: normalize(f['NM_MUN']) for f in sectors.GetLayer()}
    totals = Counter()
    by_sector = defaultdict(Counter)
    spellings = defaultdict(Counter)
    invalid = 0
    seen = 0

    with csv_members(args.cnefe) as members:
        for opener in members:
            with csv_rows(opener, args.encoding) as (header, rows):
                fields = {name: index for index, name in enumerate(header)}
                locality = 'DSC_LOCALIDADE' if 'DSC_LOCALIDADE' in fields else 'DS_LOCALIDADE'
                sector_i, label_i = fields['COD_SETOR'], fields[locality]
                for row in rows:
                    seen += 1
                    if seen % 1_000_000 == 0:
                        pulse(seen)
                    if seen % 50_000 == 0:
                        check()
                    if len(row) != len(fields):
                        invalid += 1
                        continue
                    sector, display = row[sector_i].strip().upper().removesuffix('P'), row[label_i].strip()
                    municipality = sector[:7]
                    if len(sector) != 15 or not sector.isdigit() or municipality not in municipal_names:
                        invalid += 1
                        continue
                    totals[sector] += 1
                    key = normalize(display)
                    if (len(key) < 2 or key in GENERIC or key == municipal_names[municipality]
                            or not re.search('[A-Z]', key) or PROPERTY_OR_STREET.search(key)):
                        continue
                    by_sector[sector][key] += 1
                    spellings[municipality, key][display] += 1

    with open(args.votos_csv, 'w', encoding='utf-8', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(('cd_setor', 'nome_chave', 'nome', 'n_votos', 'n_registros', 'fonte'))
        for sector, total in sorted(totals.items()):
            if not by_sector.get(sector):
                writer.writerow((sector, '', '', 0, total, 'CNEFE 2022'))
                continue
            for key, count in by_sector[sector].most_common():
                display = spellings[sector[:7], key].most_common(1)[0][0]
                writer.writerow((sector, key, display, count, total, 'CNEFE 2022'))
    return (f'{sum(totals.values()):,} registros em {len(totals):,} setores; '
          f'{len(by_sector):,} setores com nomes aproveitáveis; {invalid:,} linhas incompatíveis.')
