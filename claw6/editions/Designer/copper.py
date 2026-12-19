import itertools

def copper(path):
    import shapely as sh
    from gerbonara import GerberFile
    from shapely.geometry import LineString, Polygon

    obj = GerberFile.open(path)
    result = Polygon()
    primitives = (p for o in obj.objects for p in o.to_primitives(unit="mm"))
    for dark, items in itertools.groupby(primitives, lambda x: x.polarity_dark):
        group = []
        for p in items:
            if type(p).__name__ == "Line":
                shape = LineString([(p.x1, p.y1), (p.x2, p.y2)]).buffer(
                    p.width / 2, quad_segs=32
                )
            else:
                pts = p.to_arc_poly().approximate_arcs(0.001).outline
                if len(pts) < 3:
                    raise ValueError("Degenerate Gerber primitive")
                shape = sh.make_valid(Polygon(pts))
            group.append(shape)
        geom = sh.union_all(group)
        result = result.union(geom) if dark else result.difference(geom)
    return list(sh.get_parts(result))


