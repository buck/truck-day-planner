# Truck Day Planner

**Team:** Pallets, Not Routes
**Problem:** Near-date food, extended to plan the whole truck fleet (our own take, after talking it over with a member of the food bank's technical staff on the day)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026
**Demo video:** [Watch the 2-minute demo on Google Drive](https://drive.google.com/file/d/172CuRaZORR2QSXc2NOb1B8N_h9lZJZIy/view?usp=drivesdk)

**Versions:** this is the current version, which plans on real roads from OpenStreetMap. The version
submitted on December 12, with straight-line drive times, is the
[Impact Lab submission release](https://github.com/buck/truck-day-planner/releases/tag/impact-lab-2026-12-12).

## In one line

The dispatcher photographs the afternoon's handwritten pallet count, Claude reads it, and the tool plans the whole next day's trucks at once: deliveries, grocery store pickups and near-date food from the warehouse. The result is printed driver sheets, a warehouse pull list, and offers for staff to approve.

## Who it's for

**The Transportation Supervisor (dispatcher)** at the Montgomery County Food Bank.

Today they plan three jobs separately:
- **Deliveries:** printed sheets that record neither stop order nor truck.
- **Store pickups:** one retail driver covers a long list of stores, and some get skipped.
- **Near-date food:** placed by phone, based on who staff happen to know can take it.

Bread and produce with a day or two left can't wait for the 48-hour ordering cycle, so some goes to waste.

What decides how many trucks a day needs is pallets, not routes. A pallet's weight and size depend on what's on it, so the warehouse system can't say how many will go out. Every afternoon someone in operations physically counts the pallets staged for each stop, writes the counts on paper, and hands the sheet to the transportation lead.

With this tool the dispatcher gets one plan in seconds. They can ask "what if a truck breaks down?" or "what if this partner moves to 1 pm?" and see the answer before anyone drives. The warehouse lead and drivers work from paper, as they do now. Programs staff approve each near-date offer and send a message the tool drafts.

## What it does

**Claude reads the pallet count.** The dispatcher drops in phone photos of the handwritten count sheets, on the new printed form or on plain notepaper. Claude reads them into a table of stops with dry, cooler and freezer pallets, says how sure it is of each row, and explains anything it corrected, such as a crossed-out number. The dispatcher must tick every row it was unsure of before the counts can be used. Counts that differ from the order are flagged.

**OR-Tools plans the trucks.** The tool reads the export files and the checked counts, and uses Google OR-Tools to build one plan for every truck, within limits it respects:
- delivery windows and driver shifts,
- pallets per truck, and cold food only on refrigerated trucks.

Along the way it matches near-date pallets to partners who hand food out before it goes bad. That food rides along on trucks already heading their way, or is handed over at the dock to partners already coming in.

The dispatcher sees:
- the plan on a map and a timeline,
- a comparison with today's sheet,
- what it left out and why.

## How to try it

1. Install uv, which brings its own Python: https://docs.astral.sh/uv/getting-started/installation/ (one command on Windows, Mac or Linux).
2. Clone this repo and the Impact Lab repo side by side, so the sample data is found:
   ```
   git clone https://github.com/Houston-Claude-Community/impact-labs-december-2026
   git clone https://github.com/buck/truck-day-planner
   ```
   If the data is somewhere else, set `MCFB_DATA` to its `data/` folder.
3. In this repo's folder, run:
   ```
   uv run --managed-python app.py
   ```
   The first run downloads OR-Tools (about a minute). The planner then opens at http://localhost:8765.
4. Try the "What if…" buttons, the Near-date offers tab (approve, reject, re-plan), and "Print driver sheets".
5. For the photo step, open the Pallet counts tab and click "use the two sample photos".
   - **Live reading needs Claude credentials:** run `ant auth login` (Anthropic's CLI) or set `ANTHROPIC_API_KEY` in the terminal before step 3. Never put a key in a file. Then click "Read with Claude".
   - **Without credentials,** "Use the saved example reading" shows what the reading looks like, so you can still check rows and re-plan.

A 3-minute live demo script is in [DETAILS.md](DETAILS.md), and the 90-second video script is in [VIDEO-SCRIPT.md](VIDEO-SCRIPT.md). The recorded demo video is [on Google Drive](https://drive.google.com/file/d/172CuRaZORR2QSXc2NOb1B8N_h9lZJZIy/view?usp=drivesdk).

## What's real and what's faked

**Works today:**

- A full plan from the sample exports, for 5 trucks, 11 deliveries, 18 store pickups and 48 near-date pallets. A re-plan takes about 2 to 4 seconds on an old laptop.
- What-ifs: a truck breaks down, a partner changes its window, a store adds bread or is closed, a spare truck comes in. You can also edit any truck's size, shift or refrigeration.
- A fair comparison. Against today's drivers doing their own stops in the best order, the plan reaches all 18 stores instead of 15 and places about 13,000 lb of near-date food, for about the same miles.
- Near-date matching that respects:
  - days left versus each partner's next distribution,
  - the partner's same-day answer,
  - cooler and freezer data, treated as a guess,
  - pounds per household.
- Staff approval for every offer. Unapproved pallets print as WAIT. Partner message drafts are ready to copy.
- Printable driver sheets, a warehouse pull list and dock list, and a CSV of the plan.
- Reading phone photos of handwritten pallet counts with Claude (Claude Opus 5.5, with a fixed output format), including a crossed-out number and an ambiguous digit, which it marks for checking. Nothing is used until a person ticks the rows it was unsure of. The plan then uses the counted pallets, and the driver sheets show where the count differs from the order.
- A printable blank count sheet (`static/count-sheet.html`), designed to photograph well.
- Checks it found in the sample data: a refrigerated delivery to a partner listed with no cooler, an order with 0 pallets, two orders to one partner split across two trucks.

**Faked or stubbed for the demo:**

- **Locations.** Partners and stores sit near the centre of their ZIP code, and the warehouse location is approximate.
- **Drive times.** Since the submission, these follow real roads from OpenStreetMap (see [Road data](#road-data)), but between the invented locations above, at free-flow speeds scaled for a box truck, with no live traffic.
- **Fleet and hours.** Truck sizes, driver shifts and the spare truck are invented, as are store pickup windows and partner receiving hours.
- **Pounds.** Pounds per pallet and expected pounds per store (from last week) are estimates.
- **"Days left"** comes from the sample file's estimate, not an MCFB rule.
- **No message is sent.** Partner messages are drafts.
- **One trip per truck.** No midday reload at the warehouse.
- **The count sheet photos are simulated.** Real sheets hold real food bank data, so we didn't photograph any. `tools/make_sample_photos.py` renders two invented sheets with a handwriting font and adds phone-photo blur, grain and tilt. The counts on them are made up, and some differ from the orders on purpose.
- **The saved example reading** (`static/samples/sample-reading.json`) was written by hand to match the two sample photos. It is labelled "not live" in the app.

**Data:** only the food bank's invented sample files from the Impact Lab repo (`impact-labs-december-2026/data/`), all for Friday, December 11:
- the delivery sheet (`p3_delivery_sheets.csv`)
- the store pickup log (`p1_store_pickups_week.csv`)
- the pallet list (`p1_inventory_on_hand.csv`)
- the partner list (`shared_partners.csv`)
- the distribution calendar (`shared_distribution_calendar.csv`)
- the portal orders (`p3_orders.csv`)
- plus two simulated photos of pallet count sheets (`static/samples/`), invented by us

There are no neighbor records, and partners and stores appear by ID only.

## How it works

**Claude reads the paper; OR-Tools does the math.** Each does the part it's suited to.

1. **Read** (`reader.py`). The photos go to Claude (Claude Opus 5.5) in one request. Claude must answer in a fixed table format: stop, dry, cooler and freezer pallets, a confidence, and a note. It is told to mark any digit that could be read two ways rather than guess, because the dispatcher would rather check one row than load a truck wrong. If Claude can't be reached, the app says so and the saved example reading still works.
   - **What goes to Claude:** the photos, which carry partner IDs and pallet counts. The food bank's rules allow partner business records into Claude. No neighbor data is involved.
2. **Check.** The dispatcher ticks or corrects each row. That step can't be skipped.

The planner then has two steps:
3. **Match.** OR-Tools CP-SAT gives each near-date pallet at most one partner who can use it in time.
4. **Route.** The OR-Tools routing solver plans every truck together. Deliveries are required. Store pickups and near-date drops are optional, and each earns its place by pounds rescued, at a rate the dispatcher sets ("one truck-hour is worth N lb of food").

The planning is plain math: the same counts give the same kind of plan, it can say why, and no AI judgment touches food safety or who gets food.

A small Python web server (`app.py`) runs on the dispatcher's own computer and serves the page (`static/`). The planning is in `planner.py` and the reading in `reader.py`.

**Claude Code built it** during the day, working with us. It read the problem brief, the sample data and a transcript of the food bank's feedback; designed the model; wrote the planner, the reader and the page; made the simulated photos; and checked the result with screenshots from a headless browser.

## Road data

Drive times and miles come from a table of every stop-to-stop trip along OpenStreetMap roads, in
`roads/`. It's built once by `tools/build_roads.py`, which downloads the road network around all the
stops, finds the fastest path between every pair, and saves the times, miles and road shapes. The
planner only reads the table, so it stays fast and works offline; the map draws each truck's route
along the roads.

- **Truck times:** OpenStreetMap gives free-flow car speeds, so the planner multiplies them by 1.3 for a
  box truck (lights, turns, slower trucks) and adds 4 minutes to park. Both are constants at the top of
  `planner.py` (`TRUCK_SLOWDOWN`, `PARK_MIN`).
- **Rebuild when stops change:** `uv run --managed-python --script tools/build_roads.py` (about 10
  minutes, mostly the download). Any stop missing from the table falls back to the old straight-line
  estimate, and the Checks tab says which method is in use.
- **Check:** on the sample stops, real road miles came out at a median of 1.00 times the old estimate
  (straight line x 1.35), but individual trips range widely: warehouse to a Porter partner is 21 road
  miles against the old 14.
- Road data &copy; [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, available
  under the Open Database License.

## What the food bank would need to use this

- **Each morning's exports, as files:** the delivery sheet, the Primarius pallet list (with a best-by or estimated date), the partner list and the Airtable distribution calendar. That's the same data staff pull today. Nothing writes back into Primarius, Airtable or any other system.
- **Real addresses.** Road drive times are already built in from OpenStreetMap and run in-house; with real partner and store addresses, rebuild the road table (`tools/build_roads.py`) and the times become real. No maps company sees any address.
- **Real truck sizes and refrigeration, driver shifts and store pickup windows.** Entered once.
- **Partner cold storage.** A two-question form: "How many pallets of cooler and freezer space do you have?" and "Can you take a same-day offer?" Until then, the tool treats today's data as a guess and flags every cold offer for a phone check.
- **The afternoon pallet count on the printed form**, photographed with a phone, plus a Claude account for the office (most office staff have Claude already; this needs API access, which is separate from a claude.ai subscription). The plain-paper version works too, but the form reads more reliably.
- **Who runs it:** the dispatcher, on their own PC, started from a desktop shortcut. Programs staff approve near-date offers. The warehouse lead and drivers get paper.
- **An owner:** the Transportation Supervisor, with someone on the food bank's technical staff looking after the code.

The food bank is already looking at commercial routing software. This planner could feed it, or sit behind it as the optimizer, if that software takes a file import.

Details on running it at the food bank are in [DETAILS.md](DETAILS.md#running-it-at-the-food-bank).

## What we'd build next

1. Multiple trips per truck (a midday reload at the warehouse). Real road distances are done; real addresses would make them exact.
2. Test the reading on real count sheets, on the food bank's own computers, and adjust the printed form to whatever trips it up.
3. A same-day yes/no by text for partners. Staff still approve before anything is offered, and the plan updates as answers come in.

## Team

- A. Lester Buck III: the idea, the conversations with food bank staff, and the build and demo, working with Claude Code.
