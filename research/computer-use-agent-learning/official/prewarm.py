"""The official runner's first calls to every application (`_prewarm_lazy_dbs`), made once before the clean snapshot is taken.
They start first-run bookings in the bank. Made at every reset, they look like something the agent did (open since D44).
usage: HARNESS=... prewarm.py [DB.sqlite...]      only these databases, default all"""
import os, sys
sys.path.insert(0, os.environ["HARNESS"])
import requests
from env import MyPCBenchEnv, resolve_persona_email
import inspect

URL = "http://127.0.0.1:" + os.environ.get("MYPCBENCH_HOST_API_PORT", "43000")
e = type("Running", (MyPCBenchEnv,), {"base_url": URL, "__init__": lambda self: None})(); e._session = requests.Session()
e.persona_email = resolve_persona_email(inspect.signature(MyPCBenchEnv.__init__).parameters["persona"].default)
e._prewarm_lazy_dbs(subset=set(sys.argv[1:]) or None); print("prewarmed", sys.argv[1:] or "all")
