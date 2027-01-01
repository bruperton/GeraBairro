"""Spatially match CNEFE records whose tract code is absent from the input layer."""
from collections import defaultdict
from functools import lru_cache
import math

from osgeo import gdal, ogr

from .agregar import normalize

gdal.UseExceptions()
ogr.UseExceptions()


def spatial_locator(layer, needed_cities, check=lambda: None):
    grid = defaultdict(list)
    sector_shapes = []
    city_names = {}
    scale = 200
    layer.ResetReading()
    for index, feature in enumerate(layer):
        if index % 1000 == 0:
            check()
        city = feature['CD_MUN']
        if city not in needed_cities:
            continue
        city_names[city] = normalize(feature['NM_MUN'])
        shape = feature.GetGeometryRef().Clone()
        if not shape.IsValid():
            shape = shape.MakeValid()
        code = str(feature['CD_SETOR']).removesuffix('P')
        sector_shapes.append((shape, shape.CreatePreparedGeometry()))
        prepared = sector_shapes[-1][1]
        west, east, south, north = shape.GetEnvelope()
        for x in range(math.floor(west*scale), math.floor(east*scale)+1):
            for y in range(math.floor(south*scale), math.floor(north*scale)+1):
                grid[city, x, y].append((code, prepared))

    point = ogr.Geometry(ogr.wkbPoint)

    @lru_cache(maxsize=100_000)
    def locate(city, lon_text, lat_text):
        if not sector_shapes:
            return None
        try:
            lon, lat = float(lon_text), float(lat_text)
        except ValueError:
            return None
        if not (-75 < lon < -28 and -35 < lat < 6):
            return None
        point.SetPoint_2D(0, lon, lat)
        hits = {code for code, prepared in grid.get(
            (city, math.floor(lon*scale), math.floor(lat*scale)), ())
                if prepared.Contains(point)}
        return next(iter(hits)) if len(hits) == 1 else None

    return locate, city_names
