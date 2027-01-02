# Upstream facts

Measured facts about every external system this repo talks to: endpoints,
file formats, units, update cadence, limits, quirks. Agents read this file
before they touch anything that depends on an upstream, and every lookup
table or constant in the code cites a line here, a URL or a fixture.

Write what you **measured**, with the date and how (command, file), not what
a documentation page promises. When the upstream changes, add a dated entry
instead of rewriting history.

There is no external service. The upstream is Home Assistant: its registries,
states and long-term statistics.

## Signal sensors in the registries

- **Measured:** 2026-12-30, entity and device registry of one live system
  (Home Assistant 2026.12.4), sensors with device class `signal_strength` or a
  link quality:

  | Platform | Count | Unit | Device class | Device connection | Enabled by default |
  |---|---|---|---|---|---|
  | `shelly` (Wi-Fi) | 138 | dBm | `signal_strength` | `mac` | yes on this system |
  | `bthome` (Bluetooth) | 62 | dBm | `signal_strength` | `bluetooth` | 40 yes, 22 no |
  | `mqtt` (Zigbee2MQTT) | 55 | lqi | none | none | no |
  | `zwave_js` nodes | 5 | dBm | `signal_strength` | none | no |
  | `zwave_js` controller noise | 8 | dBm | `signal_strength` | none | no |
  | `bermuda` (tracking) | 12 | dBm | `signal_strength` | `bluetooth`, `ibeacon` | no |
  | `mobile_app` | 10 | dBm | `signal_strength` | none | no |

- **State class:** all device sensors above are `measurement`, so they have
  long-term statistics once enabled. The four "current" Z-Wave controller
  channels have none.
