"""
Google Maps Timeline (iOS on-device export, user 2026-10-03) -> data/processed/maps_v2.db. No network, no API:
the export has coordinates and Google place ids but no place names (the user chose not to use the Places API).

  visits      every stay: start/end (local time as exported), place id, coordinates, Google's semantic type
  activities  every move: start/end, mode (motorcycling, walking, in train, flying ...), distance, endpoints
  places      one row per place id: where it is (Taiwan county/town from the MOI boundaries in taiwan-atlas,
              Japanese prefecture/municipality from GADM), how often / how long / at which hours he was there
  days        per local date: hours out of the home places, farthest distance from home, towns visited
  trips       runs of days whose farthest point is > TRIP_KM from every home -> destination towns / cities

Homes = places Google labelled Home / Inferred Home with at least 30 visits (豐原, 楠梓 …).
Reference data (data/ref/): tw_atlas/towns-10t.json (taiwan-atlas 2021.9.20, MIT, MOI township boundaries),
gadm/gadm41_JPN_2.json (GADM 4.1). Raw: data/raw/google/maps_timeline_ios_20261003.json (read only).
Usage: python3 src/ingest/maps_timeline.py
"""
import json
import math
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RAW = os.path.join(ROOT, "data", "raw", "google", "maps_timeline_ios_20261003.json")
REF = os.path.join(ROOT, "data", "ref")
OUT = os.path.join(ROOT, "data", "processed", "maps_v2.db")
TRIP_KM = 50
HOME_MIN_VISITS = 30
MAX_KMH = 160          # faster than this on the ground = GPS noise (HSR is ~300 km/h but rarely a single segment)
MAX_KM_GROUND = 600    # longer than Taiwan end to end, not flying
COMMUTE_KM = 100       # the HSR stops between the two homes are ~80 km from both


# ---------------------------------------------------------------- boundaries
def topo_polygons(path, obj):
    """TopoJSON (quantized, delta-encoded arcs) -> [(properties, [rings of (lon, lat)])] per geometry."""
    t = json.load(open(path, encoding="utf-8"))
    sx, sy = t["transform"]["scale"]
    tx, ty = t["transform"]["translate"]
    arcs = []
    for arc in t["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(idxs):
        pts = []
        for i in idxs:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            pts.extend(a if not pts else a[1:])
        return pts

    out = []
    for g in t["objects"][obj]["geometries"]:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]] if g["type"] == "Polygon" else []
        out.append((g["properties"], [[ring(r) for r in poly] for poly in polys]))
    return out


