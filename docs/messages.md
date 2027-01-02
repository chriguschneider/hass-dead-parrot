# Messages

Dead Parrot can send messages to your phone. Back to the
[README](../README.md); a German version is in the
[Anleitung](de/anleitung.md).

## Choosing a target

Messages are off until you choose a target: Settings → Devices & services →
Dead Parrot → **Configure**, section **Messages**, **Targets**. The companion
app's action `notify.mobile_app_<phone>` gets everything below; any other
`notify` action or notify entity gets title and text only. Then try it with
`dead_parrot.test_message`. The options of the section are in
[reference.md](reference.md#options).

## What arrives when

A new installation sends nothing until its setup on the page is finished (or the
options are saved once); then it looks at once. `dead_parrot.test_message` works
as always.

- **At once**, for a `critical` problem that is not muted and not explained by
  what the device hangs on: the device, its area, what is wrong and since when,
  such as *Front Door Lock* / *Offline for 15 minutes.* Problems that come up
  within 30 seconds are one message; with more than 5 devices it names the
  first 5 by name and the number of the others. An access point says how many
  devices hang on it: *Keeps dropping out: 7 times in the last hour. 12 devices
  are affected.* Each problem comes once.
  A low battery says what is needed when that is known: *Battery 8 %, needs
  2× AAA, last changed on 3 November.* Parts that are unknown are left out.
- **When it is over**, the same notification is replaced by *OK again: Front
  Door Lock* / *Was offline for 2 hours.* (option `say_when_over`). A problem
  you mute, switch off, or whose device you delete is only removed from the
  phone.
- **Once a day** at `summary_time`, only if a `daily` or `critical` problem is
  there that no summary has named yet: the new ones first, then how many known
  ones are still open, and the integrations that are not loaded. Five or more
  devices with the same problem in one integration are one line. The same
  broken lamp is in one summary, not in every one. If Home Assistant was not
  running at that time, the summary comes after the start, until 4 hours
  after `summary_time`; otherwise the next day. A battery change Dead Parrot
  entered by itself is one line of the next summary that is sent anyway:
  *Garden sensor: battery change on 3 November entered without asking*. It
  never causes a summary.
- **A failed update** ([checks.md](checks.md#failed-updates)) is `daily` by
  default, so it is in the next summary once and not again the next day, and
  sends nothing at once: *Garden plug: failed 3 times to update*, or *Garden
  plug: not back after an update, no further device is updated until it is*.
  With `level: critical` it comes at once. Updates that wait, are due or are
  *Manual* never appear in a message.
- **A question about a battery change**
  ([settings.md](settings.md#battery-type-and-changes)) comes at the summary
  time as a notification of its own, never as a critical one: *Garden sensor*
  / *Battery replaced on 3 November? It went from 12 to 100 %.* The companion
  app shows the buttons **Yes** and **No**; any other target gets the text and
  *Answer on the device page.* At most three questions a day, each on its
  own; four or more on one day are a single notification without buttons that
  says how many there are and names the first three devices. Every phone that
  is a target may answer, and the first answer counts. An answer, on a phone
  or on the device page, takes the notification off every phone, as does a
  question that closes after 14 days. A question is sent once, also over a
  restart.
- **Never** for `info`, muted problems and devices explained by a cause, and
  nothing in the first ten minutes after Home Assistant started. A restart
  sends nothing twice. When you choose a target for the first time, the open
  critical problems are sent once.

## A silent phone

A critical message arrives at once but a silent phone stays silent, unless the
check is `urgent`: by default smoke, gas, carbon monoxide, overheating and
overpowering. Change it per sensor, device or for all with
`dead_parrot.set_check` and `urgent` ([settings.md](settings.md)), or switch
it off for all with `urgent_breaks_through`. On Android, critical messages use
their own notification channel *dead_parrot_critical*, the summary
*dead_parrot_summary*, and urgent ones *alarm_stream*: change sound and
importance of each on the phone. On iOS an urgent message is a critical alert.

## When a target fails

A target that fails does not stop the others: a critical message is tried
again every minute for 30 minutes, a summary or a question for an hour, then
the log says so. A target that no longer exists shows up under Settings → Repairs.

## Language

Texts are in German when Home Assistant is set to German, otherwise in
English; choose `de` or `en` under `language` to have them in that language
whatever Home Assistant is set to, the test message included.

## Your own messages

If you prefer to build your own messages, the event
`event.dead_parrot_incident` and the Health sensors stay as they are.
