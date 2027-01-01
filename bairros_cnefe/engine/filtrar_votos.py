"""Filter spatially isolated CNEFE votes before assigning tract names."""
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from itertools import product
import math
import re

from osgeo import gdal

from .entrada import csv_members, csv_rows

from .agregar import GENERIC, PROPERTY_OR_STREET, normalize
from .recuperar import spatial_locator

CELL_SCALE = 500  # 0.002° is about 200 by 222 m in São Paulo.
NEAR = [(dx, dy) for dx, dy in product(range(-3, 4), repeat=2)
        if 0 < dx*dx+dy*dy <= 9]


@lru_cache(maxsize=100_000)
def eligible_name(display):
    key = normalize(display)
    if (len(key) < 2 or key in GENERIC or not re.search('[A-Z]', key)
            or PROPERTY_OR_STREET.search(key)):
        return ''
    return key


def spatial_outliers(cells):
    if len(cells) < 2 or sum(cells.values()) < 45:
        return set()
    pending = set(cells)
    clusters = []
    while pending:
        initial = pending.pop()
        component = [initial]
        for x, y in component:
            for dx, dy in NEAR:
                neighbor = x+dx, y+dy
                if neighbor in pending:
                    pending.remove(neighbor)
                    component.append(neighbor)
        clusters.append((sum(cells[cell] for cell in component), component))
    strongest = max(count for count, _ in clusters)
    if strongest < 40:
        return set()
    return {cell for count, component in clusters if count <= 0.15 * strongest for cell in component}


def run(args, check=lambda: None, pulse=lambda count: None):
    gdal.UseExceptions()
    mesh = gdal.OpenEx(args.malha, gdal.OF_VECTOR)
    layer = mesh.GetLayer()
    known = {str(f['CD_SETOR']).removesuffix('P'): normalize(f['NM_MUN']) for f in layer}
    with open(args.votos_preliminares_csv, encoding='utf-8', newline='') as file:
        cities = {row['cd_setor'][:7] for row in csv.DictReader(file) if row['cd_setor'] not in known}
    locate, _ = spatial_locator(layer, cities if args.usar_coordenadas else set(), check)

    observations = defaultdict(Counter)
    names = {}
    totals, recovered, unavailable = Counter(), Counter(), Counter()
    total_read = 0
    with csv_members(args.cnefe) as members:
        for opener in members:
            with csv_rows(opener, args.encoding) as (header, rows):
                fields = {name: index for index, name in enumerate(header)}
                locality = 'DSC_LOCALIDADE' if 'DSC_LOCALIDADE' in fields else 'DS_LOCALIDADE'
                sector_i, label_i = fields['COD_SETOR'], fields[locality]
                lon_i, lat_i, quality_i = (fields.get(k) for k in
                                             ('LONGITUDE', 'LATITUDE', 'NV_GEO_COORD'))
                for row in rows:
                    total_read += 1
                    if total_read % 1_000_000 == 0:
                        pulse(total_read)
                    if total_read % 50_000 == 0:
                        check()
                    if len(row) != len(fields):
                        unavailable['linha inválida'] += 1
                        continue
                    code = row[sector_i].strip().upper().removesuffix('P')
                    reliable = (args.usar_coordenadas and lon_i is not None and lat_i is not None
                                and quality_i is not None and row[quality_i].strip() in ('1', '2'))
                    if code not in known:
                        target = locate(code[:7], row[lon_i], row[lat_i]) if reliable else None
                        if target is None:
                            unavailable['sem setor identificável'] += 1
                            continue
                        code = target
                        recovered[code] += 1
                    totals[code] += 1
                    display = row[label_i].strip()
                    key = eligible_name(display)
                    if not key or key == known[code]:
                        continue
                    cell = None
                    if reliable:
                        try:
                            lon, lat = float(row[lon_i]), float(row[lat_i])
                            if -75 < lon < -28 and -35 < lat < 6:
                                cell = math.floor(lon*CELL_SCALE), math.floor(lat*CELL_SCALE)
                        except ValueError:
                            pass
                    names.setdefault((code[:7],key), display)
                    observations[code][key,cell] += 1

    support = defaultdict(Counter)
    for index, (code, entries) in enumerate(observations.items()):
        if index % 1000 == 0:
            check()
        for (label, cell), count in entries.items():
            if cell is not None:
                support[code[:7],label][cell] += count
    outliers = {}
    for index, (key, cells) in enumerate(support.items()):
        if index % 100 == 0:
            check()
        flagged = spatial_outliers(cells)
        if flagged:
            outliers[key] = flagged
    del support

    with (open(args.votos_filtrados_csv, 'w', encoding='utf-8', newline='') as output,
          open(args.auditoria_csv, 'w', encoding='utf-8', newline='') as audit):
        writer, audit_writer = csv.writer(output), csv.writer(audit)
        writer.writerow(('cd_setor','nome_chave','nome','n_votos','n_registros','fonte'))
        audit_writer.writerow(('cd_setor','nome_chave','n_votos_removidos'))
        removed_total = 0
        for index, (code, total) in enumerate(sorted(totals.items())):
            if index % 1000 == 0:
                check()
            counts, removed = Counter(), Counter()
            for (label, cell), count in observations.get(code, {}).items():
                if cell is not None and cell in outliers.get((code[:7], label), ()):
                    removed[label] += count
                else:
                    counts[label] += count
            for name,count in sorted(removed.items()):
                audit_writer.writerow((code,name,count))
                removed_total += count
            source = 'CNEFE 2022 (código e coordenadas)' if recovered[code] else 'CNEFE 2022 (código)'
            if not counts:
                writer.writerow((code,'','',0,total,source))
            for name,count in sorted(counts.items()):
                writer.writerow((code,name,names[code[:7],name],count,total,source))
    if not totals:
        raise ValueError('Nenhum registro do CSV pôde ser associado à malha.')
    return (f'Lidos {total_read:,}; localizados {sum(totals.values()):,}; recuperados {sum(recovered.values()):,}; '
          f'votos isolados removidos {removed_total:,}; sem localização {dict(unavailable)}.')
