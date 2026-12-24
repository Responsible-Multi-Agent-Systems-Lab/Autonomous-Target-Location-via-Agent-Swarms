# Video script, 2 minutes

Record `python start.py --seed 3` full screen at 1920x1080. The first map is seed 3, and the
swarms wait for you, so nothing moves until you press Start. Do not click a map before the
end: moving the leak changes the numbers. Limit from the call: 5 minutes.

On seed 3 the healthy swarm gathers at 91 ticks, with 3 crashes at 99, with half the messages
lost at 91. With 3 liars it is fooled, and with checking it gathers at 462.

| Time | On screen | Say |
|---|---|---|
| 0:00-0:14 | "Liars" is selected. Press Start | "These two swarms are identical. Same robots, same map. On the right, three robots are lying." |
| 0:14-0:30 | Both swarms search. Point at the real leak, then a robot | "Twelve robots look for a gas leak. Each senses only the squares beside it and tells the others what it finds. Nobody is in charge." |
| 0:30-0:46 | The right swarm stands at the false leak, orange | "Three robots say the leak is over here. Everyone believes them, and the swarm never finds the real one." |
| 0:46-1:02 | Under "What goes wrong" pick "Crash", then "Lost messages" | "Now compare that with robots that simply break. Three crash: the swarm still gets there, a little later. Lose half the messages: it still gets there." |
| 1:02-1:20 | Pick "Liars", then drag the Liars slider to 1. Cut to Table 1 of the paper | "This is not one unlucky map. Over 100 maps, the healthy swarm always gathers. With a single liar, it gathers on 10. Robots that never talk manage 51." |
| 1:20-1:40 | Back to the page, drag the slider to 3. When the swarm is fooled, click "Let robots double-check" | "One rule brings it back: do not believe claims about a place you have checked yourself. The swarm recovers on 99 maps, but typically over 100 ticks later." |
| 1:40-1:52 | Under "Who hears a robot" pick "Nearby, passed on", then click "Move the leak" and click a map | "Visitors can change who hears whom, and put the leak anywhere." |
| 1:52-2:00 | Title card: paper title, authors, AAMAS 2027 Demonstration Track | "Broken robots slow a swarm down. Lying robots stop it. Come and break ours." |