def geojson_polygons(path):
    out = []
    for f in json.load(open(path, encoding="utf-8"))["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        out.append((f["properties"], [[[tuple(p) for p in r] for r in poly] for poly in polys]))
    return out


def inside(pt, rings):
    """Even-odd rule over the outer ring and its holes."""
    x, y = pt
    c = False
    for r in rings:
        for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
    return c


class Locator:
    def __init__(self):
        self.areas = []                                   # (bbox, polys, label dict)
        for props, polys in topo_polygons(os.path.join(REF, "tw_atlas", "towns-10t.json"), "towns"):
            self._add(polys, {"country": "台灣", "region": props["COUNTYNAME"], "town": props["TOWNNAME"]})
        for props, polys in geojson_polygons(os.path.join(REF, "gadm", "gadm41_JPN_2.json")):
            self._add(polys, {"country": "日本", "region": props.get("NL_NAME_1") or props["NAME_1"],
                              "town": props.get("NL_NAME_2") or props["NAME_2"]})

    def _add(self, polys, label):
        xs = [p[0] for poly in polys for r in poly for p in r]
        ys = [p[1] for poly in polys for r in poly for p in r]
        if xs:
            self.areas.append(((min(xs), min(ys), max(xs), max(ys)), polys, label))

    def find(self, lon, lat):
        best, best_d = None, 1e9
        for (x0, y0, x1, y1), polys, label in self.areas:
            if x0 <= lon <= x1 and y0 <= lat <= y1:
                if any(inside((lon, lat), poly) for poly in polys):
                    return dict(label, exact=1)
            # nearest bbox as a fallback for points just off a simplified coastline
            d = max(x0 - lon, 0, lon - x1) + max(y0 - lat, 0, lat - y1)
            if d < best_d:
                best, best_d = label, d
        if best and best_d < 0.05:                        # ~5 km
            return dict(best, exact=0)
        for name, (la0, la1, lo0, lo1) in BOXES.items():  # places seen once or twice: country only
            if la0 <= lat <= la1 and lo0 <= lon <= lo1:
                return {"country": name, "region": "", "town": "", "exact": 0}
        return {"country": "其他", "region": "", "town": "", "exact": 0}


BOXES = {"澳門": (22.10, 22.22, 113.52, 113.60), "香港": (22.15, 22.57, 113.83, 114.43)}


# ---------------------------------------------------------------- helpers
def geo(s):
    lat, lon = (float(v) for v in str(s).replace("geo:", "").split(","))
    return lat, lon


def km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------- main
def main():
    raw = json.load(open(RAW, encoding="utf-8"))
    loc = Locator()
    visits, acts = [], []
    for x in raw:
        if "visit" in x:
            t = x["visit"]["topCandidate"]
            lat, lon = geo(t["placeLocation"])
            visits.append({"start": x["startTime"], "end": x["endTime"], "place_id": t.get("placeID"), "lat": lat,
                           "lon": lon, "semantic": t.get("semanticType"), "prob": float(t.get("probability") or 0)})
        elif "activity" in x:
            a = x["activity"]
            s, e = geo(a["start"]), geo(a["end"])
            mode = (a.get("topCandidate") or {}).get("type")
            dist = float(a.get("distanceMeters") or 0) / 1000
            hours = max((ts(x["endTime"]) - ts(x["startTime"])).total_seconds() / 3600, 1 / 60)
            # early exports have GPS jumps of thousands of km "in a passenger vehicle": keep them, but flag them
            noise = int(mode != "flying" and (dist / hours > MAX_KMH or dist > MAX_KM_GROUND))
            acts.append({"start": x["startTime"], "end": x["endTime"], "mode": mode, "km": dist, "s_lat": s[0],
                         "s_lon": s[1], "e_lat": e[0], "e_lon": e[1], "noise": noise})

    # places
    by_place = defaultdict(list)
    for v in visits:
        by_place[v["place_id"]].append(v)
    places = {}
    for pid, vs in by_place.items():
        lat = sorted(v["lat"] for v in vs)[len(vs) // 2]
        lon = sorted(v["lon"] for v in vs)[len(vs) // 2]
        hours, night, weekday_day, sem = 0.0, 0, 0, Counter()
        for v in vs:
            a, b = ts(v["start"]), ts(v["end"])
            hours += max(0, (b - a).total_seconds()) / 3600
            night += a.hour >= 21 or b.hour <= 6 or (b - a) > timedelta(hours=8)
            weekday_day += a.weekday() < 5 and 8 <= a.hour < 18
            sem[v["semantic"]] += 1
        where = loc.find(lon, lat)
        places[pid] = {"place_id": pid, "lat": lat, "lon": lon, "visits": len(vs), "hours": round(hours, 1),
                       "first": min(v["start"] for v in vs)[:10], "last": max(v["end"] for v in vs)[:10],
                       "night_share": round(night / len(vs), 2), "weekday_day_share": round(weekday_day / len(vs), 2),
                       "semantic": ",".join(k for k, _ in sem.most_common() if k and k != "Unknown"), **where}
    homes = [p for p in places.values() if p["visits"] >= HOME_MIN_VISITS and "Home" in p["semantic"]]
    home_pts = [(p["lat"], p["lon"]) for p in homes]

    # days: farthest point from the nearest home
    days = defaultdict(lambda: {"max_km": 0.0, "towns": Counter(), "foreign": Counter(), "out_h": 0.0, "far": None,
                                "homes": set()})
    home_ids = {p["place_id"] for p in homes}
    for v in visits:
        d = v["start"][:10]
        p = places[v["place_id"]]
        if v["place_id"] in home_ids:
            days[d]["homes"].add(v["place_id"])
        dist = min(km((v["lat"], v["lon"]), h) for h in home_pts) if home_pts else 0
        day = days[d]
        if dist > day["max_km"]:
            day["max_km"], day["far"] = dist, v["place_id"]
        if p["town"]:
            day["towns"][f"{p['region']}{p['town']}"] += 1
        if p["country"] != "台灣":
            day["foreign"][f"{p['region']}{p['town']}" or p["country"]] += 1
        if v["place_id"] not in home_ids:
            day["out_h"] += max(0, (ts(v["end"]) - ts(v["start"])).total_seconds()) / 3600

    # trips: consecutive away days (a one-day gap is bridged: the day of travel back often has no far visit).
    # The 台中 <-> 高雄 commute (stops at 烏日 / 嘉義 HSR) is not a trip: both homes within the day before, the day
    # itself and the day after, and nothing farther than COMMUTE_KM from a home.
    def commute(d):
        dt = datetime.fromisoformat(d)
        near = set().union(*(days[(dt + timedelta(days=k)).date().isoformat()]["homes"]
                             for k in (-1, 0, 1) if (dt + timedelta(days=k)).date().isoformat() in days))
        return len(near) >= 2 and days[d]["max_km"] <= COMMUTE_KM

    away = sorted(d for d, x in list(days.items()) if x["max_km"] > TRIP_KM and not commute(d))
    trips, cur = [], []
    for d in away:
        if cur and (datetime.fromisoformat(d) - datetime.fromisoformat(cur[-1])).days > 2:
            trips.append(cur)
            cur = []
        cur.append(d)
    if cur:
        trips.append(cur)
    trip_rows = []
    for t in trips:
        towns = Counter()
        countries = Counter()
        mx = 0
        for d in t:
            towns.update(days[d]["towns"])
            mx = max(mx, days[d]["max_km"])
            fp = places.get(days[d]["far"])
            if fp:
                countries[fp["country"]] += 1
        flights = sum(1 for a in acts if a["mode"] == "flying" and t[0] <= a["start"][:10] <= t[-1])
        foreign = Counter()
        for d in t:
            foreign.update(days[d]["foreign"])
        if foreign:                                       # a trip abroad is named after the places abroad
            countries = Counter({c: n for c, n in countries.items() if c != "台灣"}) or Counter({"其他": 1})
            towns = foreign
        trip_rows.append({"start": t[0], "end": t[-1], "days": (datetime.fromisoformat(t[-1]) - datetime.fromisoformat(t[0])).days + 1,
                          "max_km": round(mx), "country": countries.most_common(1)[0][0] if countries else "",
                          "flights": flights, "towns": "、".join(k for k, _ in towns.most_common(6))})

    # write
    if os.path.exists(OUT):
        os.remove(OUT)
    db = sqlite3.connect(OUT)
    db.executescript("""
      CREATE TABLE visits (start TEXT, end TEXT, place_id TEXT, lat REAL, lon REAL, semantic TEXT, prob REAL);
      CREATE TABLE activities (start TEXT, end TEXT, mode TEXT, km REAL, s_lat REAL, s_lon REAL, e_lat REAL, e_lon REAL,
                               noise INT);
      CREATE TABLE places (place_id TEXT PRIMARY KEY, lat REAL, lon REAL, visits INT, hours REAL, first TEXT, last TEXT,
                           night_share REAL, weekday_day_share REAL, semantic TEXT, country TEXT, region TEXT, town TEXT,
                           exact INT, is_home INT);
      CREATE TABLE days (date TEXT PRIMARY KEY, max_km REAL, out_hours REAL, far_place TEXT, towns TEXT);
      CREATE TABLE trips (start TEXT, end TEXT, days INT, max_km INT, country TEXT, flights INT, towns TEXT);
      CREATE INDEX v_start ON visits(start); CREATE INDEX a_start ON activities(start);
    """)
    db.executemany("INSERT INTO visits VALUES (:start,:end,:place_id,:lat,:lon,:semantic,:prob)", visits)
    db.executemany("INSERT INTO activities VALUES (:start,:end,:mode,:km,:s_lat,:s_lon,:e_lat,:e_lon,:noise)", acts)
    for p in places.values():
        p["is_home"] = int(p["place_id"] in home_ids)
    db.executemany("INSERT INTO places VALUES (:place_id,:lat,:lon,:visits,:hours,:first,:last,:night_share,"
                   ":weekday_day_share,:semantic,:country,:region,:town,:exact,:is_home)", places.values())
    db.executemany("INSERT INTO days VALUES (?,?,?,?,?)",
                   [(d, round(x["max_km"], 1), round(x["out_h"], 1), x["far"], "、".join(k for k, _ in x["towns"].most_common(5)))
                    for d, x in sorted(days.items())])
    db.executemany("INSERT INTO trips VALUES (:start,:end,:days,:max_km,:country,:flights,:towns)", trip_rows)
    db.commit()
    print(f"visits {len(visits)}, activities {len(acts)}, places {len(places)} "
          f"(located exactly {sum(p['exact'] for p in places.values())}, other {sum(p['country'] == '其他' for p in places.values())}), "
          f"homes {[(p['region'] + p['town'], p['visits']) for p in homes]}, days {len(days)}, trips {len(trip_rows)}")


if __name__ == "__main__":
    main()
