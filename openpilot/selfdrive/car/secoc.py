"""Load or provision a SecOC key before card publishes its initial CarParams."""
import re

from opendbc.car.fisker.secoc_key import recover_secoc_key


def normalize_secoc_key(text) -> str | None:
  """The 16-byte key as 32 lowercase hex characters, or None. Takes it as people paste it: any case, with or without
  0x, spaces, colons or dashes between the bytes."""
  if isinstance(text, (bytes, bytearray)):
    text = text.decode(errors="ignore")
  if not isinstance(text, str):
    return None
  text = re.sub(r"[\s:\-]", "", text.strip())
  if text[:2].lower() == "0x":
    text = text[2:]
  return text.lower() if re.fullmatch(r"[0-9a-fA-F]{32}", text) else None


def configure_secoc_key(CI, params, can_recv, can_send, *, controller_available: bool, replay: bool):
  CI.CP.secOcKeyAvailable = False
  saved_secoc_key = None
  # Prefer the current param, then the user-provided cache. Malformed hex
  # must leave controls blocked, rather than crashing card.
  stored_keys = [params.get("SecOCKey")]
  try:
    with open("/cache/params/SecOCKey") as f:
      stored_keys.append(f.readline().strip())
  except OSError:
    pass
  for stored in stored_keys:
    key_hex = normalize_secoc_key(stored)
    if key_hex is not None:
      saved_secoc_key = bytes.fromhex(key_hex)
      break

  if saved_secoc_key is None and CI.CP.brand == "fisker" and not CI.CP.passive and not replay:
    saved_secoc_key = recover_secoc_key(can_recv, can_send)

  if saved_secoc_key is not None:
    CI.CS.secoc_key = saved_secoc_key
    if controller_available:
      CI.CC.secoc_key = saved_secoc_key
    CI.CP.secOcKeyAvailable = True
    params.put("SecOCKey", saved_secoc_key.hex(), block=True)
