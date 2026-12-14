# Truck Day Planner: details

One optimized plan for the whole truck fleet for a day: scheduled partner deliveries, grocery store pickups, and near-date warehouse food matched to partners who can hand it out in time. Built for the Houston Claude Code Impact Lab (Dec 12, 2026) on the Montgomery County Food Bank's invented sample data. Everything in it is sample or made-up data.

**Who it's for:** the dispatcher (Transportation Supervisor). The warehouse lead and the drivers get printouts. Programs staff approve near-date offers and send the message drafts.

## Run it

```
uv run --managed-python app.py
```

This opens http://localhost:8765. uv installs Python 3.13 and OR-Tools 9 automatically. The app expects the Impact Lab repo next to this one (`../impact-labs-december-2026/data`). Set `MCFB_DATA=/path/to/data` if it's somewhere else.

## What goes in

All from exports that exist today (the Impact Lab sample files). Nothing is written back to any system.

| File | Used for |
|---|---|
| `p3_delivery_sheets.csv` (Fri Dec 11) | Today's deliveries: partner, orders, pallets by temperature, two-hour window, handwritten notes. Today's store pickup list for the retail driver. |
| `p1_store_pickups_week.csv` | Expected pounds at each store today (cold and dry), from last week. |
| `p1_inventory_on_hand.csv` | Near-date pallets: days left, rack location, cases not already on orders. |
| `shared_partners.csv` | Cooler and freezer (treated as a guess), cold pallet space, same-day answer. |
| `shared_distribution_calendar.csv` | Who distributes when, and to how many households. Today's mobile market. |
| `p3_orders.csv` | Partners already coming to the dock today. |

## What it does

1. **Match** (OR-Tools CP-SAT). Each near-date pallet goes to at most one partner who distributes before the food goes bad and has room for it. Partners already on a truck route or coming to the dock cost nothing extra. Others cost a detour.
2. **Route** (OR-Tools routing). Every truck is planned together, with:
   - delivery windows and driver shifts,
   - total pallets per truck and cold pallets only on reefers,
   - food loaded at the warehouse going out, and store food picked up on the way back.

   Deliveries are required. Store pickups and near-date drops are optional, and each one earns its place by pounds rescued, at the rate the dispatcher sets ("one truck-hour is worth N lb").
3. **Compare** with today's sheet worked in listed order, and with the same drivers taking their own stops in the best order. The second is the fair baseline.

## What comes out

- Map, timeline and KPI comparison
- One printable sheet per driver, with stop order, arrival times, what to load and boxes to tick
- Pull list and dock list for the warehouse lead
- Near-date offers with a reason for each, a message draft, and an approve or reject control
- A "checks" list of problems in today's data, for example a refrigerated delivery to a partner listed with no cooler
- CSV of the plan

## What a person still decides

- Approves every near-date offer before it goes out. Unapproved pallets are marked WAIT on the printouts.
- Calls partners whose cooler or freezer is unconfirmed. The storage switch either uses the partner list's data as a guess or ignores it.
- Makes food-safety calls on pallets past their estimated date. Those are listed and never offered.
- Decides what to do about anything the plan couldn't fit. It says what it left out and why.

## Demo script (3 minutes)

0. **Start with the paper.** Open the Pallet counts tab, then click "use the two sample photos" and "Read with Claude". The reading takes up to a minute; while it runs, show the photos: a printed form and a notepad page. If the network or credentials fail, use "Use the saved example reading" instead.
   - **Point out:** Claude marks P-038 (a crossed-out freezer count) and P-088 (a 3 that could be an 8) for checking, and flags the counts that differ from the orders.
   - **Then:** tick the two rows after looking at the photo, and click "Use these counts and re-plan". The Checks tab lists every stop whose count differs from its order, and the driver sheets show "Counted … (ordered …)".
1. **Open the app.** Read the KPI table. With the same five trucks, the plan reaches every store and places about 13,000 lb of near-date food. It also merges the two P-050 orders that were on two different trucks.
2. **Click "T3 breaks down".** P-050 drops out: it shows on the map as a dashed pin, and "Not planned" explains why. Then either:
   - click "P-050 asks for 1 pm": it fits again, but now the mobile market drop doesn't, or
   - click "Bring in the spare truck": everything fits.
