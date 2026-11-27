#!/usr/bin/env python3
import cereal.messaging as messaging
from opendbc.car import structs
from openpilot.common.params import Params
from openpilot.common.realtime import DT_DMON, Ratekeeper, config_realtime_process
from openpilot.selfdrive.monitoring.helpers import DriverMonitoring
from openpilot.system.hardware import NO_DRIVER_CAM

# FrogPilot variables
GearShifter = structs.CarState.GearShifter


def dmonitoringd_thread():
  config_realtime_process([0, 1, 2, 3], 5)

  params = Params()
  pm = messaging.PubMaster(['driverMonitoringState'])
  sm = messaging.SubMaster(['driverStateV2', 'liveCalibration', 'carState', 'selfdriveState', 'modelV2'], poll='driverStateV2')

  DM = DriverMonitoring(rhd_saved=params.get_bool("IsRhdDetected"), always_on=params.get_bool("AlwaysOnDM"))
  demo_mode=False

  # FrogPilot variables
  sm = sm.extend(['frogpilotCarState'])

  driver_view_enabled = params.get_bool("IsDriverViewEnabled")

  # 20Hz <- dmonitoringmodeld
  while True:
    sm.update()
    if not sm.updated['driverStateV2']:
      # iterate when model has new output
      continue

    valid = sm.all_checks()
    if demo_mode and sm.valid['driverStateV2']:
      DM.run_step(sm, demo=demo_mode)
    elif valid:
      DM.run_step(sm, demo=demo_mode)
    # FrogPilot variables
    elif driver_view_enabled:
      DM.face_detected = sm['driverStateV2'].leftDriverData.faceProb > DM.settings._FACE_THRESHOLD or sm['driverStateV2'].rightDriverData.faceProb > DM.settings._FACE_THRESHOLD

    # publish
    dat = DM.get_state_packet(valid=valid)
    pm.send('driverMonitoringState', dat)

    # load live always-on toggle
    if sm['driverStateV2'].frameId % 40 == 1:
      DM.always_on = params.get_bool("AlwaysOnDM")
      demo_mode = params.get_bool("IsDriverViewEnabled")

      # FrogPilot variables
      driver_view_enabled = demo_mode
      demo_mode &= sm["carState"].gearShifter != GearShifter.reverse

    # save rhd virtual toggle every 5 mins
    if (sm['driverStateV2'].frameId % 6000 == 0 and not demo_mode and
     DM.wheelpos.prob_offseter.filtered_stat.n > DM.settings._WHEELPOS_FILTER_MIN_COUNT and
     DM.wheel_on_right == (DM.wheelpos.prob_offseter.filtered_stat.M > DM.settings._WHEELPOS_THRESHOLD)):
      params.put_bool_nonblocking("IsRhdDetected", DM.wheel_on_right)


def dmonitoringd_thread_no_camera():
  """
  For devices built without a driver-facing camera. Driver monitoring is disabled:
  publishes a constant "attentive" driverMonitoringState (no events, full awareness)
  at 20Hz so selfdrived's process checks pass.
  """
  config_realtime_process([0, 1, 2, 3], 5)

  params = Params()
  pm = messaging.PubMaster(['driverMonitoringState'])
  sm = messaging.SubMaster(['carState', 'selfdriveState'], frequency=int(1. / DT_DMON))
  rk = Ratekeeper(1. / DT_DMON, print_delay_threshold=None)

  rhd = params.get_bool("IsRhdDetected")
  DM = DriverMonitoring(rhd_saved=rhd)
  DM.wheel_on_right = rhd  # normally learned from the camera; modeld reads isRHD

  while True:
    sm.update(0)
    pm.send('driverMonitoringState', DM.get_state_packet(valid=sm.all_checks()))
    rk.keep_time()


def main():
  if NO_DRIVER_CAM:
    dmonitoringd_thread_no_camera()
  else:
    dmonitoringd_thread()


if __name__ == '__main__':
  main()
