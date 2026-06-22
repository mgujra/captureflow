# CaptureFlow — 5-Minute Demo Talk Track

**Audience:** mixed / non-technical · **Run time:** ~5 minutes · **Style:** speaker notes mapped to each screen
**Setup before you start:** backend running, `npm run dev` up, dashboard open in the browser, one opportunity (`atchison-cloud-2025`) already pursued so you can show a finished package if time runs short.

**The one-liner to anchor everything:** *"CaptureFlow puts the federal capture process — from finding an opportunity to a submission-ready proposal — on autopilot, with a human in the loop for the two decisions that actually matter."*

---

## Screen 1 — Open / The hook  ⏱ 0:00–0:25

**On screen:** the dashboard hero ("AI agents do the capture work — in minutes, not weeks").

**Say:**
> "Winning government work starts with capture — scanning solicitations, deciding what's worth bidding, and writing the proposal. Today that's weeks of expert effort spread across a team, and most opportunities never get a serious look simply because there isn't enough time.
>
> CaptureFlow is a team of AI agents that does that work end to end. You stay in control of the two human decisions; the agents handle everything in between."

**Cue:** don't click yet — let the punchline land.

---

## Screen 2 — The dashboard  ⏱ 0:25–1:05

**On screen:** metric tiles, the workflow trail, the table of opportunities.

**Say:**
> "This is the command center. Up top: how many opportunities we've ingested, how many need a human decision, what's in flight, and what's been submitted.
>
> This strip shows the assembly line every opportunity moves through — scout, qualify, analyze, design the solution, write, price, review. The two dashed steps are the only places a person steps in.
>
> Below is the live pipeline. Each row is a real federal solicitation with its agency, deadline, and a win-probability score the system computes for us."

**Cue:** point at the "Needs your action" tile, then the dashed gates on the trail, then one table row.

---

## Screen 3 — Synchronize (ingestion)  ⏱ 1:05–1:50

**On screen:** click **Synchronize** → the modal → watch the live agent log stream.

**Say:**
> "Let's bring in fresh opportunities. In production this pulls straight from SAM.gov; today it's pulling real solicitation documents from a connected Google Drive folder.
>
> Watch the log — this isn't a progress bar, it's the agents actually working. The Scout pulls the documents, then the system reads each one, classifies it by domain, and scores how well it fits our capabilities. In a few seconds it just triaged two dozen opportunities — work that would take an analyst most of a day."

**Cue:** let 3–4 log lines stream, then close the log window — *"and I can minimize or pop this out anytime."*

---

## Screen 4 — Open an opportunity  ⏱ 1:50–2:35

**On screen:** click into an opportunity (e.g. the Atchison cloud-migration RFP). Show metadata, the win-probability factors, the agent activity timeline.

**Say:**
> "Let's open one up. Everything the agents learned is here: the agency, the contract type, the deadline.
>
> This is the part capture teams care about most — the win-probability breakdown. It's not a black box. The system shows *why*: our past performance with this kind of work, how the technical fit looks, how crowded the competition is. A capture manager can trust it because they can see the reasoning.
>
> And this timeline is the audit trail — every agent that touched this opportunity, what it did, and when."

**Cue:** hover the Pwin factors so people see the named drivers.

---

## Screen 5 — Human decision #1: Pursue  ⏱ 2:35–3:35

**On screen:** click **Pursue**. The live agent console opens and streams the proposal pipeline.

**Say:**
> "Here's the first human gate: bid or no-bid. I'm the capture manager, and I'm going to say yes — pursue.
>
> That one click kicks off the whole proposal team. Watch the handoffs: the Analyst breaks down the requirements, the Solution Architect designs a modern technical approach, the Writer drafts the proposal grounded in our past winning work, the Reviewer checks it against every compliance requirement, and the Pricing agent builds the cost model.
>
> This is a real run — minutes, not the week or two this normally takes. And notice the proposal isn't invented from thin air; it's built from our own proven proposals and current technology, so it sounds like us and stays compliant."

**Cue:** if the live run is slow, say *"I'll let this finish in the background and jump to one I ran earlier"* and navigate to the already-pursued opportunity.

---

## Screen 6 — Human decision #2: Finalize  ⏱ 3:35–4:15

**On screen:** the opportunity now reads **Awaiting pricing**; show the package summary, then click **Finalize**.

**Say:**
> "The agents stop here on purpose. This is the second and final human gate — the proposal and the price are ready, but nothing goes out the door without a person approving it.
>
> I can see the review verdict, the compliance coverage, the total price, and how competitive it is. If something's off, I'd hit Revise and type a note — the Writer re-drafts with my feedback. It looks good, so I'll Finalize."

**Cue:** point at compliance coverage and total evaluated price before clicking Finalize. The status flips to **Submitted** on its own.

---

## Screen 7 — The deliverables  ⏱ 4:15–4:45

**On screen:** the artifacts — the Word proposal and the Excel price volume; the email/deliver action.

**Say:**
> "And here's what comes out: a formatted proposal in Word and a fully built price volume in Excel — the actual documents you'd submit, not drafts to start from. From here it's one step to package and send.
>
> So in five minutes we went from raw solicitations to submission-ready packages, with the human making exactly two decisions."

**Cue:** open the Word doc or the Excel file for a second if the room wants proof.

---

## Screen 8 — Close  ⏱ 4:45–5:00

**On screen:** back to the dashboard.

**Say:**
> "That's CaptureFlow. The headline: weeks of capture work compressed into minutes, more opportunities getting a serious look, and a human in control where it counts. Happy to dig into how any of the agents work under the hood."

---

## If asked "how does it actually work?" (one-breath answers)
- **The agents / orchestration:** a coordinated team of specialized agents, each with one job, handing off in sequence — with checkpoints where a human approves.
- **Why the proposals are good, not generic:** it retrieves from our library of past winning proposals and grounds every claim, so there's no making things up.
- **Why the win scores are trustworthy:** they're computed from real signals — past performance, technical fit, competition — and every factor is shown.
- **Is it tied to one company?** No — it's company-agnostic and runs on public data; any firm can point it at their own corpus.

## Timing safety valves
- **Running long?** Skip Screen 5's live run and use the pre-pursued opportunity; narrate from the finished package.
- **Backend hiccups?** The dashboard still shows everything from a saved snapshot, so the story never breaks — just say *"this view stays live even if the agents are offline."*
- **Lots of questions?** The "Pursue" run (Screen 5) is the natural place to pause and take them while the agents work.
