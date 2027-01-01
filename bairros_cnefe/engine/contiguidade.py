"""Reassign isolated tracts on the shared-boundary graph."""
from collections import Counter, defaultdict
import csv
import re
from heapq import heappop, heappush
import shutil

from osgeo import gdal, ogr
from .indices import shared_edges

from .agregar import normalize
from .gerar import I, R, S, add_polygons, as_valid_polygons, insert, make_layer

gdal.UseExceptions()
ogr.UseExceptions()


def components(graph, nodes):
    pending = set(nodes)
    while pending:
        start = min(pending) if len(pending) < 100 else next(iter(pending))
        pending.remove(start)
        component = [start]
        for u in component:
            for v,_ in graph[u]:
                if v in pending:
                    pending.remove(v)
                    component.append(v)
        yield component


def elect(records, graph, votes):
    initial = [normalize(feature['nome_atribuido']) for feature in records]
    assigned = {}
    ids = {}
    for connected in components(graph, range(len(records))):
        component_id = min(records[i]['cd_setor'] for i in connected)
        clusters = defaultdict(list)
        for i in connected:
            clusters[initial[i]].append(i)
            ids[i] = component_id
        anchors = set()
        for name,members in clusters.items():
            main = max(components(graph,members),
                       key=lambda group: (sum(votes[i].get(name,0) for i in group),
                                          len(group),-min(group)))
            anchors.update(main)
            assigned.update({i:name for i in main})
        queue = []

        def offer(u):
            label = assigned[u]
            for v, length in graph[u]:
                if v in assigned:
                    continue
                support = votes[v].get(label,0)
                share = support / max(1, sum(votes[v].values()))
                heappush(queue, (-share, -support, -length, v, label))

        for node in sorted(anchors):
            offer(node)
        while queue:
            _,_,_,node,label = heappop(queue)
            if node in assigned:
                continue
            assigned[node] = label
            offer(node)
        if not all(i in assigned for i in connected):
            raise ValueError('Há setores sem atribuição após o ajuste de contiguidade.')
        verified = defaultdict(list)
        for i in connected:
            verified[assigned[i]].append(i)
        if any(len(list(components(graph, members))) != 1 for members in verified.values()):
            raise ValueError('Há áreas desconectadas após o ajuste de contiguidade.')
    return initial, assigned, ids


