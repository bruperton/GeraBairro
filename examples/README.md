# Synthetic test data

These files contain **fictional tracts and address records**. The codes and coordinates use the format expected by the plugin. They do not represent actual IBGE tracts, households, or addresses.

In QGIS, select `tracts.geojson` as the tract layer and `addresses.csv` as the address file. Write the outputs to new paths.

Expected result: **5 classified tracts**, **2 contiguous areas**, and **10 excluded votes**. Vila Exemplo should have two tracts, Jardim Modelo three. The ten votes in the last tract for Vila Exemplo form the isolated group, so that tract takes the name of its nearest elected neighbor.
