# Talk script: Oʻahu Bank Access dashboard (about 2½ minutes)

Present from `http://127.0.0.1:8765/` on the laptop. The McCully stop mentions deposits only there; github.io leaves deposits out. Open the page before your turn and wait for the map to draw. Then press **Take the tour**. Use **→** to advance.

The deck before you answers *where the money is*: nearby jobs predict deposits, and it compares sites by 3 km road distance. This segment answers the other half: **who CPB reaches, by car, on foot and by bus, and who it leaves out.** The script follows the five tour stops. Each stop's caption already shows the number on screen, so you can read it if you lose your place.

---

## Opening, before the first click (15 s)

> "My teammates showed where deposits come from. I want to show the other side of the same decision: who can actually get to a CPB branch. We built this as a tool you can keep. Everything I click today, you can click yourselves afterward."

## Stop 1 · Today, by car (25 s)

*Caption: 172,707 residents beyond a 10-minute drive.*

> "Most of Oʻahu, about 82 percent, lives within a 10-minute drive of a CPB branch. But 172,707 people don't. You can see where they are: the Waiʻanae coast, the North Shore, Windward past Kāneʻohe. Ten minutes is the same drive-time our deposit model uses, so the two halves of this talk measure the same thing."

## Stop 2 · By bus (25 s)

*Caption: 411,731 residents more than 30 minutes by bus. The map keeps the same colors as stop 1; only the travel mode changes.*

*Optional: tick **Gaps only** in the left panel to show just the people beyond reach, as orange hexes. You don't need to untick it; **Next** resets it.*

> "Not everyone drives. By bus, the gap jumps to about 411,000 people, four in ten on the island, more than 30 minutes from a branch. A distance or drive-time map hides this group entirely."

## Stop 3 · Who is left out (25 s)

*Screen: the "Who is within reach" chart, bus, lowest first.*

> "It also isn't spread evenly. A ratio of 1 means a group is reached as well as the island overall. Native Hawaiian residents sit at the bottom, about 0.8. Low- and moderate-income tracts actually sit above 1, because they're mostly in town. So this gap is about geography, the Leeward and rural coasts, more than income."

## Stop 4 · Closing McCully (30 s)

*Caption: "McCully holds about what its location predicts. Closing it would cost 16,629 residents walking access and almost no one driving access."*

> "Now the question that started this project. My teammates found McCully holds about the deposits its location predicts. Closing it while it's rebuilt costs almost no one driving access, because the Kapiʻolani, Kaimukī, Mānoa and Waikīkī branches are close by. That matches the deck's 99.8 percent. But about 16,600 people lose a branch they could walk to. If CPB closes it temporarily, those are the customers to plan for."

## Stop 5 · Where a new branch reaches the most people (30 s)

*Caption: a branch on the Waiʻanae coast brings 36,629 more residents within a 10-minute drive.*

> "Last: if CPB wanted to reach the most people who can't get to a branch today, the answer is the Waiʻanae coast. A branch there brings about 36,600 residents within a 10-minute drive, more than any other site we tested. The other ranked sites are Lāʻie, Haleʻiwa, Salt Lake and Waimānalo. Here's the trade-off with the deposit model: the Waiʻanae site has only about 270 office jobs within 10 minutes, while downtown has about 49,000. **Deposits point to town; reach points to the coasts.** This tool lets CPB weigh both."

## Close (10 s)

> "The QR code opens the same dashboard. You can test closing any branch, or drop a pin anywhere and see who gains. We're happy to take questions."

*Press Esc to leave the tour. The map returns to where it started.*

---

## Bridges to the deck, if someone asks

Use these to connect the deck and the dashboard. Don't frame them as corrections: the two halves use different yardsticks, and the deck itself shows the answer changes with distance.

- **"How does Waipiʻo look in your tool?"** The deck's Waipiʻo wins at 3 km road distance. At a 10-minute drive, Mililani, Waipahu and Pearl Highlands already cover Waipiʻo, so a branch there adds only about 230 drivers. It adds more for people without a car: about 3,300 within a 15-minute walk and 7,200 within 30 minutes by bus. The deck's chart shows the same thing: 3 km favors Waipiʻo; 1 km and 8 km don't. *Show it: What-if → Test a new site → pick a Waipiʻo point, then switch the travel mode.*
- **"Kalihi, Makiki and Mōʻiliʻili are the deck's top areas. Why don't they show here?"** For drivers they're already covered: a new branch there adds a few hundred people at most. For walkers they're strong: about 9,900 new residents within a 15-minute walk for a Kalihi site (1620 N School St), and 8,400 for Mōʻiliʻili (2470 S King St), even with McCully open. So the deposit picks and the walking picks agree. The drive and bus picks point to the Leeward and North Shore coasts.
- **"Is there business on the Waiʻanae coast?"** The top-ranked site, 86-120 Farrington Hwy, is a location where another bank or credit union already has a branch. That shows a market exists, but we did not model deposits for that site. Our team's model predicts lower deposits where nearby jobs are scarce. Treat this as a reach finding, not a revenue one.

## Q&A facts

| Question | Answer | Where it is on screen |
|---|---|---|
| Any bank, not just CPB? | 61,872 are beyond a 10-minute drive to any bank or credit union, against 172,707 for CPB alone. The extra 110,835 are people other institutions reach and CPB doesn't. | Network: Any bank or credit union |
| Why 10 minutes? | It matches the deposit team's drive-time threshold. The slider shows any cutoff from 5 to 60 minutes. At 15 minutes, 72,722 are beyond reach. | Drive limit slider |
| Traffic? | Drive times assume free-flow speeds with no traffic, so real trips at rush hour are longer. We checked our times against an independent routing engine on 300 sampled blocks. | About this map |
| What's the ±? | The survey margin of error at 90% confidence (ACS 2020–2024). | Any figure |
| Military bases? | About 45,000 residents beyond reach live on military installations. They reach a branch only through a gate, and installations have their own banking, so we ranked sites on residents outside them. | Best sites note |
| Older residents? | By bus, 72,060 residents aged 65+ are more than 30 minutes from a CPB branch. Their share within reach (63%) is slightly above the island's 59%. | Group: Residents age 65 and older |
| Is Waiʻanae a real site? | Yes: 86-120 Farrington Hwy is an existing bank site. Exploratory points are block-group centers, labeled as not verified. | Site label in the ranked list |
| Deposits in the tool? | On the laptop only. Each branch card shows its deposits and whether they are below, about or above what its location predicts. The public link leaves deposits out. | Click a branch → Details |
| Banking deserts? | 4 tracts (about 10,000 people) meet the Fed's distance definition. | Show banking deserts |

If the live dashboard fails, the stills in `docs/presentation/backup/` cover every stop, and `crib_sheet.md` has the click paths for 18 likely questions.
