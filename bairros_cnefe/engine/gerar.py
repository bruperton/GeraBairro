"""Assign tract names from address records and dissolve tracts by locality."""
from collections import Counter, defaultdict
import csv
from itertools import groupby
from pathlib import Path

from osgeo import gdal, ogr, osr
from .indices import NearestIndex

from .agregar import normalize

gdal.UseExceptions()
ogr.UseExceptions()

S, I, R = ogr.OFTString, ogr.OFTInteger, ogr.OFTReal
# This URL is the anonymous, public download directory published by IBGE.
CNEFE_SOURCE = (
    'https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/'
    'Censo_Demografico_2022/Arquivos_CNEFE/CSV/'  # pragma: allowlist secret
)


def load_votes(path):
    by_sector = defaultdict(list)
    if path is not None:
        with open(path, encoding='utf-8', newline='') as handle:
            for row in csv.DictReader(handle):
                by_sector[row['cd_setor']].append(row)
    return by_sector


def make_layer(ds, name, srs, type_, fields):
    layer = ds.CreateLayer(name, srs, type_)
    for field, kind in fields.items():
        definition = ogr.FieldDefn(field, kind)
        if field == 'nome_atribuido':
            definition.SetNullable(False)
        layer.CreateField(definition)
    return layer


def insert(layer, shape, fields):
    feature = ogr.Feature(layer.GetLayerDefn())
    if shape is not None:
        feature.SetGeometry(shape)
    for key, value in fields.items():
        if value is not None:
            feature.SetField(key, value)
    layer.CreateFeature(feature)


def add_polygons(collection, geometry):
    kind = ogr.GT_Flatten(geometry.GetGeometryType())
    if kind == ogr.wkbPolygon:
        collection.AddGeometry(geometry)
    elif kind in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        for component in geometry:
            add_polygons(collection, component)


def as_valid_polygons(geometry):
    parts = ogr.Geometry(ogr.wkbMultiPolygon)
    add_polygons(parts, geometry if geometry.IsValid() else geometry.MakeValid())
    if not parts.IsValid():
        parts = ogr.ForceToMultiPolygon(parts.UnionCascaded())
    if parts.IsEmpty() or not parts.IsValid():
        raise ValueError('A geometria não tem uma parte poligonal válida.')
    return parts


def classification(options, total, eligible, minimum, majority, minimum_named):
    if not total:
        return 'Sem registros no CNEFE'
    if not options or not eligible:
        return 'Sem nome utilizável'
    count = int(options[0]['n_votos'])
    if count < minimum or eligible / total < minimum_named:
        return 'Evidência insuficiente'
    if count * 2 <= eligible or count / eligible < majority:
        return 'Nomes em disputa'
    return 'Classificado'


def combine_choices(rows, recovered):
    counts = Counter()
    spellings = defaultdict(Counter)
    sources = defaultdict(set)
    for row in rows + recovered:
        key = row['nome_chave']
        if not key:
            continue
        count = int(row['n_votos'])
        counts[key] += count
        spellings[key][row['nome']] += count
        sources[key].add(row['fonte'])
    return [dict(nome_chave=key, nome=spellings[key].most_common(1)[0][0],
                 n_votos=count, fonte=' + '.join(sorted(sources[key])))
            for key, count in counts.items()]


def select_choices(votes, recovered, known_codes):
    by_sector = {}
    city_counts = defaultdict(Counter)
    for code, municipality in known_codes.items():
        direct = votes.get(code, [])
        spatial = recovered.get(code, [])
        total = sum(int(table[0]['n_registros']) for table in (direct, spatial) if table)
        choices = combine_choices(direct, spatial)
        for option in choices:
            key, count = option['nome_chave'], int(option['n_votos'])
            city_counts[municipality][key] += count
        by_sector[code] = (total, choices)
    for code, (_, choices) in by_sector.items():
        city = known_codes[code]
        choices.sort(key=lambda row: (-int(row['n_votos']),
                                      -city_counts[city][row['nome_chave']], row['nome_chave']))
    return by_sector


def nearest_votes(mesh, by_sector, srs, check):
    if not srs:
        raise ValueError('A malha precisa ter um sistema de referência definido.')
    source = srs.Clone()
    source.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    metric = osr.SpatialReference()
    metric.ImportFromEPSG(5880)
    metric.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    project = osr.CoordinateTransformation(source, metric)
    points = {}
    seeds = defaultdict(list)
    for index, feature in enumerate(mesh):
        if index % 1000 == 0:
            check()
        code = str(feature['CD_SETOR']).removesuffix('P')
        if code in points:
            continue
        point = feature.GetGeometryRef().PointOnSurface()
        point.Transform(project)
        pair = point.GetX(), point.GetY()
        points[code] = pair
        if by_sector[code][1]:
            seeds[feature['CD_MUN']].append((pair, code))
    trees = {city: (NearestIndex([pair for pair, _ in entries]), [code for _, code in entries])
             for city, entries in seeds.items()}
    return points, trees


