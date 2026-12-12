# Truck Day Planner

**Team:** [team name]
**Problem:** Near-date food, extended to plan the whole truck fleet (our own take, after talking it over with a member of the food bank's technical staff on the day)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026

## In one line

The dispatcher plans the whole day's trucks at once: deliveries, grocery store pickups and near-date food from the warehouse. The result is printed driver sheets, a warehouse pull list, and offers for staff to approve.

## Who it's for

**The Transportation Supervisor (dispatcher)** at the Montgomery County Food Bank.

Today they plan three jobs separately:
- **Deliveries:** printed sheets that record neither stop order nor truck.
- **Store pickups:** one retail driver covers a long list of stores, and some get skipped.
- **Near-date food:** placed by phone, based on who staff happen to know can take it.

Bread and produce with a day or two left can't wait for the 48-hour ordering cycle, so some goes to waste.

With this tool the dispatcher gets one plan in seconds. They can ask "what if a truck breaks down?" or "what if this partner moves to 1 pm?" and see the answer before anyone drives. The warehouse lead and drivers work from paper, as they do now. Programs staff approve each near-date offer and send a message the tool drafts.

## What it does

It reads the morning's export files and uses Google OR-Tools to build one plan for every truck, within limits it respects:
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

A 3-minute demo script is in [DETAILS.md](DETAILS.md).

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
- Checks it found in the sample data: a refrigerated delivery to a partner listed with no cooler, an order with 0 pallets, two orders to one partner split across two trucks.

**Faked or stubbed for the demo:**

- **Locations.** Partners and stores sit near the centre of their ZIP code, and the warehouse location is approximate.
- **Drive times.** Straight-line distance, scaled up for roads; no traffic.
- **Fleet and hours.** Truck sizes, driver shifts and the spare truck are invented, as are store pickup windows and partner receiving hours.
- **Pounds.** Pounds per pallet and expected pounds per store (from last week) are estimates.
- **"Days left"** comes from the sample file's estimate, not an MCFB rule.
- **No message is sent.** Partner messages are drafts.
- **One trip per truck.** No midday reload at the warehouse.

**Data:** only the food bank's invented sample files from the Impact Lab repo (`impact-labs-december-2026/data/`), all for Friday, December 11:
- the delivery sheet (`p3_delivery_sheets.csv`)
- the store pickup log (`p1_store_pickups_week.csv`)
- the pallet list (`p1_inventory_on_hand.csv`)
- the partner list (`shared_partners.csv`)
- the distribution calendar (`shared_distribution_calendar.csv`)
- the portal orders (`p3_orders.csv`)

There are no neighbor records, and partners and stores appear by ID only.

## How it works

**Claude Code built it** during the day, working with us: it read the problem brief and the sample data, designed the model, wrote the planner and the page, and checked the result with screenshots from a headless browser. **The tool itself runs no AI.** It is a planning program, so the same inputs give an explainable plan, nothing leaves the building, and no AI judgment touches food safety or who gets food.

The planner has two steps:
1. **Match.** OR-Tools CP-SAT gives each near-date pallet at most one partner who can use it in time.
2. **Route.** The OR-Tools routing solver plans every truck together. Deliveries are required. Store pickups and near-date drops are optional, and each earns its place by pounds rescued, at a rate the dispatcher sets ("one truck-hour is worth N lb of food").

A small Python web server (`app.py`) runs on the dispatcher's own computer and serves the page (`static/`). Everything is in `planner.py`.

## What the food bank would need to use this

- **Each morning's exports, as files:** the delivery sheet, the Primarius pallet list (with a best-by or estimated date), the partner list and the Airtable distribution calendar. That's the same data staff pull today. Nothing writes back into Primarius, Airtable or any other system.
- **Real addresses, and road drive times.** Use OSRM, which is free and runs in-house, or a maps API, which would send business addresses to that company.
- **Real truck sizes and refrigeration, driver shifts and store pickup windows.** Entered once.
- **Partner cold storage.** A two-question form: "How many pallets of cooler and freezer space do you have?" and "Can you take a same-day offer?" Until then, the tool treats today's data as a guess and flags every cold offer for a phone check.
- **Who runs it:** the dispatcher, on their own PC, started from a desktop shortcut. Programs staff approve near-date offers. The warehouse lead and drivers get paper.
- **An owner:** the Transportation Supervisor, with someone on the food bank's technical staff looking after the code.

The food bank is already looking at commercial routing software. This planner could feed it, or sit behind it as the optimizer, if that software takes a file import.

Details on running it at the food bank are in [DETAILS.md](DETAILS.md#running-it-at-the-food-bank).

## What we'd build next

1. Real road distances, and multiple trips per truck (a midday reload at the warehouse).
2. A same-day yes/no by text for partners. Staff still approve before anything is offered, and the plan updates as answers come in.

## Team

- [Name], [what you did]
- [Name], [what you did]
