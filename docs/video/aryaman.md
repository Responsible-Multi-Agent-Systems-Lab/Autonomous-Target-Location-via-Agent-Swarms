# Aryaman: lines for the AAMAS 2027 demo video

You open, close, and carry the explanation and the results.

## How to record

- Record each part as its own audio file, with the file name shown.
- Use a quiet room with a fan and AC off. Keep the phone or mic about 20 cm from your mouth.
- Stay silent for one second before and after you speak.
- Speak calmly. The times are targets: a few seconds more or less is fine, because the video is fitted to the voice.
- If you make a mistake, pause and say the whole sentence again. It will be cut.
- m4a, mp3 or wav all work. Send them as files, not as voice notes, which lose quality.

## Lines

### 01-hook (about 15 seconds)

File name: `01-aryaman-hook`

On screen: Clip 1, healthy swarm beside three liars. Caption: "Same robots. Same map. Three are lying."

> These two swarms are searching for the same gas leak. On the right, three robots are lying about where it is. Watch the others turn orange. They believe the lie, and they never find the real gas leak.

### 02-problem (about 30 seconds)

File name: `02-aryaman-problem`

On screen: Title, authors, BITS Pilani, AAMAS 2027 Demonstration. Then "The problem" and "Who it is for". Clip 2, healthy swarm.

> This is Failures in Search and Rescue. Robot teams find hazards faster when they share what they sense. But a message can also carry a mistake, or a lie, across the whole team. Our testbed shows which failures a team survives, and which one stops it. It is for researchers who study robust multi-agent systems, and for teachers and students who want to see these failures happen.

### 04-how-it-works (about 40 seconds)

File name: `04-aryaman-how-it-works`

On screen: "How it works": sense, communicate, move, with each fault marked on its step. Below: one simulator, feeding the browser view and the 100-map runner. Clip 2, closer.

> There is no central controller. Each robot repeats three steps. It senses the squares around it, shares its best claim, and then moves. No robot is ever told where the leak is. Each fault touches only one step, so we know what caused the damage. The exception is a crash, which stops the whole robot. Both swarms get the same walls, the same start, and the same random draws. The browser and our experiments use the same simulator, so what you see is what we measure.

### 07-one-liar (about 25 seconds)

File name: `07-aryaman-one-liar`

On screen: Clip 6, "Liars", slider at 1. Freeze when the run ends as fooled.

> Now, a single liar. It keeps saying that the leak is at the red ring. Every robot hears it, and every robot goes there. By tick forty-six, all eleven honest robots are standing at the wrong place. So, can the swarm recover?

### 08-rule (about 7 seconds)

File name: `08-aryaman-rule`

On screen: The click on "Let robots double-check".

> We add one rule. A robot ignores claims about a place it has already checked.

### 10-results (about 30 seconds)

File name: `10-aryaman-results`

On screen: "100 maps". Bars, everyone connected: healthy 100, three crashed 100, one liar 10, three liars with checking 99. Line at 51: robots that never talk. Small pair, one liar: nearby only 43, passed on 5.

> This is not one unlucky map. Over one hundred maps, the connected swarm always gathers, even with three crashes. One liar cuts that to ten. Robots that never talk manage fifty-one. Passing messages on spreads the lie. Without it, one liar leaves us at forty-three. With it, five. Checking brings success back to ninety-nine, even with three liars.

### 11-close (about 20 seconds)

File name: `11-aryaman-close`

On screen: "Broken robots slow a swarm. Lying robots stop it." Code link, QR code. Clip 3, placing the leak.

> Broken robots slow a swarm down. Lying robots stop it. At AAMAS, you can hide the leak, choose the fault, and try to break the swarm yourself. Thank you.
