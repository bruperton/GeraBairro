"""Use native QGIS spatial indexes and optionally accelerate boundary analysis with Shapely."""
import math

from qgis.core import QgsGeometry, QgsPointXY, QgsRectangle, QgsSpatialIndex

try:
    from shapely import STRtree, boundary, from_wkb, intersection, length, set_precision
except ImportError:
    STRtree = None


class NearestIndex:
    def __init__(self, points):
        self.points = points
        self.index = QgsSpatialIndex()
        for i, (x, y) in enumerate(points):
            self.index.addFeature(i, QgsRectangle(x, y, x, y, False))

    def query(self, point):
        candidates = self.index.nearestNeighbor(QgsPointXY(*point), 1)
        index = min(candidates, key=lambda i: (math.dist(self.points[i], point), i))
        return math.dist(self.points[index], point), index


def shared_edges(records, check):
    wkb = [bytes(feature.GetGeometryRef().ExportToWkb()) for feature in records]
    graph = [[] for _ in records]
    if STRtree is not None:
        shapes = set_precision(from_wkb(wkb), 1e-8, mode='pointwise')
        boundaries = boundary(shapes)
        left, right = STRtree(shapes).query(shapes)
        distinct = left < right
        left, right = left[distinct], right[distinct]
        lengths = length(intersection(boundaries[left], boundaries[right]))
        for u, v, weight in zip(left, right, lengths):
            if weight >= 0.00002:
                graph[u].append((v, weight))
                graph[v].append((u, weight))
        return graph

    index = QgsSpatialIndex()
    bounds, boundaries = [], []
    for i, data in enumerate(wkb):
        geometry = QgsGeometry()
        geometry.fromWkb(data)
        snapped = geometry.snappedToGrid(1e-8, 1e-8)
        if not snapped.isEmpty():
            geometry = snapped
        bounds.append(geometry.boundingBox())
        index.addFeature(i, bounds[-1])
        boundaries.append(QgsGeometry(geometry.constGet().boundary()))
    for u, box in enumerate(bounds):
        if u % 500 == 0:
            check()
        for v in index.intersects(box):
            if v <= u:
                continue
            common = boundaries[u].intersection(boundaries[v])
            if common.lastError():
                raise ValueError('Não foi possível calcular uma divisa: ' + common.lastError())
            weight = common.length()
            if weight >= 0.00002:
                graph[u].append((v, weight))
                graph[v].append((u, weight))
    return graph
