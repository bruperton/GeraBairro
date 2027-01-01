"""Run the local processing workflow and publish its two outputs together."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from osgeo import gdal, ogr

from . import agregar, contiguidade, filtrar_votos, gerar
from .entrada import csv_members, csv_rows
from .relatorio import write_report


def record_count(value):
    return f'{value:,}'.replace(',', '.')


def run(sectors, layer_name, addresses, output, encoding, html_output, check, report):
    output, html_output = Path(output), Path(html_output)
    with (TemporaryDirectory(prefix='.bairros_cnefe_', dir=output.parent) as directory,
          TemporaryDirectory(prefix='.bairros_relatorio_', dir=html_output.parent) as report_directory):
        work = Path(directory)
        mesh = work / 'setores.gpkg'
        report(2, 'Validando a malha e o arquivo de endereços…')
        source = gdal.OpenEx(str(sectors), gdal.OF_VECTOR)
        layer = source.GetLayerByName(layer_name)
        if layer is None:
            raise ValueError('A camada de setores selecionada não existe.')
        kind = ogr.GT_Flatten(layer.GetGeomType())
        if kind not in (ogr.wkbPolygon, ogr.wkbMultiPolygon) or not layer.GetSpatialRef():
            raise ValueError('Use uma camada de polígonos de setores com sistema de referência definido.')
        definition = layer.GetLayerDefn()
        required = ('CD_SETOR', 'CD_MUN', 'NM_MUN')
        missing = [name for name in required if definition.GetFieldIndex(name) < 0]
        if missing:
            raise ValueError('Campos ausentes na malha: ' + ', '.join(missing))
        if layer.GetFeatureCount() == 0:
            raise ValueError('A camada de setores está vazia.')
        with csv_members(addresses) as members:
            usable = []
            for opener in members:
                check()
                with csv_rows(opener, encoding) as (fields, _):
                    usable.append({'LONGITUDE', 'LATITUDE', 'NV_GEO_COORD'} <= set(fields))
        spatial = any(usable)
        if not all(usable):
            report(4, 'CSV sem colunas completas de coordenadas: esses registros serão usados apenas pelo código.')
        check()
        translated = gdal.VectorTranslate(str(mesh), source, format='GPKG', layers=[layer_name],
                                          layerName='setores', dstSRS='EPSG:4674',
                                          geometryType='PROMOTE_TO_MULTI')
        if translated is None:
            raise ValueError('A malha não pôde ser preparada.')
        translated = None
        source = None

        preliminary = work / 'votos_preliminares.csv'
        filtered = work / 'votos_filtrados.csv'
        audit = work / 'auditoria.csv'
        provisional = work / 'classificacao.gpkg'
        stage = work / 'resultado.gpkg'
        common = dict(cnefe=addresses, encoding=encoding)
        check()
        report(8, 'Contando registros de todas as espécies…')
        note = agregar.run(SimpleNamespace(malha_setores=str(mesh), votos_csv=preliminary, **common), check,
                          lambda n: report(8, f'Contagem inicial: {record_count(n)} registros lidos.'))
        report(25, note)
        report(25, 'Recuperando registros por coordenadas e filtrando votos isolados…')
        note = filtrar_votos.run(SimpleNamespace(
            malha=str(mesh), votos_preliminares_csv=preliminary, votos_filtrados_csv=filtered,
            auditoria_csv=audit, usar_coordenadas=spatial, **common), check,
            lambda n: report(25, f'Filtro espacial: {record_count(n)} registros lidos.'))
        report(60, note)

        check()
        report(61, 'Eleição do bairro de cada setor…')
        note = gerar.generate(SimpleNamespace(
            malha_setores=str(mesh), votos_csv=filtered, votos_recuperados=None,
            fonte_malha=f'{Path(sectors).name} / {layer_name}',
            min_votos=5, maioria=0.50, min_com_nome=0.50), provisional, check)
        report(76, note)
        report(77, 'Corrigindo setores isolados e dissolvendo bairros…')
        note = contiguidade.process(SimpleNamespace(
            entrada=provisional, votos_filtrados_csv=filtered, auditoria_csv=audit), stage, check,
            lambda value: report(77 + int(20 * value), None))

        check()
        report(98, 'Conferindo o GeoPackage…')
        with closing(sqlite3.connect(stage)) as db:
            total, missing = db.execute(
                """SELECT count(*), sum(trim(coalesce(nome_atribuido,''))='')
                   FROM setores_classificados""").fetchone()
            assigned = db.execute('SELECT sum(n_setores) FROM bairros_por_setor').fetchone()[0]
            if not total or missing or total != assigned:
                raise ValueError('A conferência encontrou setores sem bairro ou áreas inconsistentes.')
            check()
            report(99, 'Montando o relatório HTML com os dados do GeoPackage…')
            html_stage = Path(report_directory) / 'relatorio.html'
            write_report(db, html_stage, output.name, Path(sectors).name, layer_name, Path(addresses).name)
        check()
        publish((stage, output), (html_stage, html_output))
        return note


def publish(*files):
    # Reserve both destinations before publishing to avoid overwriting existing files.
    destinations = []
    try:
        for _, target in files:
            with target.open('xb'):
                destinations.append(target)
        for staged, target in files:
            os.replace(staged, target)
    except OSError:
        for target in destinations:
            target.unlink()
        raise
