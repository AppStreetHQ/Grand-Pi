# Run a championship with friends

Each of you is the Team Principal of one team, with two cars to look after. The automated teams fill the rest of the
grid. One person is the host: they set up the season and start the races.

You need Grand Pi [installed and running](../README.md), and a phone, tablet or laptop for each player. Up to 11 people
can play, one per team. A 20-lap race lasts about half an hour, so three to five rounds make a good evening.

## 1. Set up the season (host)

Open **Teams & drivers**.

![The Teams & drivers page, with four players' names on teams](images/teams.png)

1. Type a **Championship name**.
2. Put each friend's name in the **Player** box beside their team. Rename the teams and drivers if you like. Leave
   **Player** empty for teams that nobody is running.
3. **To shuffle the form, press Randomise performance.** Every car and driver gets a new mix of strengths and
   weaknesses, so nobody can pick the "best" team from memory. Do it before you share out the teams, or after if you
   prefer a lottery. The coloured labels show the result, from red (very weak) to green (very strong).
4. Under **Circuits for the next season**, tick the ones you want. For a short season, tick **Surprise me** and choose
   how many to draw at random. The order is always random.
5. In **Settings**, check that **Autorun** is off, so every round waits for your friends to be ready.

Hold off pressing **Start championship** until everyone can open their pit wall, as in step 2.

## 2. Invite your friends

**At your place:** once they're on your Wi-Fi, they open `http://grandpi.local/` (with your own hostname if it's
different), choose **Pit wall** and tap their team. There are no logins at home, so agree not to touch each other's cars!

**Somewhere else:** they need a private link to their own team.

1. First, your Pi needs its own address on the internet. The README explains how under
   [Friends and family over the internet](../README.md#optional-extras). You only do this once.
2. In **Settings**, type that address into **Address friends use**, for example `https://race.example.com`.
3. On **Teams & drivers**, press **Copy pit wall link** beside each friend's name and send it to them.

A link only works for that one team, so send each friend theirs and nobody else's. If one gets out, press **Reset**
beside it in **Settings** and send the new one. Friends elsewhere can also open **Live timing**, **Championship** and
**Race view**, which shows the race in the browser and has a button for sound.

## 3. Start the season and pick your boosts

The host presses **Start championship** on **Teams & drivers**. It says **Restart championship** if a season is already
under way: that clears the standings and keeps a copy on the Pi. The cars line up for round 1 and wait.

![A pit wall before round 1: season boosts, starting tyres and planned stops](images/pit-wall-grid.png)

**Before round 1 only**, every pit wall offers a **Season boost**. Choose one for your car and one for each driver,
then press **Save boost**. They last all season.

- Look at the circuits on the **Championship** page. Power and aero pay on long straights, downforce in fast corners
  and grip in slow ones.
- You can't boost a driver's weakest point. Everyone keeps an Achilles' heel.
- Boosts lock when round 1 starts, and a team that doesn't choose gets none. Host, check that everyone has saved theirs.

## 4. Choose your strategy, or trust your team

Your two cars are separate, so you can run one yourself and leave the other to the team.

### Leave it to your trusty team

Keep **Team decides** ticked. Your strategists choose when to stop and which tyres to fit, and they deal with rain, the
Safety Car and a broken front wing. It's a good way to start, and there's no shame in it. You can still step in with
**Pit now** at any time, but from then on that car is yours until you tick **Team decides** again.

### Run it yourself

1. **Before the start**, choose the tyres to start on under **Next tyres**.
2. Untick **Team decides** and slide **Next stop** to the lap you want. Slide it all the way to the right for no stop.
3. **Once the race is under way**, choose the **Next tyres** for that stop. Until you change it, you'll get the same
   type you started on.
4. After each stop, set the next one. The team won't plan it for you.

**Pit now** brings the car in at the end of the lap, whatever the plan says. Press it again to cancel.

With **Team decides** unticked, *everything* is yours. If it rains or the front wing breaks, the car stays out until
you call it in.

### Which tyres?

| Tyre | What it does | Rough life in a 20-lap race |
|---|---|---|
| **Soft** | Quickest, but fades first | 4 or 5 laps |
| **Medium** | In between | 8 or 9 laps |
| **Hard** | Slowest of the three, but keeps going | The whole race |
| **Inter** | For a damp track | Wears out fast in the dry |
| **Wet** | For rain | Wears out fast in the dry |

Circuits and drivers wear tyres differently, so watch **Tyre life on the car**. Once it says **Worn out**, every lap
costs you time.

Over 20 laps, one, two or three stops can all win. Fewer stops keep you out of traffic; more stops keep you on quick
tyres. Non-stop rarely pays, except on the Liberty 400 oval.

### When to change your mind

- **Safety Car:** everyone is slow, so a stop costs you less. This is often the moment to come in.
- **Rain:** it can fall at the Grauwald Ring and Drizzleton, in about half the races there. The symbol beside the lap
  count shows how likely it looks. Slicks have next to no grip in the wet, so don't wait too long.
- **The weather turns:** your choice of next tyres goes back to the team's when rain starts or stops. Check it before
  you come in.
- **A damaged front wing:** any stop fits a new one. A stop can't fix other damage.

## 5. Race

When everyone is ready, the host presses **Start race** on **Live timing**. People joining from elsewhere can't start,
pause or skip a race.

After the flag, the TV shows the result and then the standings, for about 30 seconds each. The next round then lines
up and waits, so there's time to refill the glasses and choose tyres.

**If you need a break,** leave the next round waiting on the grid. Finished rounds are saved, so you can also turn the
Pi off and carry on another day: press **Start round 3** (or whichever is next) on the **Championship** page. A round
that was still being raced starts again.

## 6. Crown the champions

The top ten score 25, 18, 15, 12, 10, 8, 6, 4, 2 and 1 points, with one more for the fastest lap if that driver finishes in
the top ten. There are two titles: one for drivers, and the constructors' for teams, which counts both your cars. That's
the one to argue about, and **Championship > Constructors** shows each player's name beside their team.

**For a rematch,** go back to **Teams & drivers**, press **Randomise performance** for a fresh mix, and then
**Restart championship**. Everyone gets new boosts to choose.
