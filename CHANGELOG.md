# Changelog

All notable changes to the Yeelight Pro integration will be documented in this file.

## [Unreleased]

### Fixed

- Room, area, and whole-home lights now show on when any available member light
  is on, off when all available lights are off, and unknown when none is available.
- Successful on and off commands for a room, area, or whole home now update
  its member lights and groups together without waiting for the next report.

### Changed

- Each light group and room now has its own Home Assistant device. The
  integration keeps new group and room devices in the house device's current
  Home Assistant area so existing area-targeted automations keep reaching them,
  and suggests the Yeelight room name as the area when the house device has no area.
  Existing entities keep their IDs, custom names, areas, and disabled state.
  Entities you disabled stay on the house device until you enable them.
  Area lights and the whole-home light stay on the house device.
  - Service calls that target the old house device by its `device_id` no longer
    include group and room lights after they move to their own devices. Target
    their area instead, or select them explicitly in automations.
  - Area-targeted calls now also reach the room and group lights in that area
    through their own devices. Check automations that toggle an area because
    each light toggles from its own state.
  - Group and room controls display the device name without the house prefix.
    Group brightness and color temperature controls add their control labels.
  - Older Home Assistant versions may restore the suggested area on reload
    after you clear it.
  - After a downgrade, group and room devices remain. Check for disabled
    entities before deleting a device.
- Renaming a group or room in the Yeelight app updates the device name in
  Home Assistant. Home Assistant keeps any custom device name you set.

## [2.0.3] - 2026-12-24

### Fixed

