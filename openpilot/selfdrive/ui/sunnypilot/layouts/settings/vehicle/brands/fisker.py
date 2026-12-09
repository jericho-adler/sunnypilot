"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import time

from openpilot.selfdrive.car.secoc import normalize_secoc_key
from openpilot.selfdrive.ui.sunnypilot.layouts.settings.vehicle.brands.base import BrandSettings
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.sunnypilot.widgets.input_dialog import InputDialogSP
from openpilot.system.ui.sunnypilot.widgets.list_view import button_item_sp, toggle_item_sp
from openpilot.system.ui.widgets import DialogResult
from openpilot.system.ui.widgets.confirm_dialog import alert_dialog

SECOC_KEY_PARAM = "SecOCKey"


class FiskerSettings(BrandSettings):
  def __init__(self):
    super().__init__()

    # The car's SecOC key, for a car whose radar can't hand it out at startup. card tries this param first, then
    # /cache/params/SecOCKey, and only asks the radar when neither holds one. The carcontroller still checks the key
    # against the gateway's sync message before it steers, so a wrong key leaves steering off rather than sending bad frames.
    self._secoc_key_hex: str | None = None
    self._secoc_key_read_time = 0.0
    self.secoc_key_item = button_item_sp(
      tr("SecOC Key"),
      lambda: tr("EDIT") if self._secoc_key_hex else tr("SET"),
      description=lambda: tr("The car's 16-byte SecOC key, as 32 hex characters (spaces, colons or 0x are fine). sunnypilot " +
                             "reads it from the radar when none is set here; with one set it never asks the radar. " +
                             "Used from the next car start. If it doesn't match the car, steering stays unavailable. " +
                             "Enter nothing to remove it."),
      callback=self._on_secoc_key,
      enabled=lambda: not ui_state.engaged,
    )
    self.secoc_key_item.action_item.set_value(self._secoc_key_status)

    # All four toggles plumb through to CP_SP flags via opendbc's _initialize_fisker;
    # the fisker carcontroller then feeds the current flag state into the ICC_0x52A
    # spoof packer / lateral-control builder every tick. Takes effect at start-of-drive
    # (CP_SP is built once per boot — flip toggles while offroad).

    # ICC_0x52A byte 4 bit 35 (ICCACCAutoSpdSts). Default On matches the baseline
    # on-vehicle behavior; off clears just that bit (ACC itself still engages).
    self.acc_auto_speed_toggle = toggle_item_sp(
      tr("ACC Auto-Speed"),
      tr("Allow ACC to automatically adopt the posted speed limit as its target speed " +
         "(fed from TSR). When off, ACC holds the driver's last set speed until the " +
         "driver changes it with the wheel buttons."),
      param="FiskerACCAutoSpeed",
    )

    # ICC_0x52A byte 6 bit 0 (ICCACCTerrainSetting). Default Off matches what ADAS
    # sees without openpilot; turning on tells ADAS to run ACC in Terrain mode (longer
    # following distance, gentler acceleration profiles tuned for low-traction surfaces).
    self.acc_terrain_toggle = toggle_item_sp(
      tr("ACC Terrain Mode"),
      tr("Signal to the ADAS module that ACC should run in Terrain mode, intended for " +
         "off-road / low-traction driving (longer follow gap, softer accel). Default off."),
      param="FiskerACCTerrain",
    )

    # ADAS_0x1C0 ADAS_LatCtrl_Typ. Default Off = LKA (Typ=1, the only mode the Ocean's
    # EPS honors in practice). On = LCA/TJA (Typ=3) — ON-VEHICLE TESTING SHOWED THE
    # OCEAN'S EPS RAISES AN ADAS DTC when it sees Typ=3. Toggle is left in the UI for
    # future trims that may support it, but keep it OFF on the Ocean.
    self.lateral_type_toggle = toggle_item_sp(
      tr("Use LCA / TJA instead of LKA (unsupported, raises DTC)"),
      tr("Switch ADAS_LatCtrl_Typ from LKA (1) to LCA_or_TJA (3). The Ocean's EPS " +
         "RAISES AN ADAS DTC when it sees Typ=3 (confirmed on-vehicle), so leave this " +
         "OFF. Kept in the UI for future trims that may support TJA. Default off (LKA)."),
      param="FiskerLateralType",
    )

    # VCU_0x358 basic cruise as a second cruise source, in carstate and panda safety. Only for
    # Oceans without ACC coded, whose ADAS ACC never leaves Off; with ACC coded leave it off.
    self.basic_cruise_toggle = toggle_item_sp(
      tr("Engage From Basic Cruise (no ACC coded)"),
      tr("For Oceans without ACC coded: engage openpilot from the car's basic hold-speed cruise. " +
         "It holds the set speed and won't slow for traffic. Leave off if your car has ACC."),
      param="FiskerBasicCruise",
    )

    # The car's ACC keeps driving; sunnypilot only lowers its request for a stop its driving model predicts.
    self.stop_assist_toggle = toggle_item_sp(
      tr("Stop Assist (experimental)"),
      tr("With the car's ACC engaged, slow down for red lights and stop signs that sunnypilot sees, braking up to " +
         "1.5 m/s per second. Below 12 km/h it asks you to brake to finish the stop, and keeps slowing until you do. " +
         "Takes effect next drive."),
      param="FiskerStopAssist",
    )

    # A fixed slow-down to check how the car takes stop assist, in an empty lot. Off again at every start.
    self.stop_assist_test_toggle = toggle_item_sp(
      tr("Stop Assist Test Pulse (empty lot only)"),
      tr("Needs Stop Assist. Each time you engage ACC between 20 and 40 km/h, slows at 1 m/s per second for 3 s starting 2 s " +
         "later, whatever is ahead. Turns itself off when the device restarts."),
      param="FiskerStopAssistTest",
    )

    self.items = [self.secoc_key_item, self.acc_auto_speed_toggle, self.acc_terrain_toggle, self.lateral_type_toggle,
                  self.basic_cruise_toggle, self.stop_assist_toggle, self.stop_assist_test_toggle]
    self._read_secoc_key()

  def update_settings(self):
    # card writes the key back at every car start, so look again now and then
    if time.monotonic() - self._secoc_key_read_time > 2.0:
      self._read_secoc_key()

  def _read_secoc_key(self) -> None:
    self._secoc_key_hex = normalize_secoc_key(ui_state.params.get(SECOC_KEY_PARAM))
    self._secoc_key_read_time = time.monotonic()

  def _secoc_key_status(self) -> str:
    # enough of the key to tell which one is set, without showing all of it
    if self._secoc_key_hex is None:
      return tr("Not set")
    return f"{self._secoc_key_hex[:4]}...{self._secoc_key_hex[-4:]}"

  def _on_secoc_key(self) -> None:
    def on_entered(result: DialogResult, text: str) -> None:
      if result != DialogResult.CONFIRM:
        return
      if not text.strip():
        ui_state.params.remove(SECOC_KEY_PARAM)
      else:
        key_hex = normalize_secoc_key(text)
        if key_hex is None:
          gui_app.push_widget(alert_dialog(tr("That isn't a SecOC key. It needs 32 hex characters (0-9 and A-F), " +
                                              "which is 16 bytes.")))
          return
        ui_state.params.put(SECOC_KEY_PARAM, key_hex, block=True)
      self._read_secoc_key()

    InputDialogSP(tr("Enter SecOC Key"), tr("32 hex characters, used from the next car start"),
                  current_text=self._secoc_key_hex or "", callback=on_entered).show()
