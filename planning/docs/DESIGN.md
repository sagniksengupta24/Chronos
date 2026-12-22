# Studio • interaction and visual design

## First screen

Open directly on the first violating event. Lead with the violated rule, request ID and virtual time. Show the two counts beside one another. Include explicit labels for the two policies. The run history is evidence, not a decorative animation.

The supplied viewer is a small prototype of the comparison. The production layout adds actor lanes, a details drawer and keyboard search when real traces justify them.

| Region | Desktop | Phone |
|---|---|---|
| Header | Scenario, verification state and model revisions | Scenario and verdict |
| Overview | Outcome, violation key, elapsed virtual time | Stacked summary |
| Timeline | Client, worker and storage lanes. Arrows connect send and receive | Scrollable event list with selected event retained |
| Inspector | Before, after, parent, last writer, triggered checks | Expandable selected event |
| Comparison | Identical external schedule, matching logical steps | Two compact summaries followed by event details |
| Transport | Previous, next, time slider, jump to failure | Thumb-friendly buttons and slider |

## Visual language

Warm paper #F7F5EE, ink #202A25, orange #F46532 for the timeline marker, dark rust #9C301A for errors, evergreen #10624D for confirmed outcomes. Use local system sans and monospace numerals. Keep dense evidence easy to scan. Pair every color with a word or symbol. Use a visible focus ring, 44 px primary controls and reduced motion. No blocking introduction, remote font request or 3D rendering requirement.

## Interaction contracts

Arrow keys move between executed events, not wall-clock frames. Home and End seek boundaries. A stopped run freezes with an explicit terminal label. Selecting a retry highlights both the scheduling parent and previous writes relevant to the decision. A missing event appears as absent, never fabricated. All raw user data is rendered as text. Keep a compact diff visible for the first disagreement.

Test empty, corrupt, incompatible, truncated, divergent, passing and inconclusive states. Large files should show a streaming progress indicator, cancel and a virtualized list. A report opened offline must never send trace data over the network.
