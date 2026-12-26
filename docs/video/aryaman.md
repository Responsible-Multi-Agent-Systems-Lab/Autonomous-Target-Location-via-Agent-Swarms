# Lines for the AAMAS 2027 demo video

One speaker: Aryaman. 15 short parts, about 4 minutes 40 seconds in total. The limit is 5 minutes.

## How to record

- Record each part as its own audio file, with the file name shown.
- Record all parts in one sitting, in the same room, with a fan and AC off. Keep the phone or mic about 20 cm from your mouth.
- Stay silent for one second before and after you speak.
- Speak calmly, but do not slow down. If all parts together run longer than 4 minutes 35 seconds, the video is too long.
- Say the words as written, because the pictures follow them. If you make a mistake, record that part again.
- m4a, mp3 or wav all work. Send them as files, not as voice notes, which lose quality.

## Lines

### 01 Opening (about 15 seconds)

File name: `01-hook`

On screen: A healthy swarm beside a swarm with three liars.

> These two robot teams are searching for the same gas leak. On the right, three robots are lying about where it is. Watch the others turn orange. They believe the lie, and they never find the real leak.

### 02 Why failures matter (about 30 seconds)

File name: `02-why`

On screen: Title and authors, then where such teams could help and why failures matter.

> This is Failures in Search and Rescue. Robot teams can search places that are too dangerous for people: a factory with a gas leak, a burning building, or the ruins after an earthquake. In such places, things go wrong, and the robots depend on each other. So one failure can slow the rescue, or send the whole team to the wrong place. We need to know which failures a team survives, before lives depend on it.

### 03 The failures and their impact (about 23 seconds)

File name: `03-failures`

On screen: The five failures appear one by one, each with its own run beside it.

> What can go wrong? A robot can run out of power and stop. Smoke or damage can make a sensor read wrong. Thick walls can block a message, or delay it. And someone can take over a robot, and make it lie. A broken robot costs some time. A lying robot can cost the whole rescue.

### 04 How it works (about 33 seconds)

File name: `04-how-it-works`

On screen: Sense, share, move. Each failure appears in red at its step, with one line that explains it.

> There is no central controller. Each robot repeats three steps. It senses the squares around it, shares its best claim, and then moves. Each failure hits one step. A bad sensor reads too low, so the robot can miss the leak. A lost message never arrives. A late message arrives five rounds late, so its news is old. A liar tells everyone that the leak is at a false place. The exception is a crash, which stops all three steps.

### 05 Architecture (about 22 seconds)

File name: `05-architecture`

On screen: The architecture diagram of the paper.

> This is the whole system. A seed fixes the map, the leak, and the robots that fail. One simulator runs the robots. It feeds this demo, which shows one map live. It also feeds our experiments, which repeat the test on one hundred maps. So what you see is what we measure.

### 06 What you can do (about 27 seconds)

File name: `06-features`

On screen: The demo's control panel in use, then the results after a run.

> In the demo, a healthy swarm and a faulty swarm search the same map, side by side. You choose what goes wrong, how many robots fail, and who hears whom. You can also move the leak. After each run, you see the results. It is for researchers, teachers and students who want to build resilient systems, which can absorb different types of failures.

### 07 Crash (about 13 seconds)

File name: `07-crash`

On screen: The "Crash" run, with the colour legend below the maps.

> Now the failures, one by one. Blue robots work, and red robots have failed. First, a crash. Three robots stop moving. The others still reach the leak, only eight ticks later.

### 08 Bad sensors (about 10 seconds)

File name: `08-bad-sensors`

On screen: The "Bad sensors" run.

> Next, bad sensors. Three robots read too low. But the others find the leak and tell them, so there is no delay at all.

### 09 Lost messages (about 9 seconds)

File name: `09-lost-messages`

On screen: The "Lost messages" run.

> Now half of all messages vanish. Each robot repeats its claim every tick, so the news still gets through.

### 10 Late messages (about 7 seconds)

File name: `10-late-messages`

On screen: The "Late messages" run.

> Now every message arrives five ticks late. The swarm is only three ticks slower.

### 11 One liar (about 18 seconds)

File name: `11-one-liar`

On screen: The "Liars" run with one liar.

> The last failure is a liar. Just one. It keeps saying that the leak is at the red ring. Robots that believe it turn orange. By tick forty-six, all eleven honest robots are at the wrong place. Nobody is at the real leak.

### 12 The rule (about 7 seconds)

File name: `12-rule`

On screen: The click on "Let robots double-check".

> So we add one rule. A robot ignores claims about a place it has already checked.

### 13 Recovery (about 13 seconds)

File name: `13-recovery`

On screen: The robots reach the false leak, leave it, and find the real one.

> Even with three liars, the robots visit the false leak, find nothing, and keep searching. In the end, they reach the real leak. It takes much longer, but they get there.

### 14 Results (about 30 seconds)

File name: `14-results`

On screen: Success on 100 maps with 30 robots, as bars.

> That was one map, with twelve robots. So we ran thirty robots on one hundred maps. When everyone hears everyone, the swarm always gathers, even when eight robots crash. One liar cuts that to twelve. Robots that never talk manage forty-one. Passing messages on spreads the lie. Without it, one liar leaves us at forty-nine. With it, seven. Checking brings success back to one hundred, even with eight liars.

### 15 Close (about 13 seconds)

File name: `15-close`

On screen: "Broken robots slow a swarm. Lying robots stop it." Demo address, QR code, code link.

> Broken robots slow a swarm down. Lying robots stop it. At AAMAS, you can hide the leak, choose the failure, and try to break the swarm yourself. Thank you.
