"""Truck-day planner for a food bank: one optimized plan for the whole fleet.

It folds three jobs that are planned separately today into one model:

  1. Scheduled partner deliveries (from the printed delivery sheet).
  2. Grocery-store pickups (the retail route).
  3. Near-date pallets in the warehouse, matched to partners who will hand
     them out before they go bad, riding along on trucks already going that
     way, or handed over at the dock to partners already coming in.

Step 1 (CP-SAT) matches near-date pallets to partners. Step 2 (the OR-Tools
routing solver) builds every truck's route, with time windows, pallet and
cold-pallet capacity, and driver shifts, and decides which optional stops
are worth the drive.

Everything here runs on the invented sample data from the Impact Lab repo.
Locations, store hours, truck sizes and the dollar-free "value of food" are
made up and labelled as such in ASSUMPTIONS.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path

from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from ortools.sat.python import cp_model

import roads

HERE = Path(__file__).resolve().parent
def _find_data() -> Path:
    """MCFB_DATA if set, else the Impact Lab repo cloned beside this folder or beside its parent."""
    if os.environ.get("MCFB_DATA"):
        return Path(os.environ["MCFB_DATA"])
    for base in (HERE.parent, HERE.parent.parent):
        p = base / "impact-labs-december-2026" / "data"
        if p.exists():
            return p
    return HERE.parent / "impact-labs-december-2026" / "data"


DATA = _find_data()

DAY = "2026-12-11"          # the morning the inventory snapshot was taken
DAY_ORDINAL = 11            # day of month, for "days from today" arithmetic

# --- Geography (invented stand-in for a maps API) --------------------------
# Approximate ZIP centroids. Every partner and store gets a stable jitter
# around its ZIP centroid, so the map looks real but no real site is shown.
ZIP_LATLON = {
    "77301": (30.315, -95.455), "77302": (30.235, -95.360), "77303": (30.380, -95.385),
    "77304": (30.330, -95.530), "77306": (30.285, -95.320), "77316": (30.310, -95.670),
    "77318": (30.440, -95.555), "77354": (30.225, -95.655), "77355": (30.170, -95.760),
    "77356": (30.430, -95.630), "77357": (30.160, -95.190), "77362": (30.160, -95.680),
    "77365": (30.110, -95.265), "77378": (30.440, -95.430), "77380": (30.145, -95.470),
    "77381": (30.180, -95.505), "77382": (30.205, -95.555), "77384": (30.230, -95.490),
    "77385": (30.190, -95.430), "77386": (30.120, -95.420), "77873": (30.560, -95.860),
}
WAREHOUSE = {"id": "WH", "name": "MCFB warehouse (approx.)", "lat": 30.170, "lon": -95.445}

ROAD_FACTOR = 1.35      # fallback: road miles per straight-line mile
SPEED_MPH = 32          # fallback: average including lights and town driving
TRUCK_SLOWDOWN = 1.3    # box truck time / OpenStreetMap free-flow car time (lights, turns, traffic)
PARK_MIN = 4            # parking and backing in at each stop


def jitter(key: str, lat: float, lon: float, km: float = 2.5) -> tuple[float, float]:
    h = hashlib.sha1(key.encode()).digest()
    a = h[0] / 255 * 2 * math.pi
    r = (h[1] / 255) ** 0.5 * km
    return lat + r * math.cos(a) / 111.0, lon + r * math.sin(a) / (111.0 * math.cos(math.radians(lat)))


def straight_miles(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h)) * ROAD_FACTOR


def road_miles(a, b) -> float:
    """Road miles from the OpenStreetMap table when both stops are in it, else the straight-line estimate."""
    r = roads.lookup(a, b)
    return r[1] if r else straight_miles(a, b)


def drive_min(a, b) -> int:
    if a is b or (a["lat"] == b["lat"] and a["lon"] == b["lon"]):
        return 0
    r = roads.lookup(a, b)
    if r:
        return round(r[0] * TRUCK_SLOWDOWN) + PARK_MIN
    return round(straight_miles(a, b) / SPEED_MPH * 60) + PARK_MIN


def leg_path(a, b) -> list:
    """The leg's shape for the map: along roads when available, else a straight line."""
    return roads.path(a, b) or [[a["lat"], a["lon"]], [b["lat"], b["lon"]]]


