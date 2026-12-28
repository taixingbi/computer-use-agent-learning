"""P4-D6 recovery fault tests (docs/P4D6_PROTOCOL.md section 9, gate R2): fault5.py unchanged except the session
size (D6: a 1,024-token prefix and two 256-token turns, 4 decoded tokens each, offloaded after each step: base + 2
deltas) and the model / Store6 (env6.patch). Six damage kinds x 3 repetitions + the verification-off control.

  EPY experiments/p4d6/fault6.py <out.json>
"""
import os
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env6  # noqa: E402

C, OC = env6.patch()
import fault5  # noqa: E402  (sets the 512 MiB limit before any model exists)

mx = fault5.mx


def build6(st, tok, sid):
    ids = lambda s, n: fault5.wl5.text_ids(tok, s, n)  # noqa: E731
    st.extend(sid, ids(31, 1024)); st.decode(sid, 4); st.offload(sid); st.restore(sid)
    st.extend(sid, ids(32, 256)); st.decode(sid, 4); st.offload(sid); st.restore(sid)
    st.extend(sid, ids(33, 256)); st.decode(sid, 4)
    fp = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
    st.offload(sid)
    return fp


if __name__ == "__main__":
    fault5.build = build6
    fault5.main()
