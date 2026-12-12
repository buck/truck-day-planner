# Demo video script (about 90 seconds)

For the Impact Lab submission video. **Bold lines** are what you say; *italics* are what you click. About 240 words, roughly 90 seconds at a steady pace.

## Before you hit record

- Start the planner fresh (`uv run --managed-python app.py`) and open the **Pallet counts** tab.
- Click **"use the two sample photos"** so both thumbnails are showing.
- Solver time is already 1 s by default, so re-plans are quick on camera. "Reset to this morning" keeps it at 1 s.

## [0:00–0:10] Who you are

*Planner on screen, Pallet counts tab.*

**"I'm Lester Buck, team Pallets, Not Routes. I started on the near-date food problem, and then a food bank staffer told me what really decides the trucks."**

## [0:10–0:30] The problem

*Click a photo thumbnail to show the handwritten sheet.*

**"It's not the routes. It's pallets. Every afternoon someone counts the pallets staged for each stop and writes them on paper, like this. The dispatcher plans tomorrow's trucks from that paper, and today's delivery sheet doesn't even record stop order."**

## [0:30–1:15] Show it working

*Click **"Read with Claude"**. Keep talking while it reads, about 15 seconds.*

**"So I photograph the count sheets, a printed form and a notepad page, and Claude reads them. It's told not to guess: anything it isn't sure of, it flags."**

*When the table appears, point at P-088.*

**"Here: this 3 could be an 8. A person has to check every flagged row before the counts are used."**

*Tick every unticked (yellow) row. Usually P-038 and P-088, and often P-015, whose note might mean an extra pallet; Claude's flags can vary a little. Then click **"Use these counts and re-plan"**. The page scrolls up to the plan, the comparison table glows, and a banner says "Re-planned … using afternoon pallet counts for 11 stops".*

**"Now OR-Tools plans the whole fleet at once: deliveries, store pickups, and near-date food matched to partners who can hand it out in time. All eighteen stores, and about thirteen thousand pounds of near-date food placed."**

*Click **"T3 breaks down"** (left panel). Wait for the banner: "Re-planned · T3 broke down", with "Not on any truck: P-050" in red.*

**"A truck breaks down? It re-plans in seconds and says what no longer fits."**

*Click **"Print driver sheets"**.*

**"And drivers get paper, because they don't have screens."**

## [1:15–1:30] How it works and what's next

*Show the map.*

**"Claude reads the paper; OR-Tools does the math; a person approves everything. It runs on the dispatcher's own PC from files they already export. Next: real road distances and real count sheets. Pallets, not routes."**

## Tips

- **Watch for the banner.** Every re-plan shows a banner at the top for about 6 seconds and briefly highlights the comparison table, so viewers see that something changed. The top bar also shows "Optimizing…", then "Planned in … s".
- If the live reading is slow or the Wi-Fi drops, click **"Use the saved example reading"** and carry on. The rest of the script is the same.
- The print dialog will open over the app. Let it show for a second, then press Escape.
- Do one dry run without recording to check the timing. If you're over 90 seconds, cut the "this 3 could be an 8" line first. The limit is 2 minutes.