def hm(t: int) -> str:
    t = round(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def parse_hm(s: str) -> int:
    h, m = s.strip().split(":")
    return int(h) * 60 + int(m)


# --- Food constants (invented) ----------------------------------------------
COLD_CATEGORIES = {"Produce", "Dairy", "Meat / protein", "Deli / prepared"}
LBS_PER_PALLET_COLD = 800
LBS_PER_PALLET_DRY = 550      # bread and mixed dry are bulky
P = 10                        # capacity units: tenths of a pallet

DEFAULT_FLEET = [
    {"id": "T1", "driver": "Driver A", "kind": "26 ft reefer", "pallets": 12, "cold": True, "start": "07:00", "end": "15:30", "on": True},
    {"id": "T2", "driver": "Driver B", "kind": "26 ft reefer", "pallets": 12, "cold": True, "start": "07:00", "end": "15:30", "on": True},
    {"id": "T3", "driver": "Driver C", "kind": "26 ft reefer", "pallets": 12, "cold": True, "start": "07:00", "end": "15:30", "on": True},
    {"id": "T4", "driver": "Driver D", "kind": "26 ft reefer", "pallets": 12, "cold": True, "start": "07:00", "end": "15:30", "on": True},
    {"id": "T5", "driver": "Driver E", "kind": "Retail reefer", "pallets": 10, "cold": True, "start": "10:00", "end": "18:30", "on": True},
    {"id": "T6", "driver": "Spare", "kind": "Older reefer", "pallets": 10, "cold": True, "start": "07:30", "end": "16:00", "on": False},
]

DEFAULT_SETTINGS = {
    "fleet": DEFAULT_FLEET,
    "lbs_per_truck_hour": 600,    # how many lb rescued justify one hour of truck time
    "truck_fixed_min": 45,        # cost of sending one more truck, in minutes
    "near_date_days": 3,          # pallets with this many days left or fewer are offered
    "storage_mode": "file",       # file: trust the partner list's cooler/freezer; ignore: don't use it
    "include_unknown_partners": False,   # offer to partners whose same-day answer is blank
    "lbs_per_household": 30,
    "include_mobile_market": True,
    "time_limit_s": 1,             # 1 s keeps the demo snappy; raise for slightly better routes
    "rejected_offers": [],        # "PALLET|PARTNER" pairs staff turned down
    "window_overrides": {},       # stop id -> ["HH:MM","HH:MM"]
    "extra_lbs": {},              # store id -> extra lb of bakery today
    "closed_stops": [],           # stop ids not available today
    "pallet_counts": {},          # partner id -> [dry, cooler, freezer] from the afternoon count
}

ASSUMPTIONS = [
    "Locations are invented: each partner and store sits near the centre of its ZIP code. A real build would use addresses.",
    (f"Drive time and miles follow OpenStreetMap roads (fastest path at free-flow car speeds, times x {TRUCK_SLOWDOWN} for a box truck), "
     f"plus {PARK_MIN} minutes to park. No live traffic. Road table built {roads.info()['built']}; rebuild it with tools/build_roads.py when stops change."
     if roads.available() else
     f"Drive time = straight-line distance x {ROAD_FACTOR} at {SPEED_MPH} mph, plus {PARK_MIN} minutes to park. No traffic. "
     "(Run tools/build_roads.py for road-based times.)"),
    "The warehouse location is approximate.",
    "Truck sizes, driver shifts and the spare truck are invented. Every truck is a reefer that can carry dry and cold food; switch the fleet editor's capacity to model smaller trucks.",
    f"Store pallets: {LBS_PER_PALLET_COLD} lb per cold pallet, {LBS_PER_PALLET_DRY} lb per dry pallet.",
    "Expected store pounds come from the same store last week (Friday where available). 'Extra bread' on the sheet adds 400 lb.",
    "Store pickup windows are invented: 10:00-18:00; stores noted 'closed early' on the sheet close at 15:00.",
    "Partners receive near-date food 08:00-16:00, or at least 30 minutes before doors open if they distribute today.",
    "Pallet days left come from the sample file's estimate, not an MCFB rule. Expired pallets go to a food-safety list for staff, never to a partner.",
    "Partner cooler/freezer data is treated as a guess. Every cold offer is flagged for staff to confirm by phone.",
    "Service time: 15 min + 4 min per pallet at a delivery, 15 min + 2 min per pallet at a store, 10 min + 4 min per pallet for an added offer.",
]


# --- Loading ----------------------------------------------------------------

def read(name):
    with open(DATA / name, newline="") as f:
        return list(csv.DictReader(f))


def place(key, zip_):
    lat, lon = ZIP_LATLON.get(zip_, (WAREHOUSE["lat"], WAREHOUSE["lon"]))
    return jitter(key, lat, lon)


_WORLD = {"key": None, "value": None}


def load_world():
    """Read the export files, once, and again only when a file changes."""
    names = ["shared_partners.csv", "shared_distribution_calendar.csv", "p3_delivery_sheets.csv",
             "p1_store_pickups_week.csv", "p3_orders.csv", "p1_inventory_on_hand.csv"]
    key = tuple((DATA / n).stat().st_mtime for n in names)
    if _WORLD["key"] != key:
        _WORLD["value"], _WORLD["key"] = _load_world(), key
    return _WORLD["value"]


def _load_world():
    partners = {}
    for r in read("shared_partners.csv"):
        lat, lon = place(r["partner_id"], r["zip"])
        r["lat"], r["lon"] = lat, lon
        partners[r["partner_id"]] = r

    calendar = [r for r in read("shared_distribution_calendar.csv") if r["cancelled"] == "no"]

    sheet = [r for r in read("p3_delivery_sheets.csv") if r["date"] == DAY]

    pickups = read("p1_store_pickups_week.csv")
    stores = {}
    for r in pickups:
        s = stores.setdefault(r["store_id"], {"id": r["store_id"], "type": r["store_type"], "zip": r["store_zip"],
                                              "chain": r["chain"], "rows": []})
        s["rows"].append(r)
    for s in stores.values():
        s["lat"], s["lon"] = place(s["id"], s["zip"])

    orders = read("p3_orders.csv")
    inventory = read("p1_inventory_on_hand.csv")
    return partners, calendar, sheet, stores, orders, inventory


def expected_store_load(store):
    """Expected lb by cold/dry for a Friday, from last week's pickups."""
    rows = [r for r in store["rows"] if r["collected_by"].startswith("MCFB") and int(r["pounds"]) > 0]
    fri = [r for r in rows if r["weekday"] == "Fri"]
    use = fri or rows
    days = len({r["pickup_date"] for r in use}) or 1
    cold = sum(int(r["pounds"]) for r in use if r["category_as_entered"] in COLD_CATEGORIES) / days
    dry = sum(int(r["pounds"]) for r in use if r["category_as_entered"] not in COLD_CATEGORIES) / days
    return round(cold), round(dry)


# --- Building the day's stops ----------------------------------------------

def build_stops(settings, partners, calendar, sheet, stores):
    """Return (deliveries, store_stops, flags)."""
    flags = []
    overrides = settings.get("window_overrides", {})
    closed = set(settings.get("closed_stops", []))

    # Scheduled deliveries: merge orders to the same partner into one stop.
    by_partner = {}
    for r in sheet:
        if r["stop_type"] != "Delivery":
            continue
        pid = r["who"]
        a, b = (parse_hm(x) for x in r["window_given"].split("-"))
        d = by_partner.get(pid)
        if d is None:
            p = partners[pid]
            d = by_partner[pid] = {
                "id": pid, "kind": "delivery", "name": f"{p['label']} ({p['type']})", "partner": pid,
                "lat": p["lat"], "lon": p["lon"], "zip": p["zip"], "town": p["town"],
                "orders": [], "dry": 0, "ref": 0, "frz": 0, "open": a, "close": b,
                "sheet_driver": r["driver"], "notes": [],
            }
        else:
            flags.append({"level": "win", "text": f"{pid} has two orders on today's sheet ({d['orders'][0]} with "
                          f"{d['sheet_driver']}, {r['order_no']} with {r['driver']}). Merged into one stop: one truck, one trip."})
            d["open"], d["close"] = min(d["open"], a), max(d["close"], b)
        d["orders"].append(r["order_no"])
        d["dry"] += int(r["pallets_dry"] or 0)
        d["ref"] += int(r["pallets_refrigerated"] or 0)
        d["frz"] += int(r["pallets_frozen"] or 0)
        if r["handwritten_note"]:
            d["notes"].append(r["handwritten_note"])

    counts = settings.get("pallet_counts") or {}
    used_counts = set()

    def apply_count(d):
        """Replace ordered pallets with the afternoon physical count, if there is one."""
        c = counts.get(d["partner"])
        if not c:
            return
        used_counts.add(d["partner"])
        new = [float(c[0]), float(c[1]), float(c[2])]
        old = [d["dry"], d["ref"], d["frz"]]
        d["dry"], d["ref"], d["frz"] = new
        d["counted"] = True
        if new != old:
            fmt = lambda v: f"{v[0]:g} dry / {v[1]:g} cooler / {v[2]:g} freezer"
            d["notes"].append(f"Counted {fmt(new)} (ordered {fmt(old)})")
            flags.append({"level": "info", "text": f"{d['id']}: pallet count {fmt(new)} differs from the order ({fmt(old)}). The plan uses the count."})

    for d in by_partner.values():
        apply_count(d)

    for d in by_partner.values():
        p = partners[d["partner"]]
        if d["ref"] and p["has_cooler"] != "yes":
            flags.append({"level": "check", "text": f"{d['id']} gets {d['ref']} refrigerated pallet(s) today, but the partner list says no cooler. Ask before the truck leaves."})
        if d["frz"] and p["has_freezer"] != "yes":
            flags.append({"level": "check", "text": f"{d['id']} gets {d['frz']} frozen pallet(s) today, but the partner list says no freezer."})
        if d["dry"] + d["ref"] + d["frz"] == 0:
            d["dry"] = 0.5
            d["sheet_zero"] = True
            flags.append({"level": "check", "text": f"{d['id']} is on the sheet with 0 pallets. Planned as half a pallet; check the order."})
        if any("not ready" in n.lower() for n in d["notes"]):
            flags.append({"level": "info", "text": f"{d['id']}: last time the agency wasn't ready and the driver came back. Worth a call-ahead."})

    # Mobile market today (from the distribution calendar).
    if settings.get("include_mobile_market", True):
        for c in calendar:
            if c["date"] == DAY and c["distribution_type"] == "Mobile market":
                p = partners[c["partner_id"]]
                drop = parse_hm(c["food_drop_time"] or c["start_time"])
                n = int(c["pallets_planned"] or 8)
                mid = "MM-" + c["partner_id"]
                by_partner[mid] = {
                    "id": mid, "kind": "delivery", "name": f"Mobile market at {p['label']}", "partner": c["partner_id"],
                    "lat": p["lat"], "lon": p["lon"], "zip": p["zip"], "town": p["town"], "orders": ["mobile market"],
                    "dry": n - 3, "ref": 3, "frz": 0, "open": drop - 60, "close": drop,
                    "sheet_driver": None, "notes": [f"Pallet drop by {hm(drop)}, {c['expected_households']} households expected"],
                    "households": int(c["expected_households"] or 0),
                }

    # Store pickups on today's retail sheet.
    store_stops = []
    for r in sheet:
        if r["stop_type"] != "Store pickup":
            continue
        s = stores[r["who"]]
        cold, dry = expected_store_load(s)
        note = r["handwritten_note"]
        if "extra bread" in note:
            dry += 400
        dry += int(settings.get("extra_lbs", {}).get(s["id"], 0))
        a, b = 10 * 60, (15 * 60 if "closed early" in note else 18 * 60)
        store_stops.append({
            "id": s["id"], "kind": "store", "name": f"Store {s['id']} ({s['chain']}, {s['type']})",
            "lat": s["lat"], "lon": s["lon"], "zip": s["zip"], "open": a, "close": b,
            "cold_lbs": cold, "dry_lbs": dry, "lbs": cold + dry,
            "cold_pal": round(cold / LBS_PER_PALLET_COLD, 1), "dry_pal": round(dry / LBS_PER_PALLET_DRY, 1),
            "sheet_driver": r["driver"],
            "notes": ["Closes early today: be there by 15:00"] if "closed early" in note
                     else ["Extra bread today"] if "extra bread" in note else ([note] if note else []),
        })

    for d in by_partner.values():
        if d["id"].startswith("MM-"):
            apply_count(d)
    for pid in counts:
        if pid not in used_counts:
            flags.append({"level": "check", "text": f"The pallet count sheet lists {pid}, but there is no delivery for it today. Not planned; check the sheet."})
    if counts:
        missing = [d["id"] for d in by_partner.values() if not d.get("counted")]
        if missing:
            flags.append({"level": "check", "text": f"No pallet count for {', '.join(missing)}. Planned from the order instead."})

    for st in list(by_partner.values()) + store_stops:
        if st["id"] in overrides:
            st["open"], st["close"] = (parse_hm(x) for x in overrides[st["id"]])
            st["notes"].append(f"Window changed today: {overrides[st['id']][0]}-{overrides[st['id']][1]}")

    deliveries = [d for d in by_partner.values() if d["id"] not in closed]
    store_stops = [s for s in store_stops if s["id"] not in closed]
    return deliveries, store_stops, flags


# --- Step 1: match near-date pallets to partners -----------------------------

def urgency(days):
    return 2.0 if days <= 1 else 1.5 if days == 2 else 1.0


def match_near_date(settings, partners, calendar, orders, inventory, deliveries, stores_today):
    max_days = int(settings["near_date_days"])
    storage_mode = settings["storage_mode"]
    include_unknown = settings["include_unknown_partners"]
    rejected = set(settings.get("rejected_offers", []))
    lb_hh = settings["lbs_per_household"]

    pallets, expired = [], []
    for r in inventory:
        if not r["est_days_left"]:
            continue
        d = int(r["est_days_left"])
        cases = int(r["cases_on_hand"])
        free = cases - int(r["cases_on_open_orders"] or 0)
        if free <= 0:
            continue
        frac = free / cases
        item = {"pallet": r["pallet_id"], "item": r["item_description"], "storage": r["storage"],
                "days": d, "lbs": round(int(r["lbs"]) * frac), "pal": round(frac, 1), "location": r["location"],
                "basis": r["est_basis"], "cases": free}
        if d < 0:
            expired.append(item)
        elif d <= max_days:
            pallets.append(item)

    # Who is distributing soon (next distribution per partner).
    next_dist = {}
    for c in sorted(calendar, key=lambda c: (c["date"], c["start_time"])):
        next_dist.setdefault(c["partner_id"], c)

    dock_today = {}
    for o in orders:
        if o["requested_date"] == DAY and o["delivery_or_pickup"] == "Pickup":
            dock_today.setdefault(o["partner_id"], o["time_partner_chose"])
    delivery_ids = {d["partner"]: d for d in deliveries}
    anchors = [WAREHOUSE] + deliveries + stores_today

    cands = []   # (pallet, partner_id, channel, value, why)
    for it in pallets:
        last_day = DAY_ORDINAL + max(it["days"] - 1, 0)
        for pid, c in next_dist.items():
            p = partners[pid]
            day = int(c["date"][-2:])
            if not (DAY_ORDINAL <= day <= last_day):
                continue
            ans = p["can_take_same_day_offer"]
            if ans == "no" or (ans == "" and not include_unknown):
                continue
            if f"{it['pallet']}|{pid}" in rejected:
                continue
            if storage_mode == "file":
                if it["storage"] == "Refrigerated" and p["has_cooler"] != "yes":
                    continue
                if it["storage"] == "Frozen" and p["has_freezer"] != "yes":
                    continue
            if pid in dock_today:
                channel, extra = "dock", 0
            elif pid in delivery_ids or ("MM-" + pid) in delivery_ids:
                channel, extra = "ride-along", 10
            else:
                channel = "detour"
                extra = 2 * min(drive_min(p, a) for a in anchors) + 10
            value = it["lbs"] * urgency(it["days"]) * 60 / settings["lbs_per_truck_hour"]
            if value <= extra:
                continue
            cands.append({"pallet": it, "pid": pid, "dist": c, "channel": channel, "cost": extra, "value": value,
                          "answer": ans or "unknown"})

    m = cp_model.CpModel()
    x = [m.NewBoolVar("") for _ in cands]
    by_pallet, by_partner = defaultdict(list), defaultdict(list)
    for i, c in enumerate(cands):
        by_pallet[c["pallet"]["pallet"]].append(i)
        by_partner[c["pid"]].append(i)
    for ids in by_pallet.values():
        m.Add(sum(x[i] for i in ids) <= 1)
    for pid, ids in by_partner.items():
        p, c0 = partners[pid], cands[ids[0]]["dist"]
        hh = int(c0["expected_households"] or 0)
        cap_lbs = max(hh * lb_hh, 300)
        m.Add(sum(x[i] * cands[i]["pallet"]["lbs"] for i in ids) <= cap_lbs)
        cold_ids = [i for i in ids if cands[i]["pallet"]["storage"] != "Dry"]
        if storage_mode == "file" and cold_ids:
            cap = float(p["cold_storage_pallets"] or 0)
            m.Add(sum(x[i] * round(cands[i]["pallet"]["pal"] * P) for i in cold_ids) <= round(max(cap, 0.5) * P))
        m.Add(sum(x[i] for i in ids) <= 3)
        # A detour stop is paid once per partner, not per pallet.
    stop = {pid: m.NewBoolVar("") for pid in by_partner}
    for pid, ids in by_partner.items():
        for i in ids:
            m.AddImplication(x[i], stop[pid])
    pref = {"yes": 1.0, "call first": 0.85, "unknown": 0.7}
    m.Maximize(sum(x[i] * round(10 * c["value"] * pref[c["answer"]]) for i, c in enumerate(cands))
               - sum(stop[pid] * round(10 * cands[ids[0]]["cost"]) for pid, ids in by_partner.items()))
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = 1
    s.parameters.relative_gap_limit = 0.01   # within 1% of the best match is plenty
    s.Solve(m)
    chosen = [c for i, c in enumerate(cands) if s.Value(x[i])]

    matched = {c["pallet"]["pallet"] for c in chosen}
    unplaced = [it for it in pallets if it["pallet"] not in matched]
    return chosen, unplaced, expired


def offer_why(c, partners):
    p, d, it = partners[c["pid"]], c["dist"], c["pallet"]
    when = "today" if d["date"] == DAY else d["weekday"]
    bits = [f"distributes {when} {d['start_time']} ({d['expected_households']} households)",
            f"food has {it['days']} day(s) left"]
    if it["storage"] == "Refrigerated":
        bits.append("cooler on file, not verified" if p["has_cooler"] == "yes" else "cooler unknown")
    if it["storage"] == "Frozen":
        bits.append("freezer on file, not verified" if p["has_freezer"] == "yes" else "freezer unknown")
    bits.append({"dock": "already picking up at the dock today",
                 "ride-along": "already on a truck route today",
                 "detour": f"about {c['cost']} min extra driving"}[c["channel"]])
    return "; ".join(bits)


# --- Step 2: route everything --------------------------------------------------

def solve(settings=None):
    st = {**DEFAULT_SETTINGS, **(settings or {})}
    partners, calendar, sheet, stores, orders, inventory = load_world()
    deliveries, store_stops, flags = build_stops(st, partners, calendar, sheet, stores)
    chosen, unplaced, expired = match_near_date(st, partners, calendar, orders, inventory, deliveries, store_stops)

    # Offer stops on trucks: one stop per partner, grouped.
    dock_offers = [c for c in chosen if c["channel"] == "dock"]
    offer_stops = {}
    for c in chosen:
        if c["channel"] == "dock":
            continue
        p, d = partners[c["pid"]], c["dist"]
        o = offer_stops.get(c["pid"])
        if o is None:
            close = 16 * 60
            if d["date"] == DAY:
                close = min(close, parse_hm(d["start_time"]) - 30)
            o = offer_stops[c["pid"]] = {
                "id": "OF-" + c["pid"], "kind": "offer", "name": f"{p['label']} ({p['type']}) - near-date add-on",
                "partner": c["pid"], "lat": p["lat"], "lon": p["lon"], "zip": p["zip"], "open": 8 * 60, "close": close,
                "dry": 0.0, "cold": 0.0, "lbs": 0, "value": 0.0, "items": [], "notes": [],
            }
        it = c["pallet"]
        o["items"].append(c)
        o["lbs"] += it["lbs"]
        o["value"] += c["value"]
        if it["storage"] == "Dry":
            o["dry"] += it["pal"]
        else:
            o["cold"] += it["pal"]

    fleet = [t for t in st["fleet"] if t.get("on")]
    depot = WAREHOUSE
    nodes = [depot]
    for d in deliveries:
        d["drop_tot"], d["drop_cold"] = d["dry"] + d["ref"] + d["frz"], d["ref"] + d["frz"]
        d["pick_tot"] = d["pick_cold"] = 0
        d["service"] = 15 + round(4 * d["drop_tot"])
        nodes.append(d)
    for s in store_stops:
        s["drop_tot"] = s["drop_cold"] = 0
        s["pick_tot"], s["pick_cold"] = s["cold_pal"] + s["dry_pal"], s["cold_pal"]
        s["service"] = 15 + round(2 * s["pick_tot"])
        nodes.append(s)
    for o in offer_stops.values():
        o["drop_tot"], o["drop_cold"] = o["dry"] + o["cold"], o["cold"]
        o["pick_tot"] = o["pick_cold"] = 0
        o["service"] = 10 + round(4 * o["drop_tot"])
        nodes.append(o)

    n = len(nodes)
    T = [[drive_min(a, b) for b in nodes] for a in nodes]
    result = {"settings": st, "assumptions": ASSUMPTIONS, "flags": flags, "warehouse": depot}

    if not fleet:
        result["error"] = "No trucks are switched on."
        return result

    mgr = pywrapcp.RoutingIndexManager(n, len(fleet), 0)
    model = pywrapcp.RoutingModel(mgr)

    def cost_cb(i, j):
        return T[mgr.IndexToNode(i)][mgr.IndexToNode(j)] * 10
    model.SetArcCostEvaluatorOfAllVehicles(model.RegisterTransitCallback(cost_cb))
    for v in range(len(fleet)):
        model.SetFixedCostOfVehicle(int(st["truck_fixed_min"]) * 10, v)

    def time_cb(i, j):
        a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
        return T[a][b] + (nodes[a].get("service", 0) if a else 0)
    tcb = model.RegisterTransitCallback(time_cb)
    model.AddDimension(tcb, 240, 24 * 60, False, "Time")
    time = model.GetDimensionOrDie("Time")
    for k, nd in enumerate(nodes):
        if k:
            time.CumulVar(mgr.NodeToIndex(k)).SetRange(nd["open"], nd["close"])
    for v, t in enumerate(fleet):
        a, b = parse_hm(t["start"]), parse_hm(t["end"])
        time.CumulVar(model.Start(v)).SetRange(a, b)
        time.CumulVar(model.End(v)).SetRange(a, b)
    time.SetSpanCostCoefficientForAllVehicles(1)

    caps_tot = [int(t["pallets"]) * P for t in fleet]
    caps_cold = [int(t["pallets"]) * P if t["cold"] else 0 for t in fleet]

    def unary(f):
        return model.RegisterUnaryTransitCallback(lambda i: f(nodes[mgr.IndexToNode(i)]))
    for name, drop_key, pick_key, caps in (("tot", "drop_tot", "pick_tot", caps_tot),
                                           ("cold", "drop_cold", "pick_cold", caps_cold)):
        model.AddDimensionWithVehicleCapacity(unary(lambda nd, k=drop_key: round(nd.get(k, 0) * P)), 0, caps, True, "Del_" + name)
        model.AddDimensionWithVehicleCapacity(
            unary(lambda nd, d=drop_key, p=pick_key: round(nd.get(p, 0) * P) - round(nd.get(d, 0) * P)),
            0, caps, False, "Load_" + name)
        dl, ld = model.GetDimensionOrDie("Del_" + name), model.GetDimensionOrDie("Load_" + name)
        for v in range(len(fleet)):
            # The truck leaves the warehouse carrying exactly what it will deliver.
            model.solver().Add(ld.CumulVar(model.Start(v)) == dl.CumulVar(model.End(v)))

    per_lb = 60 / st["lbs_per_truck_hour"]
    for k, nd in enumerate(nodes):
        if not k:
            continue
        if nd["kind"] == "delivery":
            pen = 10_000_000
        elif nd["kind"] == "store":
            pen = round(nd["lbs"] * per_lb * 10)
        else:
            pen = round(nd["value"] * 10)
        model.AddDisjunction([mgr.NodeToIndex(k)], pen)

    prm = pywrapcp.DefaultRoutingSearchParameters()
    prm.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    prm.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    prm.time_limit.FromSeconds(int(st["time_limit_s"]))
    sol = model.SolveWithParameters(prm)
    if sol is None:
        result["error"] = "The solver found no plan. Try more trucks or longer shifts."
        return result

    ld_t, ld_c = model.GetDimensionOrDie("Load_tot"), model.GetDimensionOrDie("Load_cold")
    routes, visited = [], set()
    for v, t in enumerate(fleet):
        i = model.Start(v)
        stops, miles, drive, shape = [], 0.0, 0, []
        prev = 0
        start_load = sol.Value(ld_t.CumulVar(i)) / P
        start_cold = sol.Value(ld_c.CumulVar(i)) / P
        depart = sol.Value(time.CumulVar(i))
        while True:
            j = sol.Value(model.NextVar(i))
            k = mgr.IndexToNode(j)
            miles += road_miles(nodes[prev], nodes[k])
            drive += T[prev][k]
            shape.extend(leg_path(nodes[prev], nodes[k]))
            if model.IsEnd(j):
                back = sol.Value(time.CumulVar(j))
                break
            nd = nodes[k]
            visited.add(nd["id"])
            arr = sol.Value(time.CumulVar(j))
            stops.append({**_public(nd), "arrive": hm(arr), "leave": hm(arr + nd["service"]),
                          "window": f"{hm(nd['open'])}-{hm(nd['close'])}",
                          "load_after": sol.Value(ld_t.CumulVar(j)) / P + nd["pick_tot"] - nd["drop_tot"],
                          "drive_from_prev": T[prev][k]})
            prev, i = k, j
        if not stops:
            continue
        routes.append({**t, "stops": stops, "miles": round(miles, 1), "drive_min": drive, "path": shape,
                       "leave": hm(depart), "back": hm(back), "hours": round((back - depart) / 60, 1),
                       "start_load": start_load, "start_cold": start_cold,
                       "pickup_lbs": sum(s.get("lbs", 0) for s in stops if s["kind"] == "store"),
                       "offer_lbs": sum(s.get("lbs", 0) for s in stops if s["kind"] == "offer")})

    dropped = [_public(nd) for nd in nodes[1:] if nd["id"] not in visited]
    offers = []
    for c in chosen:
        it, pid = c["pallet"], c["pid"]
        on_truck = c["channel"] == "dock" or ("OF-" + pid) in visited
        truck = next((r["id"] for r in routes for s in r["stops"] if s["id"] == "OF-" + pid), None)
        offers.append({"key": f"{it['pallet']}|{pid}", "pallet": it["pallet"], "item": it["item"], "storage": it["storage"],
                       "lbs": it["lbs"], "pal": it["pal"], "days": it["days"], "location": it["location"],
                       "partner": pid, "partner_label": partners[pid]["label"], "partner_type": partners[pid]["type"],
                       "answer": c["answer"], "channel": c["channel"], "truck": truck, "planned": on_truck,
                       "dist_date": c["dist"]["date"], "dist_time": c["dist"]["start_time"],
                       "why": offer_why(c, partners), "message": offer_message(c, partners, truck, routes)})
    offers.sort(key=lambda o: (not o["planned"], o["days"], -o["lbs"]))

    dock = defaultdict(list)
    for c in dock_offers:
        dock[c["pid"]].append(c["pallet"])
    dock_list = [{"partner": pid, "label": partners[pid]["label"],
                  "time": next(o["time_partner_chose"] for o in orders if o["partner_id"] == pid
                               and o["requested_date"] == DAY and o["delivery_or_pickup"] == "Pickup"),
                  "pallets": its} for pid, its in dock.items()]
    dock_list.sort(key=lambda d: d["time"])

    store_lbs = sum(s["lbs"] for s in store_stops)
    got_store = sum(r["pickup_lbs"] for r in routes)
    planned_offer_lbs = sum(o["lbs"] for o in offers if o["planned"])
    result.update({
        "routes": routes, "dropped": dropped, "offers": offers, "dock_list": dock_list,
        "unplaced": unplaced, "expired": expired,
        "kpi": {
            "trucks": len(routes), "miles": round(sum(r["miles"] for r in routes)),
            "truck_hours": round(sum(r["hours"] for r in routes), 1),
            "deliveries": sum(1 for r in routes for s in r["stops"] if s["kind"] == "delivery"),
            "deliveries_total": len(deliveries),
            "stores": sum(1 for r in routes for s in r["stops"] if s["kind"] == "store"),
            "stores_total": len(store_stops), "store_lbs": got_store, "store_lbs_total": store_lbs,
            "near_date_lbs": planned_offer_lbs, "near_date_pallets": sum(1 for o in offers if o["planned"]),
            "near_date_candidates_lbs": sum(it["lbs"] for it in unplaced) + sum(o["lbs"] for o in offers),
        },
        "baseline": baseline(deliveries, store_stops),
        "baseline_best": _cached_baseline(deliveries, store_stops, st),
    })
    return result


def _public(nd):
    keep = ("id", "kind", "name", "lat", "lon", "zip", "partner", "orders", "dry", "ref", "frz", "cold", "lbs",
            "cold_lbs", "dry_lbs", "cold_pal", "dry_pal", "notes", "service", "sheet_driver", "drop_tot", "pick_tot")
    out = {k: nd[k] for k in keep if k in nd}
    out["window"] = f"{hm(nd['open'])}-{hm(nd['close'])}" if "open" in nd else ""
    if nd.get("items"):
        out["items"] = [{"pallet": c["pallet"]["pallet"], "item": c["pallet"]["item"], "lbs": c["pallet"]["lbs"],
                         "storage": c["pallet"]["storage"], "days": c["pallet"]["days"], "location": c["pallet"]["location"]}
                        for c in nd["items"]]
    return out


def offer_message(c, partners, truck, routes):
    p, d, it = partners[c["pid"]], c["dist"], c["pallet"]
    when = "today" if d["date"] == DAY else f"on {d['weekday']}"
    how = {"dock": "We can have it ready at the dock when you pick up today.",
           "ride-along": "It can ride along on today's delivery truck.",
           "detour": "We can bring it on a truck today."}[c["channel"]]
    if truck:
        eta = next((s["arrive"] for r in routes for s in r["stops"] if s["id"] == "OF-" + c["pid"]), None)
        if eta:
            how += f" Expected around {eta}."
    keep = {"Refrigerated": " It needs to stay in a cooler.", "Frozen": " It needs to stay in a freezer."}.get(it["storage"], "")
    return (f"Hi {p['label']}, this is MCFB. We have extra food that's close to its date and could go out at your "
            f"distribution {when}: {it['item'].title()}, about {it['lbs']:,} lb, good for about {it['days']} more day(s).{keep} "
            f"{how} Reply YES to take it or NO to pass. A staff member will confirm.")


def baseline(deliveries, store_stops):
    """Today's sheet as written: each driver works the stops in the order listed.

    The sheet doesn't record stop order, so 'as listed' is the stand-in. Drivers
    really reorder by experience; this is a yardstick, not a criticism."""
    by_driver = defaultdict(list)
    for d in deliveries:
        if d.get("sheet_driver"):
            by_driver[d["sheet_driver"]].append(d)
    for s in store_stops:
        by_driver[s["sheet_driver"]].append(s)
    out = {"trucks": len(by_driver), "miles": 0.0, "truck_hours": 0.0, "late": [], "missed_stores": [],
           "store_lbs": 0, "near_date_lbs": 0}
    for drv, stops in by_driver.items():
        t = 7 * 60 if stops[0]["kind"] == "delivery" else 10 * 60
        start, prev = t, WAREHOUSE
        for s in stops:
            t += drive_min(prev, s)
            out["miles"] += road_miles(prev, s)
            t = max(t, s["open"])
            if t > s["close"]:
                if s["kind"] == "store":
                    out["missed_stores"].append(s["id"])
                    continue      # store closed: drive on without the stop
                out["late"].append(f"{s['id']} ({drv}, arrives {hm(t)}, window ends {hm(s['close'])})")
            if s["kind"] == "store":
                out["store_lbs"] += s["lbs"]
            t += 15 + 4 * (s.get("drop_tot") or 0) if s["kind"] == "delivery" else 15 + 2 * (s["cold_pal"] + s["dry_pal"])
            prev = s
        t += drive_min(prev, WAREHOUSE)
        out["miles"] += road_miles(prev, WAREHOUSE)
        out["truck_hours"] += (t - start) / 60
    out["miles"] = round(out["miles"])
    out["truck_hours"] = round(out["truck_hours"], 1)
    return out


_BASELINE_CACHE: dict = {}
# Each driver has only 6-9 stops, so the best order turns up in milliseconds; guided local search
# never stops early, so this limit is the time it spends per driver.
BASELINE_SEARCH_MS = 100


def _cached_baseline(deliveries, store_stops, st):
    """The comparison only changes when today's stops change, not with the sliders."""
    key = json.dumps([[(d["id"], d["open"], d["close"]) for d in deliveries],
                      [(s["id"], s["open"], s["close"], s["lbs"]) for s in store_stops]], sort_keys=True)
    if key not in _BASELINE_CACHE:
        _BASELINE_CACHE[key] = baseline_best_order(deliveries, store_stops, st)
    return _BASELINE_CACHE[key]


def baseline_best_order(deliveries, store_stops, st):
    """Today's assignments, but each driver's stops in the best order.

    Same drivers, same stops as the sheet; the solver only orders each
    driver's own list. Whatever the full plan beats this by is the value of
    planning the fleet together, not of fixing a strawman."""
    by_driver = defaultdict(list)
    for d in deliveries:
        if d.get("sheet_driver"):
            by_driver[d["sheet_driver"]].append(d)
    for s in store_stops:
        by_driver[s["sheet_driver"]].append(s)
    trucks = {t["driver"]: t for t in DEFAULT_FLEET}
    out = {"trucks": len(by_driver), "miles": 0.0, "truck_hours": 0.0, "late": [], "missed_stores": [],
           "store_lbs": 0, "near_date_lbs": 0}
    for drv, stops in by_driver.items():
        t = trucks.get(drv, DEFAULT_FLEET[0])
        nodes = [WAREHOUSE] + stops
        T = [[drive_min(a, b) for b in nodes] for a in nodes]
        mgr = pywrapcp.RoutingIndexManager(len(nodes), 1, 0)
        m = pywrapcp.RoutingModel(mgr)
        cb = m.RegisterTransitCallback(lambda i, j: T[mgr.IndexToNode(i)][mgr.IndexToNode(j)] * 10)
        m.SetArcCostEvaluatorOfAllVehicles(cb)
        tcb = m.RegisterTransitCallback(lambda i, j: T[mgr.IndexToNode(i)][mgr.IndexToNode(j)]
                                        + (nodes[mgr.IndexToNode(i)].get("service", 0) if mgr.IndexToNode(i) else 0))
        m.AddDimension(tcb, 240, 24 * 60, False, "Time")
        tm = m.GetDimensionOrDie("Time")
        for k, nd in enumerate(nodes[1:], 1):
            tm.CumulVar(mgr.NodeToIndex(k)).SetRange(nd["open"], nd["close"])
            m.AddDisjunction([mgr.NodeToIndex(k)], 10_000_000 if nd["kind"] == "delivery" else 100_000)
        a, b = parse_hm(t["start"]), parse_hm(t["end"])
        tm.CumulVar(m.Start(0)).SetRange(a, b)
        tm.CumulVar(m.End(0)).SetRange(a, b)
        tm.SetSpanCostCoefficientForAllVehicles(1)
        prm = pywrapcp.DefaultRoutingSearchParameters()
        prm.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        prm.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        prm.time_limit.FromMilliseconds(BASELINE_SEARCH_MS)
        sol = m.SolveWithParameters(prm)
        i, prev, seen = m.Start(0), 0, set()
        start = sol.Value(tm.CumulVar(i))
        while not m.IsEnd(i):
            i = sol.Value(m.NextVar(i))
            k = mgr.IndexToNode(i)
            out["miles"] += road_miles(nodes[prev], nodes[k])
            if not m.IsEnd(i):
                seen.add(k)
                if nodes[k]["kind"] == "store":
                    out["store_lbs"] += nodes[k]["lbs"]
            prev = k
        out["truck_hours"] += (sol.Value(tm.CumulVar(i)) - start) / 60
        for k, nd in enumerate(nodes[1:], 1):
            if k not in seen:
                (out["missed_stores"] if nd["kind"] == "store" else out["late"]).append(
                    nd["id"] if nd["kind"] == "store" else f"{nd['id']} ({drv}: can't make the window)")
    out["miles"] = round(out["miles"])
    out["truck_hours"] = round(out["truck_hours"], 1)
    return out


def ordered_pallets():
    """Pallets per delivery partner as ordered on today's sheet (before any count)."""
    partners, calendar, sheet, stores, orders, inventory = load_world()
    st = {**DEFAULT_SETTINGS, "pallet_counts": {}}
    deliveries, _, _ = build_stops(st, partners, calendar, sheet, stores)
    return {d["partner"]: {"stop": d["id"], "dry": 0 if d.get("sheet_zero") else d["dry"], "cooler": d["ref"], "freezer": d["frz"]}
            for d in deliveries}


if __name__ == "__main__":
    r = solve()
    print(json.dumps(r["kpi"], indent=1))
    print(json.dumps(r["baseline"]))
    print(json.dumps(r["baseline_best"]))
    for rt in r["routes"]:
        print(rt["id"], rt["driver"], rt["leave"], "->", rt["back"], f"{rt['miles']} mi",
              " > ".join(f"{s['id']}@{s['arrive']}" for s in rt["stops"]))
    print("dropped:", [d["id"] for d in r["dropped"]])
    print("dock:", [(d["partner"], len(d["pallets"])) for d in r["dock_list"]])
    print("flags:", *[f["text"] for f in r["flags"]], sep="\n  ")
