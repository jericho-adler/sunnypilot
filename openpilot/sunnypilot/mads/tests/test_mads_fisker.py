"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from opendbc.car import structs
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import Events
from openpilot.sunnypilot.mads.helpers import set_car_specific_params
from openpilot.sunnypilot.mads.mads import ModularAssistiveDrivingSystem
from openpilot.sunnypilot.selfdrive.selfdrived.events import EventsSP


def make_mads(mocker, brand: str, main_cruise_allowed: bool):
  sd = mocker.MagicMock()
  sd.CP = structs.CarParams()
  sd.CP.brand = brand
  sd.CP_SP = structs.CarParamsSP()
  sd.params = mocker.MagicMock()
  sd.params.get_bool = mocker.MagicMock(side_effect=lambda k: {
    "Mads": True, "MadsMainCruiseAllowed": main_cruise_allowed,
    "DisengageOnAccelerator": True, "MadsUnifiedEngagementMode": True,
  }.get(k, False))
  sd.params.get = mocker.MagicMock(return_value=0)
  sd.events = Events()
  sd.events_sp = EventsSP()
  mocker.patch("openpilot.sunnypilot.mads.mads.Params", return_value=sd.params)
  return ModularAssistiveDrivingSystem(sd)


class TestMadsFisker(OpenpilotTestCase):
  def test_fisker_ignores_main_cruise(self, mocker):
    # the Ocean's first ACC main press only puts cruise in Standby, so it never engages MADS there
    mads = make_mads(mocker, "fisker", True)
    assert not mads.main_enabled_toggle
    mads.read_params()
    assert not mads.main_enabled_toggle

  def test_other_cars_keep_the_setting(self, mocker):
    for allowed in (True, False):
      mads = make_mads(mocker, "hyundai", allowed)
      assert mads.main_enabled_toggle == allowed
      mads.read_params()
      assert mads.main_enabled_toggle == allowed

  def test_fisker_leaves_the_param_alone(self, mocker):
    # a device moved from the Ocean to another car finds that car's setting as it was
    CP = structs.CarParams()
    CP.brand = "fisker"
    params = mocker.MagicMock()
    set_car_specific_params(CP, structs.CarParamsSP(), params)
    for call in params.put_bool.call_args_list + params.put.call_args_list + params.remove.call_args_list:
      assert call.args[0] != "MadsMainCruiseAllowed"
