# GeraBairro

GeraBairro is a QGIS plugin that builds **estimated neighborhood polygons** in Brazil from census tracts and the 2022 IBGE CNEFE address register. It replaces a manual collection of municipal layers with a reproducible procedure based on nationwide input sources. Its GeoPackage includes classified tracts, dissolved areas, coverage by municipality, and an audit of excluded spatial outliers. The HTML report summarizes the results.

## Use in QGIS

- Install a release ZIP using **Plugins → Manage and Install Plugins → Install from ZIP**. Open **Vector → GeraBairro**, **Plugins → GeraBairro**, or click the toolbar icon.
- Choose a census tract layer and a CNEFE CSV or the original ZIP with CSV. Choose new output paths for the GeoPackage and HTML report.
- Use the [bilingual user guide](bairros_cnefe/ajuda.html) for field requirements and methodology. The interface is in Brazilian Portuguese. The **Salvar guia em PDF…** menu action creates a local PDF on demand.
- Try the [synthetic example](examples/README.md) before running a large dataset.

The plugin is for QGIS 3.28–3.99 and uses the GDAL Python bindings included with QGIS. QGIS 3.40 was used for Linux testing. Shapely 2 can accelerate boundary analysis. When it is absent, GeraBairro uses the native QGIS spatial index and does not require a separate Python package or account. All analysis runs locally. The inputs must follow the Brazilian IBGE schemas.

## Desenvolvimento e publicação

A pasta importável `bairros_cnefe` é o código instalado pelo QGIS. Ela mantém o identificador das instalações anteriores. Os dados de teste são fictícios e ficam em `examples`. As etapas de publicação e geração do ZIP estão em [PUBLICACAO.md](PUBLICACAO.md).

Código distribuído sob [GPL-2.0-or-later](LICENSE). Ícone de mapa criado por Bruno Toniolo e incluído com sua autorização para redistribuição pública. O plugin utiliza como insumos arquivos do IBGE fornecidos pelo usuário.
