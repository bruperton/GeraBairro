"""Stream address records from CSV files or ZIP archives."""
import codecs
from contextlib import contextmanager
import csv
import io
from pathlib import Path
from zipfile import ZipFile


@contextmanager
def csv_members(path):
    if Path(path).suffix.lower() == '.zip':
        with ZipFile(path) as archive:
            members = [name for name in archive.namelist() if name.lower().endswith('.csv')]
            if not members:
                raise ValueError('O ZIP de endereços não contém um CSV.')
            yield [lambda name=name: archive.open(name) for name in members]
    else:
        yield [lambda: open(path, 'rb')]


@contextmanager
def csv_rows(opener, encoding='auto'):
    with opener() as raw:
        buffer = io.BufferedReader(raw)
        if encoding == 'auto':
            try:
                codecs.getincrementaldecoder('utf-8-sig')().decode(buffer.peek(65536), final=False)
                encoding = 'utf-8-sig'
            except UnicodeDecodeError:
                encoding = 'cp1252'
        with io.TextIOWrapper(buffer, encoding=encoding, newline='') as handle:
            first = handle.readline()
            delimiter = ';' if first.count(';') >= first.count(',') else ','
            fields = [name.strip().upper() for name in next(csv.reader([first], delimiter=delimiter), [])]
            if 'COD_SETOR' not in fields or not {'DSC_LOCALIDADE', 'DS_LOCALIDADE'} & set(fields):
                raise ValueError('O CSV precisa das colunas COD_SETOR e DSC_LOCALIDADE (ou DS_LOCALIDADE).')
            yield fields, csv.reader(handle, delimiter=delimiter)