def read_inputs(args):
    votes = defaultdict(Counter)
    with args.votos_filtrados_csv.open(encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            if row['nome_chave']:
                votes[row['cd_setor']][row['nome_chave']] += int(row['n_votos'])
    removed = Counter()
    with args.auditoria_csv.open(encoding='utf-8',newline='') as file:
        for row in csv.DictReader(file):
            removed[row['cd_setor']] += int(row['n_votos_removidos'])
    return votes,removed


def process(args, stage, check=lambda: None, progress=lambda value: None):
    shutil.copyfile(args.entrada,stage)
    ds = gdal.OpenEx(str(stage),gdal.OF_VECTOR|gdal.OF_UPDATE)
    layer = ds.GetLayerByName('setores_classificados')
    srs = layer.GetSpatialRef().Clone()
    votes,removed = read_inputs(args)
    municipal_codes = {feature['cd_mun'] for feature in layer}
    if any(code is None or re.fullmatch(r'[0-9]{7}', code) is None for code in municipal_codes):
        raise ValueError('CD_MUN precisa conter um código IBGE de sete dígitos em todos os setores.')
    cities = sorted(municipal_codes)
    old_index = next(i for i in range(ds.GetLayerCount())
                     if ds.GetLayerByIndex(i).GetName() == 'bairros_por_setor')
    ds.DeleteLayer(old_index)
    for name,kind in dict(nome_antes_contiguidade=S,metodo_antes_contiguidade=S,
                          id_area=S, n_votos_bairro_final=I,n_votos_isolados=I).items():
        layer.CreateField(ogr.FieldDefn(name,kind))
    output = make_layer(ds,'bairros_por_setor',srs,ogr.wkbMultiPolygon,dict(
        cd_mun=S,municipio=S,nome=S,nome_chave=S,id_area=S,n_setores=I,
        n_setores_ajustados=I,n_votos_bairro_final=I,n_votos_isolados=I,
        n_partes_geometria=I,
    ))
    audit = make_layer(ds, 'votos_isolados_por_setor', None, ogr.wkbNone,
                       dict(cd_setor=S, nome_chave=S, n_votos_removidos=I))
    coverage = ds.GetLayerByName('cobertura_municipal')
    coverage.CreateField(ogr.FieldDefn('n_setores_ajustados',I))
    coverage.CreateField(ogr.FieldDefn('n_votos_isolados',I))
    summary = {}
    ds.SetMetadataItem('FILTRO_ESPACIAL',(
        'Agrupamento por município e localidade em células de 0,002°. '
        'Componentes são ligados por distância entre células de até três passos. '
        'Se o maior tem ao menos 40 endereços com coordenadas de qualidade 1 ou 2, '
        'componentes desconectados com até 15% do seu apoio são sinalizados e seus votos removidos. '
        'Endereços sem posição confiável não são eliminados por esse filtro.'))
    ds.SetMetadataItem('CONTIGUIDADE',(
        'No mesmo município, setores com pelo menos 0,00002° de divisa comum são vizinhos. '
        'Mantém-se o componente de cada nome com mais votos para o próprio nome. '
        'Setores fora do componente principal são atribuídos a partir das áreas vizinhas, '
        'com prioridade ao percentual e número de votos locais e depois à extensão da divisa. '
        'Componentes desconectados da própria malha são tratados separadamente. '
        'id_area identifica uma área conexa no grafo. n_partes_geometria pode incluir '
        'mais de uma parte por conta de setores multipartes ou pequenas diferenças nas divisas.'))
    ds.SetMetadataItem('CRITERIO',(
        'Antes da aplicação da contiguidade, elege-se o nome mais votado por setor após o filtro espacial. '
        'A contiguidade pode alterar o vencedor inicial, preservado em nome_antes_contiguidade.'))
    ds.StartTransaction()
    with args.auditoria_csv.open(encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            row['n_votos_removidos'] = int(row['n_votos_removidos'])
            insert(audit, None, row)
    for index, city in enumerate(cities):
        check()
        progress(index / len(cities))
        layer.SetAttributeFilter(f"cd_mun = '{city}'")
        records = list(layer)
        graph = shared_edges(records, check)
        tally = [votes.get(f['cd_setor'], {}) for f in records]
        initial,assigned,components_by_node = elect(records,graph,tally)
        names = {}
        for i,feature in enumerate(records):
            names.setdefault(initial[i], Counter())[feature['nome_atribuido']] += max(
                1,tally[i].get(initial[i],0))
        groups = defaultdict(list)
        changed = 0
        for i,feature in enumerate(records):
            original, final = initial[i], assigned[i]
            code = feature['cd_setor']
            feature['nome_antes_contiguidade'] = feature['nome_atribuido']
            feature['metodo_antes_contiguidade'] = feature['metodo_atribuicao']
            if original != final:
                feature['nome_atribuido'] = names[final].most_common(1)[0][0]
                feature['metodo_atribuicao'] = 'Ajuste por contiguidade'
                changed += 1
            else:
                feature['nome_atribuido'] = names[final].most_common(1)[0][0]
            feature['id_area'] = f'{components_by_node[i]}:{final}'
            feature['n_votos_bairro_final'] = tally[i].get(final,0)
            feature['n_votos_isolados'] = removed[code]
            layer.SetFeature(feature)
            groups[components_by_node[i], final].append(i)
        city_removed = sum(removed[f['cd_setor']] for f in records)
        for (component,name),members in groups.items():
            geom = ogr.Geometry(ogr.wkbMultiPolygon)
            for i in members:
                add_polygons(geom,records[i].GetGeometryRef())
            geom = as_valid_polygons(geom.UnionCascaded())
            insert(output,geom,dict(cd_mun=city,municipio=records[0]['municipio'],
                   nome=names[name].most_common(1)[0][0],nome_chave=name,id_area=f'{component}:{name}',
                   n_setores=len(members),n_setores_ajustados=sum(initial[i]!=name for i in members),
                   n_votos_bairro_final=sum(tally[i].get(name,0) for i in members),
                   n_votos_isolados=sum(removed[records[i]['cd_setor']] for i in members),
                   n_partes_geometria=geom.GetGeometryCount()))
        summary[city] = len(groups),changed,city_removed
    layer.SetAttributeFilter(None)
    for feature in coverage:
        count,changed,city_removed = summary[feature['cd_mun']]
        feature['n_bairros'] = count
        feature['n_setores_ajustados'] = changed
        feature['n_votos_isolados'] = city_removed
        coverage.SetFeature(feature)
    ds.CommitTransaction()
    ds = None
    return (f'{sum(x[0] for x in summary.values()):,} áreas geradas, '
            f'{sum(x[1] for x in summary.values()):,} setores ajustados por contiguidade.')
