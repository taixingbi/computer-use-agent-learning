from adaptive_memory.runtime.device_profile import redact

SAMPLE = """Hardware:
      Model Name: Mac mini
      Chip: Apple M4
      Memory: 24 GB
      Serial Number (system): ABCD1234XYZ
      Hardware UUID: 01234567-89AB-CDEF-0123-456789ABCDEF
      Provisioning UDID: 00008112-000A1B2C3D4E5F
System Software Overview:
      Computer Name: Alex's Mac mini
      User Name: Alex Example (alexex)
      Boot Volume: Macintosh HD
      Home: /Users/alexex/projects
"""


def test_redact_removes_identifiers_keeps_specs():
    r = redact(SAMPLE, user="alexex", extra=("Alex",))
    for secret in ("ABCD1234XYZ", "01234567-89AB", "00008112-000A1B2C3D4E5F", "alexex", "Alex"):
        assert secret not in r, secret
    for keep in ("Apple M4", "24 GB", "Mac mini", "Macintosh HD"):
        assert keep in r
