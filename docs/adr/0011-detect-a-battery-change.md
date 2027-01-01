# ADR-0011: Detect a battery change, ask first, stop asking once learned

- **Status:** Accepted, built step by step. Amends ADR-0002 and ADR-0009
- **Date:** 2026-12-31

## Context

The date of the last battery change is only right when somebody presses
*Battery replaced now* (ADR-0009 section 4). The owner wants the change to be
seen from the trend of each device and the break in it, with Bayes. At first
Dead Parrot always asks and enters nothing by itself; the questions have to
drop out by themselves once it has learned.

No real change has tested a rule yet. So the questions are the test, and
nothing is entered before they were answered well.

## Decision

### 1. The rule

Once a day, at the summary time, each battery sensor with hourly statistics is
compared with its own last 60 days. The steepest rise within two hours in the
last 3 days, at least 3 points, may be a change. Every hint is a log10
likelihood ratio, added to the prior; the sum is a probability.

| Part | Value |
|---|---|
| prior | one change per device in 500 days: -2.7 |
| jump | how likely a new battery shows this level, against how likely this device rises that far without a change: its spread (median and MAD as in ADR-0003, at least 1 point, or half of the 95th percentile), its rounding, its earlier rises, and 0.5 % a day for a lasting rise nobody can explain (30 % of those end at 100). New batteries: 60 % report 100, 25 % 90 to 99, 10 % 70 to 89, 5 % less |
| level before | +1.0 at 10 % and below, +0.3 at 50 %, -0.7 from 75 %, straight lines between; at least +0.37 when it had sunk 10 points |
| return | -3 when the device was at the new level in the 3 days before (a dip), -1.5 when it left that level within 2 days, up to 14 days ago (a cold spell) |
| holding | +1 per 24 hours at the new level, at most +1.5 |

- **`sure`:** at least 99 %, 24 hours of values at the new level, new level at
  least 90 %, at least 7 days of history, no new firmware version within a day.
- **`unsure`:** at least 50 %, after 36 hours of values. Otherwise nothing.
- The 90 % only holds back, it never makes a change (as the floor of ADR-0003).
- Rechargeable batteries, `NO_BATTERY_TO_CHANGE` and binary battery sensors are
  left out: charging looks like a change.

**All these numbers are assumptions.** They were tested on simulated histories
only: 400 runs for each of 49 cases, 8,400 of them with a change that can be
seen.

| Rule | Sure | Unsure | Missed | Wrongly sure | Wrongly sure, new scale | Needless questions | Needless, new scale |
|---|---|---|---|---|---|---|---|
| with short absences and temperature, every hour | 72.2 % | 27.7 % | 0.0 % | 0 | 56 | 143 | 1140 |
| **as decided:** without both, once a day | 65.6 % | 34.4 % | 0.0 % | 0 | 11 | 93 | 1180 |

"New scale" are 1,200 runs in which an update makes the device report higher
for good. In a harder set (twice the noise, stronger cold, longer dips) the
decided rule was wrongly sure once, and 12 times with a new scale.

Short absences and temperature are therefore left out: they save few questions,
absences cause more wrong entries, and they would need a history (ADR-0002).

A change from 100 to 100 % cannot be seen. There the button stays the only way.

### 2. Ask, then stop asking

- Every `sure` or `unsure` change is a question. **Yes** enters it at the
  detected moment, **No** enters nothing. A question closes after 14 days.
- **Learned:** the last 5 answered `sure` questions in a row were Yes, counted
  over the whole house. From then on a `sure` change is entered without a
  question. An `unsure` one is always asked.
- **Asks again:** a No to a `sure` question, or an entry made without a
  question that is taken back, sets the count to 0.
- `unsure` questions and questions without an answer do not count.
- Three or more devices of one model that rise within 24 hours are asked, never
  entered, and do not count: that is new firmware, or a round of new batteries.
- 5 is an assumption: few enough to be reached, and one mistake undoes it.

### 3. Never twice

- A change entered by hand within 3 days of the detected moment is the same
  change: no question and no second entry. An open question about it closes as
  Yes and keeps the detected moment.
- After a question or an entry the device is left alone for 14 days.
- *Battery replaced now* stays as it is.

### 4. How it is answered

- **On the device page:** `button.<device>_battery_change_yes` and
  `button.<device>_battery_change_no`, for administrators, available while a
  question is open. *No* also takes back an entry made without a question, for
  30 days. The date shows such an entry with `source: detected`.
- **On the phone:** a notification at the summary time with Yes and No for the
  companion app, at most three a day; more become one without buttons. The
  answer is the event `mobile_app_notification_action` with the random id of
  the question.
- The phone does not have to belong to an administrator. An administrator chose
  it as a target, and the answer can only change the date of a battery.
- An entry made without a question is a line in the next summary that is sent
  anyway.

## Consequences

- Two more entities per device with a battery, unavailable most of the time.
- One statistics query a day instead of one an hour. A change is asked or
  entered one to three days later, with the right date.
- Open questions, the count and the last firmware change (14 days) are stored.
- A new scale after silent firmware looks like a change. While it asks that is
  a No; afterwards it can be a wrong entry, and taking it back starts the
  questions again.
- Diagnostics count the answers, so the assumptions can be checked on real
  changes. New numbers need an amendment here.

Decided by: owner (#93 to #96): the way of detecting, asking first and the end
of the questions. The numbers are assumptions of this ADR.

## Amendment 2027-01-01: an answer on the page (ADR-0014)

Section 4 gets a third place: an open question is also on the page in the sidebar,
with Yes and No, through the action `answer_battery_change` for administrators.
The first answer counts, wherever it is given. Decided by: ADR-0014.