- Apply the LAN availability grace to LAN-only entries ("Yeelight Pro LAN").
  They ignored the option and used 0 seconds, so entities became unavailable
  as soon as the gateway connection dropped. Reported in [#22](https://github.com/Yeelight/ha_yeelight_pro/issues/22).
- Mark battery level sensors as batteries in Home Assistant, in both cloud
  and LAN Gateway Mode. They had no device class, so Home Assistant did not
  show them as batteries or list them with other battery levels. Scene
  panels such as the E-Series 6-key panel were affected.
- Create entities for lights that belong to a light group in LAN Gateway
  Mode. The gateway's topology lists only ungrouped devices and the groups
  themselves, so grouped lights had no entity on a LAN entry. They now come
  from the gateway's property sync, with the gateway's name and model. The
  gateway does not say which room a grouped light is in, so these lights get
  no area; assign one in Home Assistant.

## [2.0.2] - 2026-12-20

### Added

- LAN availability grace. LAN entries can set how long entities stay available
  after the gateway connection drops (0-600 seconds, default 30). Set 0 to keep
  the previous behavior and mark entities unavailable as soon as the socket
  closes. Commands are still refused while the gateway is disconnected.
- `yeelight_pro.get_gateway_health` service. It returns the gateway connection
  state, grace window, seconds since the last disconnect, and message counters
  for each loaded config entry, or for one entry with `entry_id`.

## [2.0.1] - 2026-12-19

### Fixed

- Show entities as unavailable when the integration has no live
  connection to the home. Before, entities stayed available, showing
  their last known state, through a LAN gateway disconnect or a cloud
  outage:
  - A LAN entry's entities become unavailable while its gateway connection
    is down, and come back when it reconnects.
  - A cloud or private deployment entry's entities become unavailable when
    a cloud poll fails, and come back on the next successful poll. House
    analytics sensors keep their last values.
  - An entry that uses both the cloud and local gateway control stays
    available while either connection works.
- Keep the LAN gateway connection open while the home is quiet. The
  gateway sends nothing when nothing changes, so the integration used to
  drop and reopen a healthy connection about every 11 minutes. It now
  sends a small request after 60 seconds of silence, and reconnects only
  if the gateway does not answer within 10 seconds. A gateway that loses
  power is now detected in about a minute instead of 11.

## [2.0.0] - 2026-12-18

### Changed

- **Breaking:** select options and climate fan modes are now stored as
  codes instead of Chinese labels. Home Assistant shows each code in the
  viewing user's own language. Automations, scripts and scenes that set or
  test the old Chinese values need updating: a trigger on an old value
  stops matching without an error, and a service call with an old value
  fails. Examples:
  - Power-on behavior: 断电前状态, 开启, 关闭 → `0`, `1`, `2`
  - Direction (`rd`, `rrd`): 正向, 反向 → `0`, `1`
  - Fresh air speeds (`fa`, `he`, `ve`): 关闭, 低档, 中档, 高档 → `0`, `1`,
    `2`, `3`
  - Climate fan modes: 高, 中, 低 → `high`, `medium`, `low`
  - The empty option 无可用选项 → `no_options_available`
- Store a choice the integration has no translation for as a readable
  label. It uses Yeelight's Chinese label when the system language is
  Simplified Chinese, and an English label otherwise, for example
  `Option 5`. Other climate fan speeds work the same way: `风速 3` on a
  Simplified Chinese system, `Speed 3` on others. These labels follow the
  system language, so they change when it changes, or when a later release
  adds a translation for that code.
- Show the integration's own text in the Home Assistant system language:
  Simplified Chinese when it is `zh-Hans`, and English for every other
  language. This covers entity names, device model lines, the house helper
  device, select option names, error messages and config-flow choices.
  Before, most of this text was Chinese on every system. Names you chose in
  the Yeelight app, such as device, room, scene and home names, still show
  as you typed them. On an English system, for example, a battery entity
  is now `MBR presence Battery` instead of `MBR presence 电量`, and a cloud
  gateway's model line is `Gateway (product 14336)`.
- Give new entities English entity IDs in every system language, for
  example `sensor.mbr_presence_battery`. The device part still comes from
  the device name. Entities that are already registered keep their entity
  IDs.
- Selecting the empty "No options available" option now shows an error
  instead of doing nothing.

### Fixed

- Stop the cloud poll of cloud and private deployment entries from
  recalculating the state of every entity when nothing changed. On a home
  with 187 entities, each 30-second poll recalculated 182 of them and
  blocked the event loop for about 160 ms:
  - A poll now wakes only the entities of devices and mesh groups whose
    data changed. A change to rooms, areas, the house, scenes, gateways or
    the topology still wakes all entities, as does the first poll and a
    poll that follows a failed one.
  - The check for newly discovered entities runs only when the topology,
    the options or a device changed. Before, each platform rebuilt every
    candidate entity on every update.
  - A topology frame from the LAN gateway that repeats the current
    topology no longer triggers a full cloud refresh on entries that use
    the gateway for local control.
- Stop using Home Assistant APIs that current releases report as
  deprecated, so the integration keeps working when Home Assistant removes
  them in 2027. This covers the device registry calls used to sync
  devices, areas and floors, the climate temperature properties, the
  re-authentication flow and the house device information.
- Keep the intended entity IDs of newly added house analytics sensors on
  Home Assistant 2026.12 and later. A change in how Home Assistant stores
  device information made the integration skip the suggested entity ID.
- Show the real state of mesh light groups on cloud and private deployment
  entries. The cloud sends each group's values in a list of properties, but
  the integration only read a field the cloud does not send. Each poll
  then cleared the group state: group lights showed off and the group
  brightness and colour temperature numbers showed unknown, even after Home
  Assistant or the LAN gateway had set them. Now:
  - Group lights and numbers show the power, brightness, colour temperature
    and online state that the cloud reports, including changes made outside
    Home Assistant.
  - Group lights offer the colour modes the cloud lists for the group, for
    example colour temperature, instead of on/off only. The colour
    temperature range of the light and of the number comes from the cloud.
  - A group value that Home Assistant sends, or that the LAN gateway or
    cloud pushes, is kept for 15 seconds. The cloud can take up to about 10
    seconds to show a group change, and a poll in that time no longer
    switches the group back.
- Stop catalogued scene panels in LAN mode from gaining one extra event
  entity named `scene_panel事件`. After the gateway pushed a property and
  then refreshed the topology, a 6-button panel showed 7 event entities and
  a 4-button panel showed 5. Panels now keep one event entity per button.
  An extra entity created by an earlier version stays in the entity
  registry as unavailable; delete it from its settings.

### Upgrade notes

- Check automations, scripts and scenes that use select options or climate
  fan modes, and replace the old Chinese values with the new codes listed
  under Changed.
- Existing entities keep their entity IDs, even where the ID came from a
  Chinese name, such as `sensor.mbr_presence_dian_liang`. Their names
  change to the system language unless you renamed them in Home Assistant.
  Names you set yourself are kept.
- On Home Assistant releases before 2026.x, a device you delete and add
  again gets new English entity IDs, because Home Assistant does not keep
  the old ones.
- Traditional Chinese (`zh-Hant`) and every language other than Simplified
  Chinese now show English text. To keep Chinese, set the Home Assistant
  system language to Simplified Chinese in Settings > System > General.
  Appliance images that ship Chinese must set this system language
  themselves; the integration no longer chooses a language.
- Version 1.0.7 and earlier set new users' profile language to Simplified
  Chinese. If you still see a Chinese interface or Chinese option names,
  check the language in your user profile.
- The minimum Home Assistant version is now 2024.3.3, the oldest release
  the test suite runs against. The integration already needed the floor
  registry, which Home Assistant added in 2024.3.

## [1.0.9] - 2026-12-17

### Changed

- Register the advanced configuration and diagnostic entities of each device
  as disabled. On a home with many lights these were most of the entities,
  and each one adds work whenever its device changes. This applies to
  `number`, `select`, `sensor` and `binary_sensor` entities of a device that
  have the configuration or diagnostic category, for example default fade
  duration, minimum and maximum level, power-on state, online status and
  battery charging. Battery level, power and energy sensors stay enabled.
  The house-level "Active room", "Active group" and "Active scene" selects
  and the mesh group brightness and colour temperature numbers are
  unchanged. To use a disabled entity, enable it in its settings.

### Fixed

- Stop LAN Gateway Mode from recalculating the state of every entity when
  nothing changed. This made Home Assistant slow on homes with many
  devices, because each pass blocks the event loop:
  - The polling timer no longer runs in LAN Gateway Mode. The gateway
    pushes all changes and there is no cloud to poll, but every polling
    interval still woke all entities. The polling interval option has no
    effect in this mode. The same applies while an entry runs from the LAN
    gateway because the cloud was unreachable at startup. Cloud and private
    deployment entries poll as before.
  - The gateway's full state sync, sent every 10 minutes, now wakes only
    the entities of nodes whose state changed. The same applies to cloud
    push messages that repeat the current state.
  - A topology frame that repeats the current topology, which the gateway
    sends after each reconnect, is skipped. Before, it rebuilt all devices
    and reset mesh group state until the next state sync.
- Keep the state of mesh groups, rooms, areas, the house and scenes when
  LAN Gateway Mode rebuilds its devices. The room reply that arrives after
  the first state sync at startup cleared this state, so mesh group lights
  showed "off" until their next change or the next full state sync. A
  repeated room reply is now also ignored after a room has received state.

- Let the cloud poll correct a device state that changed outside Home
  Assistant. Cloud and private deployment entries kept the last value that
  Home Assistant sent or received by push until a restart. With live
  updates off, a light switched off in the Yeelight app or at the wall
  stayed "on" in Home Assistant. With live updates on, the same happened
  after a missed push. A value sent or pushed in the last 10 seconds still
  wins over the poll, because the cloud can take a few seconds to report
  it. Properties the poll does not read keep their pushed value.

### Upgrade notes

- Entities that are already registered keep their enabled or disabled
  state. Only entities registered after the upgrade, such as those of a
  newly added device, start disabled. To reduce the load on an existing
  installation, disable the configuration and diagnostic entities you do
  not use in Settings > Devices & services > Entities.
- The integration no longer re-enables an entity of these kinds that it
  disabled itself, for example through the registry cleanup service. Enable
  it again in its settings.

## [1.0.8] - 2026-12-15

### Fixed

- Stop LAN Gateway Mode from adding an event entity that no button can
  trigger on scene panels and knobs whose product is in the catalog, such as
  `scene_panel_7` on 6-button panels, `scene_panel_5` on 4-button panels, and
  `knob_switch_2` on knobs. On knobs this extra entity also made `knob.spin`
  events ambiguous, so the real knob entity never fired. Devices that are not
  in the catalog keep their LAN event entity. Entities already registered by
  earlier versions stay as unavailable until removed with
  `yeelight_pro.cleanup_registry` or by hand.
- Stop repeating the device name in new entity IDs, such as
  `light.lounge_cove_lounge_cove` or
  `light.maple_house_deng_zu_maple_house_deng_zu_dining_track_lights`.
  Entities no longer suggest their own object id; Home Assistant adds the
  device name once (and, on recent HA versions, the area name in front of
  it, so `light.foyer_foyer_cove_strip` is expected for a "Foyer Cove
  Strip" device in a "Foyer" area).
- Import rooms in LAN Gateway Mode, so LAN devices get their Home Assistant
  areas and the Active room selector lists the gateway's rooms. The
  integration now requests `gateway_get.room` after each gateway topology
  frame and waits up to 2 s for the reply at setup, so startup raises no
  "device topology changed" repair. WiFi panels have no room request and
  are unchanged.
- Give the shared house device one stable name. Mesh groups, scenes,
  topology selects and room/area/house masters used different suffixes
  (`灯组`, `场景`, `拓扑`, `…总控`) on the same device, so its name changed
  with whichever platform loaded last.
- Load the config flow again on Home Assistant 2024.1 to 2024.3, which do not
  have `ConfigFlowResult`.
- Rename the "enter gateway address manually" option key from `_manual` to
  `manual`, because hassfest rejects translation keys that start with `_`.

- Start from LAN gateway topology when the cloud is unreachable at setup
  and `local_gateway_control` is enabled (#8). Token refresh, health check
  and the first coordinator refresh no longer block startup on a WAN
  outage; the coordinator runs LAN-only, live updates are skipped and a
  background probe reloads the entry once the cloud answers again.
  Authentication failures still raise `ConfigEntryAuthFailed`, and entries
  without LAN control keep the `ConfigEntryNotReady` retry behaviour.

### Upgrade notes

- Existing entity IDs are not renamed. Automations, scripts, dashboards and
  HomeKit Bridge filters refer to entity IDs, and the integration cannot tell
  an untouched ID from one you renamed. Only entities registered after the
  upgrade get the shorter IDs. To clean up an old doubled ID, change it in
  the entity's settings (recent Home Assistant versions can regenerate the
  automatic entity ID there) and update anything that refers to it.
- The house device now shows the house name without a suffix, so the
  friendly names of house-level entities drop `灯组`/`场景`/`拓扑`/`总控`.

## [1.0.7] - 2026-12-10

### Added

- Coalesce same-tick `gateway_set.prop` writes to distinct LAN gateway nodes
  into one frame (#6), so multi-entity light calls reach the gateway together.
  The gateway executes the nodes of a frame in the order given and a node that
  is offline or fails does not affect its frame mates. Batches split before a
  frame exceeds the gateway's 64KB JSON limit, and wire order (repeated writes
  to the same node, scene/event bypass frames) is preserved.

### Fixed

- Declare transition support on device, group, and room/area/house light
  entities, so Home Assistant forwards `transition` instead of dropping it
  and the light fading over 0.5 s.
- Omit the fade duration on LAN and cloud light commands sent without a
  transition, so devices and groups use the default fade saved in the
  Yeelight app. An explicit `transition: 0` still switches instantly.
  Non-light controls (switch, cover, fan, number, climate, select) keep the
  previous 500 ms default.
- Omit the redundant `p: true` on LAN gateway writes that carry a positive
  brightness (`nt` 2/4 only), so BLE-Mesh lights and groups waking from a
  dimmed state ramp in one step instead of hitching through the remembered
  OnOff state (#7).

## [1.0.6] - 2026-11-23

### Fixed

- Buffer LAN messages as bytes until a complete frame arrives, so TCP reads
  splitting a UTF-8 character do not disconnect the gateway.
- Request topology again after reconnecting to a LAN gateway or Wi-Fi panel,
  restoring discovery when the initial topology response was lost.
- Prevent `StreamWriter.wait_closed()` socket reset errors from aborting the
  LAN reconnect loop, and fail pending or timed-out LAN ACKs cleanly while
  triggering reconnection on half-open sockets.
- Honor updated LAN gateway host/port options on reload, clean up partially
  started LAN runtimes on setup failure, preserve cloud-entry devices on
  optional LAN topology pushes, and bound WebSocket connect handshakes.

### CI

- Pin the ruff rule set and install the `tzdata` test dependency so the
  workflows stay deterministic across ruff releases and runner images.

## [1.0.5] - 2026-07-01

### Fixed

- Fixed the HACS release zip layout so `yeelight_pro.zip` extracts directly
  into `/config/custom_components/yeelight_pro/` with `manifest.json` at the
  integration root.

### Documentation

- Added the My Home Assistant HACS repository shortcut to both English and
  Simplified Chinese README files.

## [1.0.4] - 2026-06-21

### Fixed

- Maximized private-deployment product schema coverage by merging v1 and v2
  schema responses before projecting Home Assistant entities.
- Added full-sample private-house audit coverage for controls, diagnostics,
  sensors, events, topology nodes, and push payload matching.
- Fixed Home Assistant hassfest translation validation by moving private URL
  examples into config-flow description placeholders.

## [1.0.2] - 2026-06-15

### Fixed

- Added bundled HACS brand icon assets so validation no longer falls back to the Home Assistant brands repository.
- Stabilized the GitHub Actions test gate on Python 3.11, matching the release and validation workflows used for HACS publication.
- Fixed write APIs that referenced an implicit `client.house_id`; control, toggle, scene, and group commands now receive `house_id` explicitly.
- Preserved authentication failures as `ConfigEntryAuthFailed` so Home Assistant can trigger reauthentication.
- Made `pytest -q` reproducible from the integration root through local `pyproject.toml` settings.
- Aligned the runtime platform set, release package, and documentation around the current Home Assistant projection surface.
- Fixed entity-registry reconciliation so cloud scene buttons stay active while removed native `scene.*` entities are treated as stale cleanup candidates.
- Refreshed integration-owned entity registry metadata for active entities, including friendly multi-key switch names and cloud-scene button icons, without overwriting user custom names.
- Connected official Yeelight product schemas to the coordinator's canonical product and runtime device-instance payloads, so projector layers consume the same schema-aware path in production and tests.
- Hardened diagnostics redaction for device-import filter form-only fields so room, gateway, product, and device identifiers cannot leak if those fields reach diagnostics.
- Rejected malformed WebSocket push node lists consistently for both `prop` and `event` payload adapters instead of partially swallowing bad frames.
- Preserved and sent the documented Open API `clientId` header when scan-login or migrated account metadata provides a non-secret client id, while keeping the manual access-token path compatible.

### Added

- Options flow for polling interval, debug mode, unknown capability handling, live updates, local gateway control, manual non-destructive device import filtering, and topology Repairs notifications.
- Runtime platform filtering keeps the loaded Home Assistant platform set aligned with documented Yeelight capabilities.
- Lightweight capability registries for IoT category mapping, property semantics, and event aliases.
- Persistent Home Assistant `.storage` product schema cache so temporary schema endpoint failures or Home Assistant restarts do not immediately degrade canonical device projections.
- Home Assistant diagnostics export with sensitive config redaction and aggregate runtime counts.
- Diagnostics aggregates for IoT registry health, spec correction, projected entity candidates, option/runtime alignment, and non-destructive device/entity import filter previews.
- No-network Yeelight WebSocket received-payload adapters for documented `prop` and `event` payloads, routed through the shared runtime state/event bridge.
- Optional Home Assistant Repairs issue for post-setup Yeelight device topology changes, enabled by default and controlled from integration options.
- Read-only manual refresh service with registry reconciliation and no new write path.
- Simplified Chinese translation file aligned with `strings.json` and `en.json`.
- P0 regression tests for control URLs, auth lifecycle, platform imports, options, capability mapping, translations, and Yeelight IoT category projection.
- Release package structure checker at `scripts/check_release_zip.py`.
- Release preflight guards for diagnostics capability flags and the non-destructive dynamic entity filter runtime contract.

### Changed

- Documentation now separates Yeelight IoT device categories from Home Assistant entity platforms.
- Debug event emission now requires `debug_mode` and normalizes backend event aliases.
- Debug event service registration now lives in `debug_service.py` to keep the integration entrypoint focused.
- Gateway category is documented as device-registry topology rather than a normal control entity.

### Current Verification

- `python3 -m compileall -q custom_components/yeelight_pro`
- `pytest -q`
- `ruff check custom_components/yeelight_pro`
- `mypy --explicit-package-bases --ignore-missing-imports custom_components/yeelight_pro`
- `python3 validate_hacs.py`
- `python3 scripts/check_release_zip.py`

Use the latest local command output as the source of truth. This changelog intentionally does not freeze historical test counts, coverage percentages, or release zip file counts.

### Runtime Model

- Cloud accounts, regions, and houses are isolated through separate config entries.
- Cloud event notifications use the explicit `live_updates` WebSocket runtime.
- Local gateway control uses the explicit `local_gateway_control` LAN runtime,
  including one UDP discovery fallback when the option is enabled and no host is
  configured.
- Device import filtering uses diagnostics preview, manual option rules,
  setup/options real device picker selections, and the conservative new-entity
  gate.

## [0.1.0] - 2026-06-03

### Added

- Initial migration from `lucore_gateway` into the `yeelight_pro` custom integration layout.
- Canonical, adapter, converter, projector, coordinator, client, and platform entity layers.
- Cloud and private deployment configuration flow foundation.

### Notes

- Earlier generated reports overstated release readiness and platform coverage. Use this changelog and README files as the current release-facing source of truth.
