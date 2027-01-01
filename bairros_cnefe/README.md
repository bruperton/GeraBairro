# GeraBairro

GeraBairro is a QGIS 3 plugin for building estimated neighborhood polygons in Brazil from census tracts and the IBGE CNEFE address register. It assigns names by address votes, filters spatial outliers, and adjusts disconnected tracts. Outputs include a GeoPackage and an HTML audit report.

Open **Vector → GeraBairro** or use the GeraBairro toolbar icon. The [built-in help](ajuda.html) explains the inputs, output fields, and assignment rules in English and Brazilian Portuguese. The interface is in Brazilian Portuguese. GDAL comes with QGIS; Shapely 2 is an optional acceleration.

Licensed under [GPL-2.0-or-later](LICENSE). The original map icon was created by Bruno Toniolo and is included with his permission for public redistribution. IBGE is the source of the input data used by the workflow. The package does not distribute IBGE datasets.