def generate(args, output, check=lambda: None):
    votes = load_votes(args.votos_csv)
    recovered = load_votes(args.votos_recuperados)
    raw = gdal.OpenEx(args.malha_setores, gdal.OF_VECTOR)
    source_layer = raw.GetLayer()
    srs = source_layer.GetSpatialRef()
    if srs and srs.GetName() == 'SIRGAS 2000' and srs.GetAuthorityCode(None) is None:
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4674)
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    # The pipeline writes the selected input layer to this fixed name.
    mesh = raw.ExecuteSQL('SELECT * FROM setores ORDER BY CD_SETOR', dialect='SQLITE')
    codes = {str(feature['CD_SETOR']).removesuffix('P'): feature['CD_MUN'] for feature in mesh}
    by_sector = select_choices(votes, recovered, codes)
    points_by_sector, nearest_by_city = nearest_votes(mesh, by_sector, srs, check)
    mesh.ResetReading()
    dest = ogr.GetDriverByName('GPKG').CreateDataSource(str(output))
    sectors = make_layer(dest, 'setores_classificados', srs, ogr.wkbMultiPolygon, dict(
        cd_setor=S, cd_mun=S, municipio=S, situacao_setor=S, status=S, nome_atribuido=S,
        cd_tipo=S, cd_dist=S, nm_dist=S, cd_subdist=S, nm_subdist=S,
        metodo_atribuicao=S, cd_setor_referencia=S, distancia_referencia_m=R, n_registros_recuperados=I,
        nome_mais_votado=S, segundo_nome=S, n_registros=I, n_com_nome=I, n_votos=I,
        segundo_n_votos=I, percentual_vencedor=R, percentual_com_nome=R, fonte=S,
        cd_bairro_malha=S, nome_bairro_malha=S, coincide_malha=I,
    ))
    neighborhoods = make_layer(dest, 'bairros_por_setor', srs, ogr.wkbMultiPolygon, dict(
        cd_mun=S, municipio=S, nome=S, nome_chave=S, fonte=S, n_setores=I, n_setores_por_voto=I,
        n_setores_sem_voto=I,
        n_registros=I, n_com_nome=I, n_votos=I, percentual_vencedor=R,
        percentual_com_nome=R,
    ))
    coverage = make_layer(dest, 'cobertura_municipal', None, ogr.wkbNone, dict(
        cd_mun=S, municipio=S, n_setores=I, n_setores_por_voto=I, n_setores_sem_voto=I,
        percentual_setores_por_voto=R, n_bairros=I,
    ))
    dest.SetMetadata({
        'CNEFE_2022': CNEFE_SOURCE,
        'UNIDADE_DE_CONTAGEM': 'Um voto elegível por registro do CNEFE, com todas as espécies.',
        'MALHA_SETORES_2022': args.fonte_malha or Path(args.malha_setores).name,
        'CRITERIO': (
            'Eleição por maior número de votos válidos, inclusive sem maioria absoluta. '
            'Empates favorecem o nome com mais votos no município e depois a ordem da chave normalizada. '
            'Os limiares de qualidade só informam o campo status. '
            'Sem votos locais, usa-se o nome na malha, o setor eleito mais próximo no mesmo município '
            '(distância entre pontos interiores em EPSG:5880) ou, se necessário, a referência municipal. '
            'Os polígonos são dissolvidos por município e nome normalizado.'
        ),
        'JUNCAO_ESPACIAL': (
            'Para códigos ausentes da malha, os registros do CNEFE com coordenada original ou ajustada '
            'são recuperados somente quando o ponto está no interior de um único setor do mesmo município.'
        ),
        'COMPARACAO': (
            'Os campos cd_bairro_malha, nome_bairro_malha e coincide_malha permitem conferir '
            'a atribuição nos setores em que o IBGE publicou um bairro na malha. '
            'A comparação é feita por igualdade de nome normalizado.'
        ),
    })
    status_by_municipality = defaultdict(Counter)
    groups = {}
    boroughs_by_municipality = Counter()
    names_by_municipality = {}
    evaluated = set()
    source_defn = mesh.GetLayerDefn()
    source_fields = {source_defn.GetFieldDefn(i).GetName() for i in range(source_defn.GetFieldCount())}
    has_ibge_bairro = {'CD_BAIRRO', 'NM_BAIRRO'} <= source_fields
    has_situacao = 'SITUACAO' in source_fields
    dest.StartTransaction()
    for index, (code, components) in enumerate(groupby(
            mesh, key=lambda item: str(item['CD_SETOR']).removesuffix('P'))):
        if index % 500 == 0:
            check()
        feature = next(components)
        geom = as_valid_polygons(feature.GetGeometryRef())
        for component in components:
            add_polygons(geom, as_valid_polygons(component.GetGeometryRef()))
        if not geom.IsValid():
            geom = as_valid_polygons(geom.UnionCascaded())
        evaluated.add(code)
        cd_mun, city = feature['CD_MUN'], feature['NM_MUN']
        names_by_municipality[cd_mun] = city
        total, options = by_sector[code]
        spatial = recovered.get(code, [])
        eligible = sum(int(row['n_votos']) for row in options)
        if eligible > total:
            raise ValueError(f'Mais votos que registros no setor {code}')
        leading = options[0] if options else None
        votes_first = int(leading['n_votos']) if leading else 0
        second = options[1] if len(options) > 1 else None
        status = classification(options, total, eligible, args.min_votos, args.maioria, args.min_com_nome)
        official = feature['NM_BAIRRO'] if has_ibge_bairro else None
        reference_code = None
        distance = None
        if leading:
            chosen, key, source = leading['nome'], leading['nome_chave'], leading['fonte']
            method = 'Votação CNEFE'
        elif official and normalize(official):
            chosen, key, source = official.strip(), normalize(official), 'Nome de bairro da malha'
            method = 'Bairro na malha'
        elif cd_mun in nearest_by_city:
            tree, donor_codes = nearest_by_city[cd_mun]
            distance, index = tree.query(points_by_sector[code])
            reference_code = donor_codes[index]
            donor = by_sector[reference_code][1][0]
            chosen, key, source = donor['nome'], donor['nome_chave'], donor['fonte']
            method = 'Proximidade no município'
        else:
            chosen, key, source = city, normalize(city), 'Nome do município na malha'
            method = 'Referência municipal'
        if not chosen or not chosen.strip():
            raise ValueError(f'Setor {code} sem nome atribuível.')
        agrees = int(normalize(official) == key) if official else None
        insert(sectors, geom, dict(
            cd_setor=code, cd_mun=cd_mun, municipio=city,
            situacao_setor=feature['SITUACAO'] if has_situacao else None,
            status=status, nome_atribuido=chosen, nome_mais_votado=leading['nome'] if leading else None,
            cd_tipo=feature['CD_TIPO'] if 'CD_TIPO' in source_fields else None,
            cd_dist=feature['CD_DIST'] if 'CD_DIST' in source_fields else None,
            nm_dist=feature['NM_DIST'] if 'NM_DIST' in source_fields else None,
            cd_subdist=feature['CD_SUBDIST'] if 'CD_SUBDIST' in source_fields else None,
            nm_subdist=feature['NM_SUBDIST'] if 'NM_SUBDIST' in source_fields else None,
            metodo_atribuicao=method, cd_setor_referencia=reference_code,
            distancia_referencia_m=round(float(distance), 1) if distance is not None else None,
            n_registros_recuperados=int(spatial[0]['n_registros']) if spatial else 0,
            segundo_nome=second['nome'] if second else None, n_registros=total,
            n_com_nome=eligible, n_votos=votes_first,
            segundo_n_votos=int(second['n_votos']) if second else None,
            percentual_vencedor=round(100 * votes_first / eligible, 2) if eligible else None,
            percentual_com_nome=round(100 * eligible / total, 2) if total else None,
            fonte=source,
            cd_bairro_malha=feature['CD_BAIRRO'] if has_ibge_bairro else None,
            nome_bairro_malha=official, coincide_malha=agrees,
        ))
        status_by_municipality[cd_mun][method] += 1
        group_key = cd_mun, key
        if group_key not in groups:
            groups[group_key] = ogr.Geometry(ogr.wkbMultiPolygon), Counter(), Counter(), set()
        combined, counts, spellings, sources = groups[group_key]
        add_polygons(combined, geom)
        counts.update(setores=1, por_voto=int(bool(leading)), registros=total, nomes=eligible, votos=votes_first)
        spellings[chosen] += max(1, votes_first)
        sources.add(source)

    for index, ((cd_mun, key), (combined, counts, spellings, sources)) in enumerate(groups.items()):
        if index % 250 == 0:
            check()
        geom = as_valid_polygons(combined.UnionCascaded())
        insert(neighborhoods, geom, dict(
            cd_mun=cd_mun, municipio=names_by_municipality[cd_mun],
            nome=spellings.most_common(1)[0][0], nome_chave=key,
            fonte='; '.join(sorted(sources)), n_setores=counts['setores'],
            n_setores_por_voto=counts['por_voto'], n_setores_sem_voto=counts['setores']-counts['por_voto'],
            n_registros=counts['registros'], n_com_nome=counts['nomes'], n_votos=counts['votos'],
            percentual_vencedor=round(100 * counts['votos'] / counts['nomes'], 2) if counts['nomes'] else None,
            percentual_com_nome=round(100 * counts['nomes'] / counts['registros'], 2) if counts['registros'] else None,
        ))
        boroughs_by_municipality[cd_mun] += 1

    status_totals = Counter()
    for cd_mun, statuses in status_by_municipality.items():
        total, accepted = sum(statuses.values()), statuses['Votação CNEFE']
        status_totals.update(statuses)
        insert(coverage, None, dict(
            cd_mun=cd_mun, municipio=names_by_municipality[cd_mun], n_setores=total,
            n_setores_por_voto=accepted, n_setores_sem_voto=total-accepted,
            percentual_setores_por_voto=round(100*accepted/total, 2),
            n_bairros=boroughs_by_municipality[cd_mun],
        ))
    dest.CommitTransaction()
    raw.ReleaseResultSet(mesh)
    dest = None
    return f'{len(evaluated):,} setores classificados em {len(boroughs_by_municipality):,} municípios.'
