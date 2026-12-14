# Road data

Built by `tools/build_roads.py` from OpenStreetMap. Do not edit by hand; rebuild when the partner or
store list changes.

- `table.json`: drive minutes (free-flow car speed) and road miles between every pair of stops, each
  stop's snapped road position, and when the table was built.
- `graph.npz`: the drive network around the stops, used to draw routes along the roads.

Contains information from OpenStreetMap, &copy; OpenStreetMap contributors, which is made available
under the Open Database License (ODbL): https://www.openstreetmap.org/copyright