3. **Click "Don't use it"** under the cooler data. More cold food gets matched, and each cold offer is flagged for a phone check.
4. **Go to Near-date offers.** Approve a few, reject one, then "Drop unapproved and re-plan".
5. **Print driver sheets** and the warehouse pull list.

## Made up for the demo

These are listed in the app's "Checks" tab:
- partner and store locations (near the centre of each ZIP code)
- drive times: straight-line distance, scaled, in the submitted version; now real OpenStreetMap roads between the invented locations
- the warehouse location
- truck sizes and driver shifts
- store pickup windows
- pounds per pallet
- service times
- partner receiving hours

The solver runs for a fixed time, so two runs can differ slightly.

## Speed

A re-plan takes about the "Solver time" setting plus a second: about 2 s at the default of 1 s, or about 4 s at 3 s. The route search runs for that fixed time and keeps improving until it runs out, so a faster computer finds slightly better plans in the same time rather than finishing sooner.

Two things don't re-run on every change:
- The export files are read again only when one changes.
- The "same drivers, best order" comparison is worked out again only when today's stops change. Moving a slider doesn't trigger it.

The first plan after starting takes a few seconds longer while it computes that comparison.

## Claude credentials for the photo step

The photo step calls the Claude API from the dispatcher's PC. Before starting the planner, either:
- sign in once with Anthropic's CLI, `ant auth login` (a Claude Console account, which is separate from claude.ai), or
- set `ANTHROPIC_API_KEY` in the environment.

Never put a key in a file in this repo. Without credentials everything else works, and the Pallet counts tab says Claude isn't signed in.

Reading two photos costs a few cents. Each read sends only those photos: partner IDs and pallet counts.

## Running it at the food bank

The plan is to run it on the dispatcher's own PC, from the exports staff already pull, with nothing in the cloud.

`app.py` is a small web server that only the computer it runs on can reach (`127.0.0.1`). One person plans the day each morning and re-plans a few times when something changes, so it needs no hosting, accounts or network setup. Day to day:

1. Pull the morning exports (pallet list, delivery sheet, partner list, calendar) into one folder, as staff already do for other reports.
2. Double-click a shortcut that runs `uv run --managed-python app.py`. The planner opens in the browser.
3. Plan, approve offers, print the driver sheets and the warehouse list.

What this keeps simple:
- **Nothing connects to Primarius, Raiser's Edge, Airtable or Link2Feed.** The tool reads export files and hands back paper, a CSV and message drafts.
- **No data leaves the building**, apart from map tiles. The files hold partner and store business records, never neighbor records.
- **If the PC is down, nothing breaks.** Staff go back to today's paper sheet.

Options as needs grow:
- **Several people using it** (Programs approving offers, the warehouse lead checking the pull list): run it on one office machine on the local network and add a login.
- **No Python on the dispatcher's PC:** package it as a single Windows .exe, for example with PyInstaller.
- **Netlify or Cloudflare don't fit on their own.** They can serve the page, but their serverless functions can't run OR-Tools, so the solver would still need a Python host such as Cloud Run, Fly.io or Render. Only worth it if people need it from outside the building.
- **Real road distances:** now built in, from OpenStreetMap, computed on the same machine (`tools/build_roads.py`), so no address goes to a maps company. A distance API from Google or Mapbox would add live traffic but would send partner and store addresses to that company.

Questions for the food bank's tech lead:
- Is the dispatcher's PC Windows, and can staff install software on it?
- How does the commercial routing tool being evaluated take in its data? If it accepts a file import, this planner could write that format and act as the optimizer behind it.
- Who would own a small Python tool? If nobody, the packaged .exe is the lowest-maintenance path.

## Next steps with real data

- Real addresses, then rebuild the OpenStreetMap road table (`tools/build_roads.py`).
- Real truck sizes, multi-temperature compartments, and store pickup agreements.
- A two-question partner form: pallets of cooler and freezer space, and whether they can take a same-day offer.
- Multiple trips per truck, for example a midday reload at the warehouse.
- A live text-message yes/no from partners, still with staff approval.