- **Z-Wave node or controller** (#86): read 2026-12-31 in
  `homeassistant/components/zwave_js/sensor.py`, source of the Home Assistant
  version in `requirements_test.txt`. The RSSI of a node is a statistics
  sensor with translation key `signal_strength` (key `rssi`,
  `ENTITY_DESCRIPTION_NODE_STATISTICS_LIST`); the controller's own node gets
  the controller list instead, whose noise sensors have translation keys
  `signal_noise` (current, no state class) and `avg_signal_noise`
  (`measurement`). All are `signal_strength` in dBm and disabled by default
  (`ZWaveJSStatisticsSensorEntityDescription.entity_registry_enabled_default
  = False`). A Z-Wave device has no connection, so the radio is told by the
  platform `zwave_js` and the translation key.
- **Zigbee2MQTT link quality** (#87): the table above, measured
  2026-12-30, is all that is recorded: platform `mqtt`, unit `lqi`, no device
  class, no device connection, disabled by default, state class
  `measurement`. The radio is told by platform and unit, and by the device
  identifier (entry of 2026-12-31 below). Zigbee history exists only from
  2026-12-30.
- **Zigbee2MQTT device identifier** (#87): read 2026-12-31.
  - Zigbee2MQTT, `lib/extension/homeassistant.ts`, commit `fcf8745759`
    (2026-11-27), `getDevicePayload`:
    ``identifiers: [`${identifierPostfix}_${entity.options.ID}`]``, where
    `identifierPostfix` is `zigbee2mqtt` for a device and
    `zigbee2mqtt_<base topic>` for a group. The ID of a device is its IEEE
    address, so a device has `zigbee2mqtt_0x<16 hex digits>`.
  - Home Assistant 2026.12.4, `homeassistant/components/mqtt/entity.py`:
    `identifiers={(DOMAIN, id_) for id_ in specifications[CONF_IDENTIFIERS]}`,
    so the device registry has `("mqtt", "zigbee2mqtt_0x…")`.
  - Used: an `lqi` sensor counts only on a device with an `mqtt` identifier
    that starts with `zigbee2mqtt_0x`. That leaves out groups, the bridge and
    any other MQTT device with an `lqi` sensor.
- **Not a device's link quality:** Bermuda (distance tracking), `mobile_app`
  (a phone moves) and the Z-Wave controller's background noise. Leave them out.
- **Entity ids do not tell the radio:** both `_rssi` and `_signal_strength`
  occur for the same platform.
- **Matter over Thread:** no signal sensor at all, only channel, network name
  and routing role.
- **Silent failure:** on 2026-12-13 the Thread radio of this system hung for
  over an hour and no Matter entity became `unavailable`; all kept their last
  value. "Unavailable" alone does not catch that.

## Devices

- **One config entry, one registry entry:** in Home Assistant 2026.10 a
  device registry entry belongs to exactly one config entry
  (`DeviceEntry.config_entry_id`; `config_entries` and `primary_config_entry`
  are deprecated shims). Read 2026-12-30, source of the Home Assistant version
  in `requirements_test.txt`; checked in a test: two config entries that
  register the same `mac` connection get two registry entries.
- **Child devices** (#72): `DeviceRegistry.async_get(device_id)` can return a
  `ChildDeviceEntry` (`homeassistant/helpers/device_registry.py`), which
  has only the fields of `BaseDeviceEntry` plus `parent_device_id`; it is not
  a `DeviceEntry`. `connections`, `via_device_id`, `manufacturer`, `model`,
  `model_id`, `sw_version`, `hw_version`, `serial_number`, `entry_type` and
  `configuration_url` do not exist on it (`_CHILD_DEVICE_COMPAT_ATTRS`): a
  custom integration that reads one gets a default and a log warning, "will
  stop working in Home Assistant 2027.9.0". `name`, `name_by_user`, `area_id`,
  `config_entry_id` and `disabled` are on both. `DeviceRegistry.devices`
  lists main devices only (children are in `child_devices`). Read 2026-12-31,
  source of the Home Assistant version in `requirements_test.txt`. Dead
  Parrot skips a child device whose signal sensor it finds (`isinstance(device,
  dr.DeviceEntry)`, which also holds where children do not exist yet);
  everything else it reads from a registry entry is on both kinds.
- **A device below another** (#84): `DeviceInfo` has `via_device_id`, a device
  registry id, and no `via_device` key; `async_get_or_create(via_device=…)`
  logs a deprecation ("2027.8.0", `_DEPRECATED_DEVICE_INFO_PARAMETERS`), and
  `DeviceRegistry.async_get_device` raises in tests, because identifiers are
  unique within one config entry only
  (`async_get_device_by_identifier(identifier, config_entry_id)`). Read
  2026-12-31, `homeassistant/helpers/device_registry.py` of the Home Assistant
  version in `requirements_test.txt`. The group devices name the Dead Parrot
  device by its id.
- **The same device twice:** a Wi-Fi device that UniFi also sees as a network
  client has one registry entry of its own integration and one of `unifi`,
  with the same `mac` connection. Measured by the owner on one live system
  (#44): 138 of 138 Wi-Fi devices.
- **Network equipment of UniFi** (router, switch, access point) has a sensor
  with translation key `device_state` and stays available when the equipment
  is away; offline states are `disconnected`, `heartbeat_missed`, `isolated`
  and `adoption_failed`. When the sensor itself is `unavailable`, the
  controller is missing (#44). ADR-0008 section 4.
- **Size of one real system** (#44): about 400 devices and 8,000 entities.
- **Waiting times** (#44, measured by the owner over 10 days): with one hour,
  6 of 10 days had something new, mostly lamps without power for a while;
  with 12 hours two real outages were left. The modules of `huawei_solar`
  sleep at night, up to 16.2 hours.
- **Dropouts** (#46, measured by the owner on one system over 10 days): one
  UniFi access point was `disconnected` 1,718 times for 63 seconds on average,
  about 7 times an hour. The six other access points had no dropout at all;
  all of them were `unavailable` only while Home Assistant or the controller
  restarted. A waiting time of 15 minutes never sees such an access point.
- **Access point of a client:** the UniFi `device_tracker` of a client names
  its access point in the attribute `ap_mac` only while the client is
  connected; an offline client has only `mac`, `name` and `oui`
  (`CLIENT_CONNECTED_ATTRIBUTES` and `extra_state_attributes` in
  `homeassistant/components/unifi/device_tracker.py`). The access point's
  device registry entry carries its MAC as `mac` connection
  (`homeassistant/components/unifi/entity.py`, `async_device_device_info_fn`).
  Read 2026-12-30, source of the Home Assistant version in
  `requirements_test.txt`.
- **New firmware** (#95): when a field of a device registry entry changes,
  Home Assistant fires `device_registry_updated` with `action: update`,
  `device_id` and `changes`, the *old* values of the fields that changed
  (`DeviceRegistry.async_update_device` and
  `_EventDeviceRegistryUpdatedData_Update` in
  `homeassistant/helpers/device_registry.py`). A new firmware version is
  `sw_version` in `changes`; an old value of null is the first version, not a
  new one. Read 2026-12-31, source of the Home Assistant version in
  `requirements_test.txt`.
- **`DeviceInfo` and `via_device_id`** (#118): in 2026.10.0
  `homeassistant/helpers/device_registry.py` declares `DeviceInfo` as a
  `TypedDict(total=False)` with `via_device_id: str`. In 2026.12.4 it is a
  `@dataclass(eq=False, repr=False, slots=True)` with keyword-only fields,
  `via_device_id: str | Undefined | None = Undefined` among them. Its
  compatibility layer (`_DeviceInfoMapping`) logs *sets DeviceInfo[...]; set
  the attribute instead* on `info["x"] = ...` (`breaks_in_ha_version`
  2027.12.0); "the attribute" is the dataclass field, not an entity
  attribute. The same layer deprecates reading too: `info["x"]`, `in`,
  `.get()`, `.keys()`, `.items()`, `.update()` and `**info`. Passing
  `via_device_id` to the `DeviceInfo(...)` constructor works on both and does
  not warn, so the code never writes to or reads from a built `DeviceInfo`.
  Read from the tags 2026.10.0 and 2026.12.4 of `home-assistant/core`.
- **Helpers** such as `battery_notes` add entities to the device of another
  integration under a config entry of their own; they say nothing about the
  device.

## Batteries and faults

Measured by the owner on one live system over 10 days, entered 2026-12-30
(#48). Keys are translation keys of the entity registry, states as Home
Assistant shows them.

- **Battery Notes** adds a sensor with translation key `battery_plus` to the
  device it describes, under its own config entry, in percent.
- **Matter** adds a sensor with translation key `battery_replacement_description`
  (the type, such as `AAA`). From Home Assistant **2026.12** it also adds a
  sensor with translation key `battery_quantity` (`PowerSourceBatQuantity` in
  `homeassistant/components/matter/sensor.py`, tag `2026.12.0`; diagnostic
  category, not created when the device reports 0). The version in
  `requirements_test.txt` (2026.10.4) does not have it, so it is read when it
  is there. A quantity in the type text (`2x AAA`) wins over it; a quantity
  that is missing, 0 or not a whole number leaves the type alone.
- **No battery to change:** `huawei_solar` (house storage), `mobile_app`,
  `familylink`, `husqvarna_automower`, `dreame_vacuum` and `aiper` charge
  themselves.
- **Locks** report `jammed` for less than 2 seconds while locking (four times
  in 10 days) and once stayed `jammed` for almost 8 hours.
- **Vacuums** (`dreame_vacuum`) report `washboard_level` in their `error`
  sensor for seconds on every return to the dock; the fine state is
  `no_error`. The `error` sensor of `husqvarna_automower` also shows
  `wait_updating`, which is no fault.
- **A tumble dryer** had a binary sensor of class `problem` on for 43 seconds.
- **`huawei_solar`** has sensors `alarm` and `alarms`; without an alarm their
  state is `None`.
- **`miele`** `notification_active` also turns on when a programme has
  finished.
- **`synology_dsm`** `status` (class `safety`) gives advice on settings, not a
  defect; `disk_exceed_bad_sector_thr` and `disk_below_remain_life_thr` are
  defects of a disk.
- **`shelly`** protections have the keys `overheating`, `overpowering`,
  `overcurrent` and `overvoltage`, each also with `_with_channel_name`, and
  `restart_required`.
- **`unifiprotect`** alarms have the keys `smoke_alarm_detected` and
  `co_alarm_detected`.
- **`solar_twin`** registers its device as a service (`entry_type: service`)
  and has binary sensors of class `problem`.
- **Correction 2026-12-31 (#52):** the integration above is registered as
  **`bright_side`**; `solar_twin` does not exist. Its fault sensors have device
  class `problem` and translation key `weak_panel`, on `service` devices.

## System and value sensors

Entered 2026-12-31 (#54). The rows of the value table in `defaults.py` and
their limits were set by the owner in #54; the keys below were read in the
source of the Home Assistant version in `requirements_test.txt` (2026.10.4).

- **`systemmonitor`** (`homeassistant/components/systemmonitor/sensor.py`):
  sensors with translation keys `disk_use_percent` (`%`, one per mount point:
  the unique id is the key and the mount point, `slugify(f"{key}_{argument}")`),
  `memory_use_percent` (`%`), `processor_temperature` (`°C`, device class
  `temperature`), `memory_pressure_some_avg60`, `io_pressure_some_avg60` and
  `cpu_pressure_some_avg60` (`%`). Its device is a service
  (`entry_type=DeviceEntryType.SERVICE`).
- **`backup`** (`homeassistant/components/backup/sensor.py`, `entity.py`):
  `last_successful_automatic_backup`, device class `timestamp`; its device is
  a service.
- **`smlight`** (`homeassistant/components/smlight/sensor.py`):
  `zigbee_temperature`, device class `temperature`.
- **`glances`** uses `disk_use_percent` and `memory_use_percent` as keys too;
  the table matches the integration as well, so glances is not covered.
- **`dreame_vacuum`** is a custom integration: the keys `main_brush_left`,
  `side_brush_left`, `filter_left`, `sensor_dirty_left`, `wheel_dirty_left`
  and `detergent_status` with the state `low_detergent` were given by the
  owner in #54, from one live system. Their unit is not recorded here; the
  messages read it from the sensor.
- **`last_reported`** (`homeassistant/core.py`, `State.last_reported`): the
  last time a state was written, also with the same state and attributes; such
  a write changes neither `last_changed` nor `last_updated` and fires
  `state_reported` instead of `state_changed` (`StateMachine.async_set_internal`).
  A new `State` gets `last_reported = utcnow()` unless one is passed, so after
  a restart, when the state machine starts empty, it says nothing about the
  time before. Read 2026-12-31, same source.

## Messages to the companion app

Entered 2026-12-31 (#52). What the companion app reads in `data` of its notify
action `notify.mobile_app_<device>`; Home Assistant itself only passes `data`
on (`homeassistant/components/mobile_app/notify.py`, read 2026-12-31, source
of the Home Assistant version in `requirements_test.txt`).

- **Set by the owner in #52:** Android `ttl: 0`, `priority: high`,
  `channel: alarm_stream` to break through a silent phone; iOS
  `push.sound.critical: 1`. All other critical messages `ttl: 0`,
  `priority: high` and a channel of their own, the summary another one.
- **Read in the companion documentation on 2026-12-31**
  (<https://companion.home-assistant.io/docs/notifications/critical-notifications>,
  <https://companion.home-assistant.io/docs/notifications/notifications-basic>):
  - Android: `ttl: 0`, `priority: high` and `channel: alarm_stream` directly in
    `data` ring on a phone set to vibrate or silent. The page does not say
    that `alarm_stream` also breaks through Do Not Disturb.
  - iOS: `push: {sound: {name: default, critical: 1, volume: 1.0}}`. iOS does
    not replace or group critical notifications.
  - `tag` replaces the notification with the same tag, `group` groups them;
    on Android the same tag must not be used in another group.
  - `clickAction` (Android) and `url` (iOS) take a path of Home Assistant that
    starts with `/`.
  - The message `clear_notification` with `data.tag` removes a notification.
  - `importance` of an Android channel counts when the channel is created;
    later it can only be lowered, and a choice of the user stays.
- **iOS `push`:** Home Assistant's own timers send
  `push: {interruption-level: time-sensitive}` in `data`
  (`homeassistant/components/mobile_app/timers.py`), so `push` is the key for
  iOS options. Read 2026-12-31.
- **Buttons** (#96), read in the companion documentation on 2026-12-31
  (<https://companion.home-assistant.io/docs/notifications/actionable-notifications>):
  `data.actions` is a list of `action` (an id) and `title`; Android shows up to
  three, iOS around ten. A press fires the event
  `mobile_app_notification_action` with `action`. Android also returns the
  `data` that was sent, iOS only `action_data`, so the id alone must be enough.
  The app fires it through its webhook, with the user of the phone as context
  (`homeassistant/components/mobile_app/webhook.py`, `webhook_fire_event`).
- **Notify entities** take `title` and `message` through
  `notify.send_message` (`homeassistant/components/notify/const.py`,
  `SERVICE_SEND_MESSAGE`, `ATTR_TITLE`, `ATTR_MESSAGE`). Read 2026-12-31.

## Connection sensors

Read 2026-12-31 in the source of Home Assistant 2026.12.4, unless noted
otherwise (#97, #98). Binary sensors with device class `connectivity`.

- **Count in one house** (counted by the owner): `smlight` 4, `esphome` 4,
  `silly_walks` 4, `template` 4, `surepetcare` 2, `aiper` 2, `mobile_app` 2, one
  each of `cloud`, `home_connect` and `mqtt`. How often they are `off` was not
  measured.
- **`esphome`** (`binary_sensor.py`): a status sensor
  (`is_status_binary_sensor`) is always available; its state is the
  availability of the device. So the device never has all entities
  `unavailable`.
- **`home_connect`** (`binary_sensor.py`, `entity.py`): the connection sensor is
  available while the coordinator updates; every other entity needs
  `appliance.info.connected`. The same gap.
- **`surepetcare`** (`binary_sensor.py`): the sensor of a hub is only available
  while it is `on`, so it is never `off`; that of a device can be `off`.
- **`smlight`** (`binary_sensor.py`): `ethernet` and `internet` are enabled by
  default, `wifi` and `vpn` are not. A port that is not used is `off`.
- **`shelly`** (`binary_sensor.py`): `cloud`, disabled by default; `off` for
  everybody who does not use the cloud.
- **`cloud`** (`binary_sensor.py`): *Remote UI*, an entity without a device.
- **Zigbee2MQTT bridge:** `lib/extension/homeassistant.ts`, default branch, read
  2026-12-31: `connection_state` has class `connectivity`, `online` and
  `offline` from the topic `bridge/state`, and `availability: false`, so it stays
  available and says `off` when the bridge is gone. The other entities of the
  bridge and of its devices use `bridge/state` for their availability.

## Apps and updates

Read 2026-12-31 in the source of Home Assistant 2026.12.4 (#99, #100).

- **Running:** `homeassistant/components/hassio/binary_sensor.py` has one binary
  sensor per app with device class `running` and no translation key, `on` only
  in the state `started`, **disabled by default**. The device of an app is a
  service (`coordinator.py`, `entry_type`). No entity says whether an app starts
  by itself or on demand.
- **Updates:** 314 `update` entities in one house, counted by the owner. An
  `update` entity is `on` while a newer version can be installed; a skipped
  version is `off`.

## Update entities

Read 2027-01-01 in the source of Home Assistant 2026.12.4 (ADR-0013), paths
below `homeassistant/components/`.

- **State** (`update/entity.py`, `UpdateEntity.state`): null without an
  installed or latest version; `off` when the latest is skipped or equals the
  installed one; else `on` if it is newer. When the two cannot be compared
  (`AwesomeVersionCompareException`) `has_update` is true, so it is `on`.
- **No release date** among the attributes: `auto_update`,
  `display_precision`, `installed_version`, `in_progress`, `latest_version`,
  `release_summary`, `release_url`, `skipped_version`, `title`,
  `update_percentage`.
- **`in_progress`** is the integration's own with the feature `PROGRESS`, else
  true while the install call runs. Both are set to false when the call ends
  (`async_install_with_progress`).
- **`update.install`** (`update/services.py`) needs the feature `INSTALL`, is for
  administrators (a call without a user is allowed, `helpers/service.py`), and
  raises when nothing is offered or one is in progress. 2026.10.0 is the same in
  these points.
- **`shelly`** (`update.py`): the call only starts it. `in_progress` is true
  until the device reports the end or connects again. The beta entity has the
  translation key `beta_firmware` and is disabled by default. A sleeping device
  has no `INSTALL`. First generation versions look like
  `20230913-111730/v1.14.0-gcb84623`, a test version
  `20231107-162609/v1.14.1-rc1-g0617c15` (`tests/components/shelly/test_update.py`).
  A large update may take two steps (`nsteps`).
- **`matter`** (`update.py`): looked for every 12 hours. `in_progress` comes
  from the device (`OtaSoftwareUpdateRequestor.UpdateState`), so it is right
  again after a restart. Raises when the device is not ready
  (`UpdatePossible`). Ten seconds after an install it looks again, as some
  devices need several versions in turn. When two versions have the same text
  the latest gets its number in brackets. A source other than the main network
  is named in the release notes only.
- **`mqtt`, Zigbee2MQTT** (`mqtt/update.py`; `lib/extension/homeassistant.ts` and
  `otaUpdate.ts` of Koenkk/zigbee2mqtt, commit 11eb3b11): the call only
  publishes. `in_progress` is the state `updating`; after a failure the state is
  `available` again. Versions are whole numbers. A sleeping device fails; its
  *schedule* cannot be reached from the entity.
- **`esphome`** (`update.py`): the entity of the dashboard is disabled by
  default, compiles and uploads within the call, and waits without a limit for
  a device in deep sleep. A device can have an `update` entity of its own too.
- **`zha`, `zwave_js`** (`update.py`): the call lasts until the end. Z-Wave
  offers the channel `stable` only and follows the progress only during the
  call, so not after a restart.
- **Not for unattended installs:** `unifi`, `smlight`, `synology_dsm`, `hassio`
  have update entities for network equipment, a radio, storage and Home
  Assistant with its apps. The devices of HACS are services
  (`custom_components/hacs/entity.py`).
- **Child devices** (`helpers/device_registry.py`): the channels of a Shelly with
  several are `ChildDeviceInfo` with `parent_device_id`, not `via_device_id`
  (`shelly/utils.py`), so a door can be on a child while the update is on the
  parent. `async_entries_for_parent_device` lists them, in 2026.10.0 too. Nodes
  of Z-Wave, ZHA, Zigbee2MQTT and bridged Matter devices have `via_device_id`.
- **A switch shown as something else** (`switch_as_x/entity.py`) adds a `cover`,
  `lock` or `valve` to the device of the switch.
- **Blueprints** (`blueprint/models.py`, `async_populate`): copied only from the
  folder of the integration whose domain the blueprint has (`automation`), not
  from a custom integration.

## Library of Battery Notes

- **Read:** 2026-12-31, `library/library.json` of
  `andrew-codechimp/HA-Battery-Notes`, commit
  `f6499349723d38baf5046feb8e521c7299386b9b`, licence MIT
  (`LICENSE`, Copyright (c) 2023-2026 Andrew Jackson). Not in this repo yet
  (#102).
- **Copied** (entry of 2027-01-01, #102): that commit is now
  `custom_components/dead_parrot/library/battery_notes.json`, with the licence
  as `battery_notes.LICENSE`, both unchanged. One device has `"model_id": ""`
  (Ember, `Ember Mug 2 (14oz)`); Dead Parrot reads an empty `model_id` or
  `hw_version` as none.
- **Size:** 2,432 devices, 409 KB. `manufacturer`, `model` and `battery_type`
  always; `battery_quantity` in 1,063, omitted for one battery
  (`library/schema.json`); `model_id` in 570, `hw_version` in 321,
  `model_match_method` in 15, all `startswith` (the schema also has `endswith`
  and `contains`; without it the model must be equal).
- **Types that are none:** `MANUAL` in 58 entries, `Manual` in one, meaning left
  open on purpose. `Rechargeable` in 223, `Irreplaceable` in 11.
- **`ignored_domains`:** `music_assistant` and `unifi`.
- **Matching** (`custom_components/battery_notes/library.py`): without regard to
  upper and lower case; an entry with a `model_id` or `hw_version` does not match
  a device that lacks it.
- **Compared in one house** (by the owner, 103 devices with a known type): 45
  right, 24 `MANUAL`, 34 missing, none wrong.

## Panels

Read in the source of Home Assistant 2026.10.0 and 2026.12.4 (core) and of the
frontend releases they ship, 20260930.2 and 20261125.7. Tried against 2026.10.4 in
a test: register, reload, disable, enable, remove.

- `homeassistant/components/panel_custom/__init__.py`, `async_register_panel`: same
  signature in both versions. Registering a path twice raises `ValueError`.
- `homeassistant/components/frontend/__init__.py`: `async_panel_exists`,
  `async_remove_panel`. Every change fires `panels_updated`. `get_panels` leaves
  out panels with `require_admin` for other users. `frontend/update_panel` lets an
  administrator change title, icon and visibility.
- `homeassistant/components/lovelace/dashboard.py`: the path of a dashboard needs a
  hyphen.
- Frontend `src/layouts/partial-panel-resolver.ts`: when the open panel is gone from
  the list, the user is sent to the default dashboard.
- Frontend `src/panels/custom/ha-panel-custom.ts`: without an iframe the element is
  created in Home Assistant's document and gets `hass`, `narrow`, `route` and
  `panel`. A tab hidden for five minutes takes it out and builds it again.
- Frontend `src/common/dom/load_resource.ts`: the element is created as soon as the module
  has loaded, so it must be defined without a top-level `await`.
- Frontend `src/panels/config/integrations/ha-config-entry-row.ts`: with
  `config_panel_domain` the gear links to the panel instead of the options.
- The service worker answers such files from its cache first and fetches them
  afterwards, so a changed file needs a new address.
- `hass-toggle-menu` (bubbling, composed) opens the sidebar.
- `homeassistant/components/recorder/history`: `state_changes_during_period`, same
  signature in both versions.
- `homeassistant/components/unifi/sensor.py`: "Uptime" is a timestamp of the last
  start, sensor class `uptime`, on by default, unknown while the device is offline.
- Area and floor registries keep the order the user gave them.

The entry in the sidebar, read in the same versions. The first two points are
tried in `tests/test_panel.py` against 2026.10.4 (#148); the frontend points are
**not tried yet** in a real browser:

- `frontend.async_register_built_in_panel(..., update=True)` replaces a panel that is
  there and fires `panels_updated`; `panel_custom.async_register_panel` has no
  `update`. A panel of ours has `component_name="custom"` and the key `_panel_custom`
  in its `config`.
- `get_panels` puts the name and symbol set with `frontend/update_panel` over ours, and
  lets that command lift `require_admin`. Home Assistant's own dialog for it offers
  only built-in pages (`PANEL_DASHBOARDS` in `ha-config-lovelace-dashboards.ts`).
- Frontend `src/layouts/partial-panel-resolver.ts` and
  `src/panels/custom/ha-panel-custom.ts`: when anything in the entry of the open panel
  differs, its name too, the element is removed and created again.
- Frontend `src/data/custom_icons.ts`: sets in `window.customIcons`, each with
  `getIcon(name)`, which promises `path`, `secondaryPath` and `viewBox`. The frontend
  keeps the object it finds when it starts, so a set is added to it; a new object in
  its place is not seen.
- Frontend `src/components/ha-icon.ts`: when the set is missing at the moment a symbol is
  drawn, the symbol stays empty. It does not look again, and another symbol of the
  same set does not help either; only an `mdi:` one or a new load of the page does. Once the set is there, setting
  `icon` to an `mdi:` symbol and back draws ours (tried by hass-silly-walks on
  2026.10.4).
- Frontend `src/html/index.html.template`: the modules of `add_extra_js_url` are
  imported after the start of the app, without waiting for each other. Whether
  ours is there before the sidebar is a race. In safe mode none is loaded.
- `ha-menu-button` is loaded with the loading screen, which shows only after 400 ms,
  or with a page of Home Assistant. Opened directly, our page can be there first.
- `handle_safe_area` of `async_register_panel` (corrected 2027-01-01): with it on,
  the page has to keep clear of the edge of the phone itself. Without it
  `ha-panel-custom` pads the page with the safe areas (home-assistant/frontend#53127,
  in every version we support) and sets `--safe-area-inset-top` and
  `--safe-area-inset-bottom` for the page. We leave it off and take the two off the
  height of the page. Seen in Home Assistant 2026.12.4: with it on, the head went
  under the notch.

Who sees the page (#224). The server side read in the source of Home Assistant
2026.10.4 and tried in `tests/test_viewers.py`; the frontend side from the design
the owner's extensions share, tried by another extension of the owner on
2026.12.4. **No public interface**: try it again after a big update.

- `homeassistant/components/frontend/storage.py`, `async_user_store(hass,
  user_id)`: the store `frontend.user_data_<user_id>` that the commands
  `frontend/get_user_data` and `frontend/set_user_data` use; `async_set_item`
  saves and tells every subscriber at once, so an open sidebar changes without a
  reload.
- *Edit sidebar* writes the key `sidebar` there, with `hiddenPanels` (the paths of
  hidden pages) and `panelOrder`. Without that key on the server the browser uses
  its own list, `sidebarHiddenPanels` in `localStorage` (JSON), and a list on the
  server, an empty one too, covers it. The page where a user starts stays visible.
- `get_panels` leaves out a panel with `require_admin` for other users;
  `async_register_built_in_panel(..., update=True)` changes `require_admin` and
  `show_in_sidebar` at once. `show_in_sidebar=False` keeps the address working.
- `homeassistant/auth/__init__.py`: `user_added`, `user_updated` and `user_removed`
  on the bus, with `user_id`. `async_get_users` includes users Home Assistant made
  itself (`system_generated`) and inactive ones.
- `homeassistant/helpers/service.py`, `async_register_admin_service`: refuses a
  call whose context has a user who is no administrator with `Unauthorized`; a call
  without a user (an automation) passes.

## Config entries that do not load

Read in the source of Home Assistant 2026.10.4,
`homeassistant/config_entries.py`, and tried in a test (2027-01-01).

- `ConfigEntryNotReady` gives the state `setup_retry`. The next attempt comes after
  5, 10, 20, 40, 80, 160, 320 and then every 600 seconds
  (`SETUP_RETRY_MAX_WAIT`).
- **Every attempt changes the state to `setup_in_progress`** until it ends, which
  takes as long as the integration waits for an answer. Who looks at that moment
  sees neither `setup_retry` nor `loaded`. Dead Parrot 0.1.0-beta.3 looks once a
  minute and then starts its 15 minutes again: with attempts of one minute it
  listed the integration at no time in 3 hours.
- `ConfigEntryAuthFailed` gives `setup_error` and, where the integration has one,
  starts a flow with the source `reauth`; `entry.async_get_active_flows(hass,
  {SOURCE_REAUTH})` finds it.
- `setup_error` is not tried again without a user. `failed_unload` and
  `migration_error` cannot be reloaded (`recoverable` is false): only a restart of
  Home Assistant tries again.
- `entry.reason` is the text of the exception, mostly English, and can contain an
  address or an account. With `error_reason_translation_key`, `_domain` and
  `_placeholders` it can be translated (category `exceptions`).

## Long-term statistics

- **Read:** 2026-12-30, source of Home Assistant 2026.10.4
- **Call:** `homeassistant.components.recorder.statistics.statistics_during_period(
  hass, start_time, end_time, statistic_ids, period, units, types)`, blocking,
  so it runs through `homeassistant.helpers.recorder.get_instance(hass)
  .async_add_executor_job(...)`. `statistic_ids` is a set of entity ids,
  `period` `"day"` or `"hour"`, `types` `{"mean"}`.
- **Hourly rows** carry `start` as a UTC timestamp in seconds, the top of the
  hour. The battery change (#95) reads the hourly means of 60 days of every
  battery sensor in one call a day.
- **Units:** the values come in the unit the sensor's state shows now, or in
  the one asked for per unit class with `units`
  (`_get_statistic_to_display_unit_converter` in
  `homeassistant/components/recorder/statistics.py`). `%` is of class
  `unitless` (`UnitlessRatioConverter` in `homeassistant/util/unit_conversion.py`),
  so a battery whose state has no unit, as while it is unavailable, would be
  read as a ratio of 0 to 1. The battery change asks for
  `{"unitless": "%"}`. Read 2026-12-31, source of the Home Assistant version in
  `requirements_test.txt`.
- **Retention:** kept forever, while states are purged after 10 days by
  default.
- **Days** are local days of the configured time zone.
- **Attributes:** the recorder drops attributes above 16384 bytes
  (`MAX_STATE_ATTRS_BYTES`). Lists of devices belong in
  `_unrecorded_attributes`.

## How signals behave

- **Measured:** 2026-12-30, daily means of 138 Wi-Fi and 37 Bluetooth sensors
  from 2026-10-01 to 2026-12-29
- **Spread of the daily mean** (standard deviation, Wi-Fi, before the outage
  below): median 3 dB, 90 % below 6 dB, worst 16 dB. A fixed drop alone is
  therefore too nervous for some devices.
- **An access point that failed again and again from about 2026-12-09:** 11
  Wi-Fi devices opened a problem on 2026-12-10 with the rule of ADR-0003.
  With the usual limit of -75 dBm three devices were below it that day.
- **Bluetooth, 2026-12-05:** 14 of 37 sensors opened a problem on one day, with
  drops of up to 46 dB, and most stayed there. Home Assistant 2026.12 was installed in the same days;
  the cause is not known. Such a step is one incident, not 14 warnings.
- **Bluetooth, cause of the step of 2026-12-05** (entry of 2026-12-30, #27;
  the entry above stays as it was): since Home Assistant 2026.12 `bthome`
  registers battery devices (`sleepy_device`) as event-driven
  (`coordinator.async_set_event_driven`), and habluetooth 7.2.0 then takes
  every new payload from whichever scanner delivers it first, regardless of
  signal strength (Bluetooth-Devices/habluetooth#663, so that no button press
  is lost). The signal sensor shows the level of that scanner.
  - **Measured:** 2026-12-30, live system, Home Assistant 2026.12.4: for 12 of
    12 checked devices the strongest scanner heard the device at -31 to
    -59 dBm while the sensor showed -66 to -90 dBm (e.g. sensor -90, strongest
    scanner -35). The hourly means step down by 20 to 50 dB in the hour
    2026.12.0 was installed (2026-12-04, 19:00 to 20:00).
  - **Strongest scanner:** `homeassistant.components.bluetooth
    .async_scanner_devices_by_address(hass, address, connectable=False)`
    returns one entry per scanner that hears the address, each with
    `advertisement.rssi`. The address is the device's `bluetooth` connection:
    `bthome/__init__.py` registers the address it got from the manager, and
    the device registry stores a `bluetooth` connection unchanged (only `mac`
    is normalised). Read 2026-12-30, source of the Home Assistant version in
    `requirements_test.txt`. Used since ADR-0006.
  - **External statistics:** `homeassistant.components.recorder.statistics
    .async_add_external_statistics(hass, metadata, rows)`; `statistic_id` is
    `<source>:<slug>` with lower-case letters, digits and `_`, `source` must
    equal the part before `:`, `start` must be the top of an hour. Daily
    means are reduced from the hourly rows. Read 2026-12-30, source of the
    Home Assistant version in `requirements_test.txt`.
  - **Never `unavailable`:** BTHome entities of battery devices never become
    `unavailable` (`available` returns `sleepy_device or ...`). Measured: a
    sensor heard by no scanner kept its last value for more than 9 days.
- **Devices stay on a bad access point:** the Shelly checked here looks for a
  better one only below -80 dBm (`WiFi.GetConfig`, `roam.rssi_thr`).
