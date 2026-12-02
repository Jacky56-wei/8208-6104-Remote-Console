# -*- coding: utf-8 -*-
"""VISA 共用：開 ResourceManager（NI-VISA / Keysight IO → pyvisa-py）、位址找不到時依 *IDN? 自動找同型號。

2026-12-02 使用者「8208 6104 連線控制問題」：程式改成預設接實機後，連線失敗要講人話，
位址（USB 序號）跟測試站不同時也要能自己找到（兩台 LeCroy 同 VID／PID，只能靠 *IDN? 分辨）。
"""
from __future__ import annotations

_RM = {}


def rm():
    """ResourceManager：先 NI-VISA / Keysight IO，沒有再 pyvisa-py；都沒有 → 一句話說要裝什麼"""
    if "rm" in _RM:
        return _RM["rm"]
    import pyvisa
    errs = []
    for lib in ("", "@py"):
        try:
            r = pyvisa.ResourceManager(lib) if lib else pyvisa.ResourceManager()
            _RM["rm"] = r
            return r
        except Exception as e:  # noqa: BLE001
            errs.append(f"{lib or 'NI-VISA'}：{e}")
    raise ConnectionError("找不到 VISA：請安裝 NI-VISA（或 Keysight IO Libraries），或 pip install pyvisa-py"
                          f"（{'；'.join(errs)}）")


def is_not_found(e):
    s = str(e).upper()
    return "RSRC_NFOUND" in s or "INSUFFICIENT LOCATION" in s or "NO DEVICE FOUND" in s or "NOT FOUND" in s


def find(vids, match, log=None, skip=()):
    """列出 USB 上指定 VID 的儀器，回傳第一個 *IDN? 符合 match(idn) 的位址（找不到 None）"""
    r = rm()
    try:
        cands = [a for a in r.list_resources("USB?*") if any(v.upper() in a.upper() for v in vids)]
    except Exception:  # noqa: BLE001
        return None
    for a in cands:
        if a in skip:
            continue
        try:
            inst = r.open_resource(a)
            inst.timeout = 3000
            idn = inst.query("*IDN?").strip()
            inst.close()
        except Exception:  # noqa: BLE001
            continue
        if match(idn):
            if log:
                log(f"自動找到 {idn.split(',')[1] if ',' in idn else idn} → {a}")
            return a
    return None
